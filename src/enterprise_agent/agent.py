"""One bounded graph: A/B/V have no memory; K reads managed published knowledge."""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any, TypedDict

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context
from pydantic import ValidationError

from enterprise_agent.config import PROJECT_ROOT, ModelConfig, load_config, missing_configuration
from enterprise_agent.report import AnalysisReport, ReportValidationError, validate_report


class AgentState(TypedDict):
    messages: list[Any]


def _safe_error(code: str, exc: Exception | None = None) -> dict:
    # HTTP exception strings may include request headers, URLs, or credentials.
    # Error categories retain diagnosis without persisting those raw strings.
    return {"code": code, "exception_type": type(exc).__name__ if exc else None}


def _final_text(message: AIMessage) -> str:
    if isinstance(message.content, str):
        return message.content
    if isinstance(message.content, list):
        return "".join(
            part.get("text", "")
            for part in message.content
            if isinstance(part, dict) and part.get("type") == "text"
        )
    return ""


def _report_diagnostics(content: str, schema_model: Any = AnalysisReport) -> dict:
    """Return parser/schema locations and types, never echo candidate input values."""
    try:
        payload = json.loads(content)
    except (ValueError, TypeError):
        return {"code": "json_parse_failed_without_echo"}
    try:
        schema_model.model_validate(payload)
    except ValidationError as exc:
        return {
            "code": "schema_validation_failed_without_echo",
            "errors": [{"loc": list(item["loc"]), "type": item["type"]}
                       for item in exc.errors(include_input=False, include_url=False,
                                              include_context=False)],
        }
    return {"code": "schema_valid_check_evidence_or_report_rules"}


def run_agent(
    question: str,
    doc_ids: list[str],
    config: ModelConfig | dict | str | Path | None = None,
    session_id: str | None = None,
    root: str | Path = PROJECT_ROOT,
    model: Any = None,
    variant: str = "A",
    retrieval_options: dict | None = None,
    claims: list[Any] | None = None,
    knowledge_context: dict | None = None,
    knowledge_options: dict | None = None,
    experiment_options: dict | None = None,
) -> dict:
    """Run tools chosen by the supplied tool-calling model.

    Injected models are labelled ``contract_test`` and cannot be logged as live
    experiments. Missing real connection configuration yields no preset answer.
    Only the current question and this run's tool messages enter the model. K
    knowledge access uses trusted program context, never model-supplied roles.
    """
    from enterprise_agent.audit import AuditStore
    from enterprise_agent.catalog import DataCatalog
    from enterprise_agent.tools import ToolService

    root = Path(root)
    experiment = dict(experiment_options or {})
    permitted = {"runtime_dir", "prompt_profile", "readonly_knowledge", "knowledge_db_path",
                 "knowledge_policy", "retrieval_config", "max_total_tokens",
                 "benchmark_version", "benchmark_task", "knowledge_mode", "prefetch_options",
                 "context_mode", "tool_contract", "progress_feedback", "finalize_last_call", "finalize_after_calls", "experience_packet"}
    if set(experiment) - permitted or (experiment and variant not in {"V", "K"}):
        raise ValueError("Trusted experiment options apply only to V/K")
    if experiment and experiment.get("prompt_profile") not in {"research_v1", "public_benchmark_v1"}:
        raise ValueError("Unknown experiment prompt profile")
    public_profile = experiment.get("prompt_profile") == "public_benchmark_v1"
    from enterprise_agent.experience_input import validate_experience_packet, packet_digest
    experience_packet = validate_experience_packet(experiment.get("experience_packet"))
    if experience_packet is not None and not public_profile:
        raise ValueError("Experience research input requires trusted public profile")
    if not public_profile and set(experiment) & {
            "benchmark_version", "benchmark_task", "knowledge_mode", "prefetch_options",
            "context_mode", "tool_contract", "progress_feedback", "finalize_last_call", "finalize_after_calls", "experience_packet"}:
        raise ValueError("Public benchmark options require its trusted profile")
    iteration_profile = {"profile_version": "public-iteration-profile-v2",
                         "context_mode": experiment.get("context_mode", "full"),
                         "tool_contract": experiment.get("tool_contract", "v1"),
                         "progress_feedback": experiment.get("progress_feedback", False),
                         "finalize_last_call": experiment.get("finalize_last_call", False),
                         "finalize_after_calls": experiment.get("finalize_after_calls", 0)}
    if (iteration_profile["context_mode"] not in {"full", "compact_v1", "compact_v2"}
            or iteration_profile["tool_contract"] not in {"v1", "v2"}
            or any(type(iteration_profile[key]) is not bool
                   for key in ("progress_feedback", "finalize_last_call"))):
        raise ValueError("Invalid trusted iteration profile")
    closing = iteration_profile["finalize_after_calls"]
    if type(closing) is not int or not 0 <= closing <= 4 or (closing and not iteration_profile["finalize_last_call"]):
        raise ValueError("Invalid early finalization policy")
    from enterprise_agent.context_projection import ObservationProjection, compact_json, request_budget_details
    projection = ObservationProjection(iteration_profile["context_mode"])
    runtime = Path(experiment.get("runtime_dir", root / "runtime"))
    if experiment and runtime.resolve() == (root / "runtime").resolve():
        raise ValueError("Research experiments require an isolated runtime directory")
    token_limit = experiment.get("max_total_tokens")
    if token_limit is not None and (type(token_limit) is not int or token_limit < 128):
        raise ValueError("Invalid experiment token limit")
    mode = "contract_test" if model is not None else "live_agent"
    store = AuditStore(runtime / "audit.sqlite3")
    settings: ModelConfig | None = None
    configuration_error: Exception | None = None
    try:
        settings = load_config(config, root)
    except Exception as exc:
        configuration_error = exc
    if settings is not None:
        secret = os.environ.get(settings.api_key_env, "")
        if secret:
            store.add_secret(secret)

    model_info = settings.public_dict() if settings is not None else {}
    model_info["adapter"] = "injected_contract_model" if model is not None else "ChatOpenAI"
    model_info["variant"] = variant
    run = store.start_run(
        question, list(doc_ids), session_id=session_id, model_info=model_info, mode=mode
    )
    task_id = run["task_id"]
    session_id = run["session_id"]
    context: dict = {
        "model_calls": 0,
        "tool_calls": 0,
        "tool_observations": 0,
        "selected_documents": [],
        "status": "running",
        "termination_reason": None,
        "report": None,
        "error": None,
        "retrieval_configuration": None,
        "index_version": None,
        "report_repairs": 0,
        "experience_provision_event_id": None,
        "needs_report_repair": False,
        "start_time": time.monotonic(),
        "token_usage": {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0,
                        "reported_calls": 0, "unreported_calls": 0},
    }
    knowledge_service: dict = {}
    pending_knowledge: list[dict] = []

    def event(event_type: str, name: str, **kwargs: Any) -> None:
        store.record_event(task_id, session_id, event_type, name, **kwargs)

    def stop(status: str, reason: str, error: dict | None = None) -> None:
        context.update(status=status, termination_reason=reason, error=error)
        if error:
            event("run_error", reason, error=error)

    def finish() -> dict:
        if variant == "K" and knowledge_service:
            service = knowledge_service["service"]
            try:
                knowledge = service.finalize_knowledge_usage()
            except Exception as exc:
                knowledge = {**service.knowledge_summary(), "usage_logging_status": "failed",
                             "error": _safe_error("knowledge_usage_logging_failed", exc)}
                event("run_error", "knowledge_usage_logging_failed", error=knowledge["error"])
            context["knowledge"] = knowledge
            if context["report"] is not None:
                context["report"]["knowledge"] = knowledge
        store.finish_run(
            task_id,
            status=context["status"],
            report=context["report"],
            termination_reason=context["termination_reason"],
            model_calls=context["model_calls"],
            tool_calls=context["tool_calls"],
            error=context["error"],
        )
        return {
            "task_id": task_id,
            "session_id": session_id,
            "mode": mode,
            "variant": variant,
            "retrieval_configuration": context["retrieval_configuration"],
            "index_version": context["index_version"],
            "iteration_profile": iteration_profile if public_profile else None,
            "report_repair_attempts": context["report_repairs"],
            "runtime_directory": str(runtime.resolve()),
            "elapsed_seconds": round(time.monotonic() - context["start_time"], 6),
            "token_usage": context["token_usage"],
            "model_cost": {"amount": None, "currency": None,
                           "reason": "No verified price configured; token usage is separate"},
            **({"knowledge": context.get("knowledge")} if variant == "K" else {}),
            **({"experience": {"packet_sha256": packet_digest(experience_packet),
                "provision_event_id": context["experience_provision_event_id"],
                "provided_to_invocation": context["experience_provision_event_id"] is not None}}
               if experience_packet is not None else {}),
            **{key: context[key] for key in (
                "status", "report", "model_calls", "tool_calls", "termination_reason", "error"
            )},
        }

    if configuration_error is not None:
        stop("configuration_missing", "configuration_invalid", _safe_error(
            "configuration_invalid", configuration_error
        ))
        return finish()
    assert settings is not None
    if model is None and (missing := missing_configuration(settings)):
        stop("configuration_missing", "configuration_missing", {
            "code": "configuration_missing", "missing": missing
        })
        return finish()
    if variant not in {"A", "B", "V", "K"}:
        stop("invalid_task", "invalid_variant", _safe_error("variant_must_be_A_B_V_or_K"))
        return finish()
    if variant == "A" and retrieval_options is not None:
        stop("invalid_task", "retrieval_options_require_B", _safe_error(
            "retrieval_options_require_B"
        ))
        return finish()
    if variant not in {"V", "K"} and claims is not None:
        stop("invalid_task", "claims_require_V", _safe_error("claims_require_V"))
        return finish()
    if variant != "K" and (knowledge_context is not None or knowledge_options is not None):
        stop("invalid_task", "knowledge_options_require_K", _safe_error("knowledge_options_require_K"))
        return finish()
    if not question.strip() or not doc_ids or len(doc_ids) != len(set(doc_ids)):
        stop("invalid_task", "invalid_task", _safe_error("nonempty_question_unique_docs_required"))
        return finish()

    try:
        verification_claims = None
        verification_error_type = ReportValidationError
        if public_profile:
            from enterprise_agent.benchmark_tools import (
                BenchmarkReport,
                BenchmarkToolService,
                validate_benchmark_report,
            )
            from enterprise_agent.public_benchmark_data import PublicBenchmarkCatalog

            benchmark_task = experiment.get("benchmark_task")
            task_fields = {"sample_id", "statement", "table_id", "split", "official_split",
                           "source_annotation_path", "statement_index", "language"}
            if (not isinstance(benchmark_task, dict) or set(benchmark_task) - task_fields
                    or not {"sample_id", "statement", "table_id", "language"} <= set(benchmark_task)
                    or not all(isinstance(benchmark_task[field], str) and benchmark_task[field].strip()
                               for field in ("sample_id", "statement", "table_id", "language"))
                    or benchmark_task["language"] != "en"
                    or list(doc_ids) != [benchmark_task["table_id"]] or claims is not None):
                stop("invalid_task", "invalid_public_benchmark_task", _safe_error(
                    "public_task_must_be_label_free_original_statement_table_id"))
                return finish()
            catalog = PublicBenchmarkCatalog(root, experiment.get("benchmark_version"))
            delivery = None
            knowledge_mode = experiment.get("knowledge_mode", "autonomous")
            if knowledge_mode not in {"autonomous", "program_prefetch"}:
                raise ValueError("Unknown public knowledge calling mode")
            prefetch_options = dict(experiment.get("prefetch_options") or {})
            if set(prefetch_options) - {"limit", "kinds"}:
                raise ValueError("Prefetch accepts only trusted limit/kinds, never answers or query labels")
            if variant == "K":
                from enterprise_agent.knowledge_prefetch import KnowledgeDelivery
                from enterprise_agent.knowledge_store import KnowledgeStore
                from enterprise_agent.knowledge_validation import KnowledgeValidator

                options = dict(knowledge_options or {})
                if set(options) - {"actor_id"}:
                    raise ValueError("Knowledge options accept only trusted actor_id")
                public_context = {"doc_ids": list(doc_ids), "task_types": ["tabfact_verification"]}
                supplied_context = dict(knowledge_context or {})
                if set(supplied_context) - {"available_on"}:
                    raise ValueError("Public tasks do not accept fabricated company/year contexts")
                public_context.update(supplied_context)
                managed = KnowledgeStore(root, db_path=experiment.get("knowledge_db_path")
                                         or runtime / "knowledge.sqlite3",
                                         policy=experiment.get("knowledge_policy"),
                                         audit_db_path=runtime / "audit.sqlite3",
                                         origin_runtime_dir=runtime)
                managed.validator = KnowledgeValidator(root, origin_runtime_dir=runtime,
                                                       public_catalog=catalog)
                delivery = KnowledgeDelivery(managed, public_context,
                                             options.get("actor_id", "local_student"),
                                             task_id, session_id, store)
            service = BenchmarkToolService(catalog, benchmark_task["table_id"], store,
                                           task_id, session_id, knowledge_delivery=delivery,
                                           frozen_top_k=5, tool_contract=iteration_profile["tool_contract"])
            if delivery is not None:
                service.knowledge_context = copy_context = dict(delivery.context)
                knowledge_service["service"] = service
                event("configuration", "managed_knowledge", result={
                    "actor_id": delivery.actor_id, "context": copy_context,
                    "read_policy": "published_applicable_permission_checked_only",
                    "calling_mode": knowledge_mode, "write_policy": "frozen_readonly",
                })
            context["retrieval_configuration"] = service.retrieval_configuration
            context["index_version"] = service.index_version
            event("configuration", "public_benchmark_task", result=benchmark_task)
        else:
            catalog = DataCatalog(root)
        if variant in {"V", "K"} and not public_profile:
            from enterprise_agent.verification import normalize_claims

            try:
                verification_claims = list(normalize_claims(claims).values())
            except (ValueError, TypeError) as exc:
                stop("invalid_task", "invalid_verification_claims", _safe_error(
                    "invalid_verification_claims", exc
                ))
                return finish()
        if variant in {"B", "V", "K"} and not public_profile:
            from enterprise_agent.rag_tools import RAGToolService
            from enterprise_agent.retrieval import EvidenceIndex

            index = (EvidenceIndex(root, config=experiment["retrieval_config"])
                     if experiment.get("retrieval_config") is not None else EvidenceIndex(root))
            if variant in {"V", "K"}:
                from enterprise_agent.verification import (
                    VerificationReport,
                    VerificationValidationError,
                    validate_verification_report,
                )
                from enterprise_agent.verification_tools import VerificationToolService

                verification_error_type = VerificationValidationError
                if variant == "K":
                    from enterprise_agent.knowledge_tools import KnowledgeToolService
                    service = KnowledgeToolService(
                        catalog, list(doc_ids), store, task_id, session_id, index,
                        claims=verification_claims, retrieval_options=retrieval_options,
                        knowledge_context=knowledge_context, knowledge_options=knowledge_options,
                        execution_mode=mode,
                        runtime_dir=runtime if experiment else None,
                        knowledge_db_path=experiment.get("knowledge_db_path"),
                        knowledge_policy=experiment.get("knowledge_policy"),
                        readonly_knowledge=bool(experiment.get("readonly_knowledge", False)),
                    )
                    knowledge_service["service"] = service
                    event("configuration", "managed_knowledge", result={
                        "actor_id": service.actor_id, "context": service.knowledge_context,
                        "read_policy": "published_applicable_permission_checked_only",
                        "agent_write_policy": "draft_or_issue_only_no_review_or_publication",
                    })
                else:
                    service = VerificationToolService(
                        catalog, list(doc_ids), store, task_id, session_id, index,
                        claims=verification_claims, retrieval_options=retrieval_options,
                        runtime_dir=runtime if experiment else None,
                    )
                event("configuration", "verification_claims", result={
                    "claims": [item.model_dump(mode="json") for item in verification_claims],
                    "allowed_doc_ids": list(service.allowed_doc_ids),
                    "record_policy": "candidate_only_no_source_overwrite_no_long_term_memory"
                    if variant == "V" else "verification_candidate_only_managed_published_knowledge_separate",
                })
            else:
                service = RAGToolService(
                    catalog, list(doc_ids), store, task_id, session_id, index,
                    retrieval_options=retrieval_options,
                )
            context["retrieval_configuration"] = service.retrieval_configuration
            context["index_version"] = service.index_version
        elif not public_profile:
            service = ToolService(catalog, list(doc_ids), store, task_id, session_id)
        tools = service.as_langchain_tools()
        prompt_name = {"A": "system.txt", "B": "system_rag.txt",
                       "V": "system_verification.txt", "K": "system_retention.txt"}[variant]
        if experiment:
            prompt_name = "system_public_verification.txt" if public_profile else "system_verification_experiment.txt"
        prompt = (root / "prompts" / prompt_name).read_text(encoding="utf-8-sig")
        if experiment and variant == "K":
            addendum = "system_public_knowledge_addendum.txt" if public_profile else "system_knowledge_experiment_addendum.txt"
            prompt += "\n\n" + (root / "prompts" / addendum).read_text(
                encoding="utf-8-sig")
        if public_profile and iteration_profile["context_mode"] == "compact_v2":
            prompt += ("\nTool packets preserve original cells. source_ref.metadata_keys reuse exactly those source fields from the specified earlier observation. "
                       "evidence_ref encodes actual read evidence IDs losslessly: expand prefix + each decimal row_id; example is a genuine ID. "
                       "Only cite listed rows, never other rows. read_evidence accepts the expanded ID to reread original cells. "
                       "These encodings are provenance references, not answers or summaries.")
        schema_model = BenchmarkReport if public_profile else VerificationReport if variant in {"V", "K"} else AnalysisReport
        report_schema = schema_model.model_json_schema() if variant in {"B", "V", "K"} else None
        if report_schema is not None:
            schema_instruction = (
                "Use the original statement and table to predict entailed, refuted or insufficient_evidence. "
                "Cite only evidence IDs read in this task and calculations actually executed; "
                "the program checks provenance, not semantic truth."
            ) if public_profile else (
                "最终结果只提交实际 save_verification_record 返回的 record_ids 和简短 summary。"
                "逐条说法的结果、来源、原文和位置由已执行工具记录生成，禁止自行编造或覆盖。"
            ) if variant in {"V", "K"} else (
                "数值 value 必须是数字字符串，不能是 JSON 数字；calculations 不能增加 company、report_period、"
                "formula、operands 等 schema 未定义字段。需要说明公司或年份时写 statement。"
            )
            prompt += (
                "\n\n最终公开报告必须严格满足以下机器校验 JSON Schema，所有 additionalProperties=false 的对象禁止额外字段。"
                + schema_instruction
                + "\n" + json.dumps(report_schema, ensure_ascii=False, separators=(",", ":"))
            )
        event("configuration", "system_prompt", result={
            "sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
            "mode": mode,
            "variant": variant,
            "prompt_file": prompt_name,
        })
        if public_profile:
            event("configuration", "iteration_profile", result=iteration_profile)
        if model is None:
            from langchain_openai import ChatOpenAI

            model = ChatOpenAI(
                model=settings.model_name,
                base_url=settings.base_url,
                api_key=os.environ[settings.api_key_env],
                temperature=settings.temperature,
                timeout=min(settings.request_timeout_seconds, settings.timeout_seconds),
                max_retries=0,
                max_tokens=settings.max_output_tokens,
                extra_body={"thinking": {"type": settings.thinking_mode}}
                if settings.thinking_mode else None,
            )
        bound_model = model.bind_tools(tools, tool_choice="auto")
    except Exception as exc:
        stop("setup_error", "agent_setup_failed", _safe_error("agent_setup_failed", exc))
        return finish()

    def remaining_time() -> float:
        return settings.timeout_seconds - (time.monotonic() - context["start_time"])

    def model_node(state: AgentState) -> AgentState:
        remaining = remaining_time()
        if remaining <= 0:
            stop("timeout", "wall_time_budget_exhausted", _safe_error("wall_time_budget_exhausted"))
            return state
        if context["model_calls"] >= settings.max_model_calls:
            stop("budget_exhausted", "model_call_budget_exhausted", _safe_error(
                "model_call_budget_exhausted"
            ))
            return state
        finalizing = bool(public_profile and iteration_profile["finalize_last_call"]
                          and (context["model_calls"] == settings.max_model_calls - 1
                               or (iteration_profile["finalize_after_calls"] > 0
                                   and context["model_calls"] >= iteration_profile["finalize_after_calls"])))
        request_messages = list(state["messages"])
        pending_for_reservation = pending_knowledge
        if public_profile and iteration_profile["context_mode"] == "compact_v2" and pending_knowledge:
            for pending in pending_knowledge:
                preview = service.knowledge_delivery.preview_provided(pending["result"])
                preview_content = compact_json({"ok": preview["ok"], **preview["model_content"]})
                request_messages[pending["position"]] = (
                    ToolMessage(content=preview_content, tool_call_id=pending["tool_call_id"], name="search_knowledge")
                    if pending.get("tool_call_id") else HumanMessage(content=preview_content))
            pending_for_reservation = []
        prepared_messages = list(request_messages)

        def budget_message(is_final):
            return HumanMessage(content=json.dumps({
                "program_budget_status": {"model_calls_remaining_including_this": settings.max_model_calls - context["model_calls"],
                    "tool_calls_remaining": settings.max_tool_calls - context["tool_calls"],
                    "reported_tokens_used": context["token_usage"]["total_tokens"], "total_token_limit": token_limit,
                    "remaining_seconds": round(remaining, 2), "final_request_without_tools": is_final},
                "guidance": ("This is the final real model request with no tools. Return the required JSON from actual evidence already read; use insufficient_evidence if needed, never invent evidence or calculations."
                             if is_final else "Finish the required JSON as soon as current evidence permits. Avoid repeating identical reads; use only allowed named operations.")}, ensure_ascii=False))

        if public_profile and (iteration_profile["progress_feedback"] or finalizing):
            request_messages.append(budget_message(finalizing))
        details = request_budget_details(request_messages, [] if finalizing else tools,
                                         settings.max_output_tokens, pending_for_reservation)
        if (token_limit is not None and public_profile and iteration_profile["finalize_last_call"]
                and not finalizing and context["tool_observations"]
                and context["token_usage"]["total_tokens"] + details["reserved_tokens"] > token_limit):
            finalizing = True
            request_messages = prepared_messages + [budget_message(True)]
            details = request_budget_details(request_messages, [], settings.max_output_tokens, pending_for_reservation)
        if token_limit is not None:
            event("budget_admission", "model_request_reservation", result={**details,
                "reported_tokens_used": context["token_usage"]["total_tokens"], "token_limit": token_limit,
                "admitted": context["token_usage"]["total_tokens"] + details["reserved_tokens"] <= token_limit,
                "final_request_without_tools": finalizing})
            if context["token_usage"]["total_tokens"] + details["reserved_tokens"] > token_limit:
                stop("budget_exhausted", "experiment_token_reservation_exhausted")
                return state
        if pending_knowledge:
            messages = list(request_messages)
            for pending in pending_knowledge:
                supplied = service.knowledge_delivery.record_provided(
                    pending["result"], event_id=pending.get("event_id"))
                content = json.dumps({"ok": supplied["ok"], **supplied["model_content"]},
                                     ensure_ascii=False)
                if iteration_profile["context_mode"] == "compact_v2":
                    content = compact_json({"ok": supplied["ok"], **supplied["model_content"]})
                position = pending["position"]
                if pending.get("tool_call_id"):
                    messages[position] = ToolMessage(content=content,
                        tool_call_id=pending["tool_call_id"], name="search_knowledge")
                else:
                    messages[position] = HumanMessage(content=content)
            request_messages = messages
            # Transient budget messages are not duplicated in future history.
            state = {"messages": messages[:len(state["messages"])]}
            pending_knowledge.clear()
        if experience_packet is not None and context["experience_provision_event_id"] is None:
            context["experience_provision_event_id"] = store.record_event(
                task_id, session_id, "experience_provision", "provide_experience",
                result={"packet": experience_packet, "packet_sha256": packet_digest(experience_packet),
                        "boundary": "Offered to actual invocation; provider processing is not asserted"})
        if public_profile:
            event("model_input", "actual_public_request", result={
                "call_number": context["model_calls"] + 1, "context_mode": iteration_profile["context_mode"],
                "tools_enabled": not finalizing,
                "messages": [{"role": item.type, "content": item.content,
                              **({"tool_calls": item.tool_calls} if isinstance(item, AIMessage) else {}),
                              **({"tool_call_id": item.tool_call_id} if isinstance(item, ToolMessage) else {})}
                             for item in request_messages]})
        context["model_calls"] += 1
        event("model_call", "invoke", arguments={"call_number": context["model_calls"]})
        try:
            response = (model if finalizing else bound_model).invoke(
                request_messages,
                timeout=min(settings.request_timeout_seconds, remaining),
            )
            if not isinstance(response, AIMessage):
                raise TypeError("Tool-calling model must return an AIMessage")
        except Exception as exc:
            timeout_types = {
                "APITimeoutError", "ReadTimeout", "ConnectTimeout", "WriteTimeout",
                "PoolTimeout", "TimeoutException",
            }
            if isinstance(exc, TimeoutError) or type(exc).__name__ in timeout_types:
                stop("timeout", "model_request_timeout", _safe_error("model_request_timeout", exc))
            else:
                stop("model_error", "model_call_failed", _safe_error("model_call_failed", exc))
            return state
        usage = response.usage_metadata or {}
        if not usage:
            usage = response.response_metadata.get("token_usage", {})
        observed = {"input_tokens": usage.get("input_tokens", usage.get("prompt_tokens")),
                    "output_tokens": usage.get("output_tokens", usage.get("completion_tokens")),
                    "total_tokens": usage.get("total_tokens")}
        if all(type(value) is int and value >= 0 for value in observed.values()):
            for key, value in observed.items():
                context["token_usage"][key] += value
            context["token_usage"]["reported_calls"] += 1
        else:
            context["token_usage"]["unreported_calls"] += 1
        event("model_usage", "provider_usage", result={**observed,
              "provider_reported": all(type(v) is int and v >= 0 for v in observed.values()),
              "provider_model": response.response_metadata.get("model_name") or
                                response.response_metadata.get("model"),
              "system_fingerprint": response.response_metadata.get("system_fingerprint")})
        if token_limit is not None and context["token_usage"]["total_tokens"] > token_limit:
            stop("budget_exhausted", "experiment_observed_token_budget_exhausted")
            return state
        if remaining_time() <= 0:
            stop("timeout", "wall_time_budget_exhausted", _safe_error("wall_time_budget_exhausted"))
            return state
        messages = state["messages"] + [response]
        if response.tool_calls:
            event("model_response", "tool_selection", result={"tool_calls": response.tool_calls})
            if finalizing:
                stop("model_error", "tools_returned_during_final_request", _safe_error("tools_returned_during_final_request"))
                return {"messages": messages}
            return {"messages": messages}
        try:
            if not context["tool_observations"]:
                raise ReportValidationError("no_tool_observation")
            if public_profile:
                report = validate_benchmark_report(_final_text(response), service)
            elif variant in {"V", "K"}:
                report = validate_verification_report(_final_text(response), service)
            else:
                report = validate_report(
                    _final_text(response), service.evidence, service.calculations,
                    selected_documents=context["selected_documents"],
                )
            context["report"] = report
            event("model_response", "final_report", result=report)
            stop("completed", "model_final_report")
        except (ReportValidationError, verification_error_type) as exc:
            error = {"code": "report_validation_failed", "validation_code": str(exc)}
            if variant in {"B", "V", "K"}:
                # Save only the candidate's public text, not provider reasoning fields.
                # AuditStore redacts configured credentials before persistence.
                event("model_response", "rejected_report", result={
                    "candidate_text": _final_text(response), "validation_code": str(exc),
                    "repair_attempt": context["report_repairs"],
                })
                diagnostics = _report_diagnostics(_final_text(response), schema_model)
                if (context["report_repairs"] < 2
                        and context["model_calls"] < settings.max_model_calls
                        and remaining_time() > 0):
                    context["report_repairs"] += 1
                    context["needs_report_repair"] = True
                    repair_instruction = (
                        "Repair the prediction/evidence_ids/explanation/calculation_ids JSON only. "
                        "Read missing evidence or execute needed named table operations; never invent IDs. "
                        "Keep insufficient_evidence when current original sources do not support a decision. "
                        "Do not interpret schema acceptance as proof of semantic accuracy."
                    ) if public_profile else (
                        "修正最终JSON的record_ids和summary；每条输入说法都必须有本任务实际保存的候选记录。"
                        "缺少记录时调用核验及保存工具，不能编造记录ID、证据位置、状态或原文。"
                        "工具仅给出证据不足或待人工复核时保留其状态，不凭自评升级为支持。"
                    ) if variant in {"V", "K"} else (
                        "修正你上一份公开报告，使其严格满足schema与已读证据校验。禁止额外字段；"
                        "value为数字字符串，calculations不能加company/report_period。"
                        "仅引用本任务实际读取的证据和实际运算；缺证据时补充调用工具或具体拒答。"
                    )
                    repair_request = {
                        "type": "report_validation_feedback",
                        "error": error,
                        "diagnostics": diagnostics,
                        "repair_attempt": context["report_repairs"],
                        "max_report_repairs": 2,
                        "report_schema": report_schema,
                        "instruction": (
                            "整个响应必须只有一个JSON对象，首字符必须是{，末字符必须是}。"
                            "禁止Markdown围栏```、英文前言、道歉、标题或JSON对象前后的任何说明。"
                            + repair_instruction +
                            "不要新增猜测事实，不输出内部思考。只提交JSON对象。"
                        ),
                    }
                    event("report_repair", "request", result={
                        "error": error, "repair_attempt": context["report_repairs"],
                        "diagnostics": diagnostics,
                        "remaining_model_calls": settings.max_model_calls - context["model_calls"],
                    })
                    messages.append(HumanMessage(content=json.dumps(
                        repair_request, ensure_ascii=False
                    )))
                else:
                    stop("invalid_report", "report_validation_failed", error)
            else:
                stop("invalid_report", "report_validation_failed", error)
        return {"messages": messages}

    def tools_node(state: AgentState) -> AgentState:
        response = state["messages"][-1]
        messages = list(state["messages"])
        for call in response.tool_calls:
            name, arguments = call["name"], call["args"]
            if remaining_time() <= 0:
                stop("timeout", "wall_time_budget_exhausted", _safe_error(
                    "wall_time_budget_exhausted"
                ))
                result = {"ok": False, "error": "wall_time_budget_exhausted", "executed": False}
                event("tool_budget", name, arguments=arguments, result=result)
            elif context["tool_calls"] >= settings.max_tool_calls:
                stop("budget_exhausted", "tool_call_budget_exhausted", _safe_error(
                    "tool_call_budget_exhausted"
                ))
                result = {"ok": False, "error": "tool_call_budget_exhausted", "executed": False}
                event("tool_budget", name, arguments=arguments, result=result)
            elif context["status"] != "running":
                result = {"ok": False, "error": "run_already_terminated", "executed": False}
                event("tool_budget", name, arguments=arguments, result=result)
            else:
                context["tool_calls"] += 1
                try:
                    if experiment.get("readonly_knowledge") and name in {
                            "submit_knowledge_draft", "report_knowledge_issue"}:
                        raise PermissionError("Frozen experiment knowledge is read-only")
                    result = service.dispatch(name, arguments)
                    if isinstance(result, dict) and result.get("ok") is True:
                        context["tool_observations"] += 1
                        if name == "list_documents":
                            context["selected_documents"] = result.get("documents", [])
                except Exception as exc:
                    error = _safe_error("tool_execution_failed", exc)
                    event("tool_error", name, arguments=arguments, error=error)
                    stop("tool_error", "tool_execution_failed", error)
                    result = {"ok": False, "error": error, "executed": True}
            tool_content = json.dumps(result, ensure_ascii=False, default=str)
            if public_profile and iteration_profile["context_mode"] in {"compact_v1", "compact_v2"} and name != "search_knowledge":
                tool_content, projection_record = projection.project(name, result)
                event("context_projection", "tool_observation_projection", result=projection_record)
            messages.append(ToolMessage(
                content=tool_content,
                tool_call_id=call["id"], name=name,
            ))
            if public_profile and name == "search_knowledge" and result.get("query_event_id"):
                pending_knowledge.append({"position": len(messages) - 1, "result": result,
                                          "tool_call_id": call["id"], "event_id": result.get("event_id")})
        return {"messages": messages}

    def after_model(state: AgentState) -> str:
        if context["status"] == "running" and context["needs_report_repair"]:
            context["needs_report_repair"] = False
            return "repair"
        if context["status"] == "running" and state["messages"][-1].tool_calls:
            return "tools"
        return END

    def after_tools(_state: AgentState) -> str:
        return "model" if context["status"] == "running" else END

    graph = StateGraph(AgentState)
    graph.add_node("model", model_node)
    graph.add_node("tools", tools_node)
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", after_model, {
        "tools": "tools", "repair": "model", END: END,
    })
    graph.add_conditional_edges("tools", after_tools, {"model": "model", END: END})
    compiled = graph.compile()  # No checkpointer: histories never cross sessions.
    public_payload = {"benchmark": "TabFact", "task": benchmark_task} if public_profile else {}
    initial_messages = [SystemMessage(content=prompt), HumanMessage(content=json.dumps({
        "question": question, "allowed_doc_ids": list(service.allowed_doc_ids)
        if variant in {"B", "V", "K"} else list(doc_ids),
        "variant": variant, "retrieval": context["retrieval_configuration"], **public_payload,
        **({"claims": [item.model_dump(mode="json") for item in verification_claims]}
           if variant in {"V", "K"} and not public_profile else {}),
        **({"knowledge_context": service.knowledge_context,
            "knowledge_policy": "published_only_draft_submit_no_agent_review"}
           if variant == "K" else {}),
        "budgets": {"model_calls": settings.max_model_calls, "tool_calls": settings.max_tool_calls,
                    "wall_seconds": settings.timeout_seconds},
    }, ensure_ascii=False))]
    if experience_packet is not None:
        initial_messages.append(HumanMessage(content=compact_json(experience_packet)))
    if public_profile and variant == "K" and knowledge_mode == "program_prefetch":
        from enterprise_agent.knowledge_prefetch import build_prefetch_query

        searched = service.knowledge_delivery.prefetch(
            build_prefetch_query(benchmark_task["statement"]), **prefetch_options)
        initial_messages.append(HumanMessage(content=json.dumps({
            "pending_auxiliary_knowledge": searched}, ensure_ascii=False)))
        pending_knowledge.append({"position": len(initial_messages) - 1, "result": searched})
    try:
        # An inherited tracing environment must not upload source/tool contents.
        # Local SQLite is this phase's sole trace destination.
        with tracing_context(enabled=False):
            compiled.invoke(
                {"messages": initial_messages},
                config={"recursion_limit": settings.max_model_calls * 2 + 5},
            )
    except Exception as exc:
        stop("graph_error", "graph_execution_failed", _safe_error("graph_execution_failed", exc))
    if context["status"] == "running":
        stop("graph_error", "graph_ended_without_final_report", _safe_error(
            "graph_ended_without_final_report"
        ))
    return finish()


def run_verification(
    claims: list[Any],
    doc_ids: list[str],
    config: ModelConfig | dict | str | Path | None = None,
    session_id: str | None = None,
    root: str | Path = PROJECT_ROOT,
    model: Any = None,
    retrieval_options: dict | None = None,
    question: str = "逐条核验待验证说法，保存问题与候选修订建议。",
) -> dict:
    """Run the existing bounded graph in knowledge-verification mode.

    This wrapper receives claims, never evaluation labels. It neither approves
    revisions nor publishes candidates as cross-session memory.
    """
    return run_agent(
        question, doc_ids, config=config, session_id=session_id, root=root,
        model=model, variant="V", retrieval_options=retrieval_options, claims=claims,
    )
