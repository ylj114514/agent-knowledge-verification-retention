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
                 "knowledge_policy", "retrieval_config", "max_total_tokens"}
    if set(experiment) - permitted or (experiment and variant not in {"V", "K"}):
        raise ValueError("Trusted experiment options apply only to V/K")
    if experiment and experiment.get("prompt_profile") != "research_v1":
        raise ValueError("Unknown experiment prompt profile")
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
        "needs_report_repair": False,
        "start_time": time.monotonic(),
        "token_usage": {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0,
                        "reported_calls": 0, "unreported_calls": 0},
    }
    knowledge_service: dict = {}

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
            "report_repair_attempts": context["report_repairs"],
            "runtime_directory": str(runtime.resolve()),
            "elapsed_seconds": round(time.monotonic() - context["start_time"], 6),
            "token_usage": context["token_usage"],
            "model_cost": {"amount": None, "currency": None,
                           "reason": "No verified price configured; token usage is separate"},
            **({"knowledge": context.get("knowledge")} if variant == "K" else {}),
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
        catalog = DataCatalog(root)
        verification_claims = None
        verification_error_type = ReportValidationError
        if variant in {"V", "K"}:
            from enterprise_agent.verification import normalize_claims

            try:
                verification_claims = list(normalize_claims(claims).values())
            except (ValueError, TypeError) as exc:
                stop("invalid_task", "invalid_verification_claims", _safe_error(
                    "invalid_verification_claims", exc
                ))
                return finish()
        if variant in {"B", "V", "K"}:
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
        else:
            service = ToolService(catalog, list(doc_ids), store, task_id, session_id)
        tools = service.as_langchain_tools()
        prompt_name = {"A": "system.txt", "B": "system_rag.txt",
                       "V": "system_verification.txt", "K": "system_retention.txt"}[variant]
        if experiment:
            prompt_name = "system_verification_experiment.txt"
        prompt = (root / "prompts" / prompt_name).read_text(encoding="utf-8-sig")
        if experiment and variant == "K":
            prompt += "\n\n" + (root / "prompts" / "system_knowledge_experiment_addendum.txt").read_text(
                encoding="utf-8-sig")
        schema_model = VerificationReport if variant in {"V", "K"} else AnalysisReport
        report_schema = schema_model.model_json_schema() if variant in {"B", "V", "K"} else None
        if report_schema is not None:
            schema_instruction = (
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
        if token_limit is not None:
            # Reserve an intentionally conservative character upper bound and the
            # configured maximum completion before a request, then account actual usage.
            reserve = sum(len(str(item.content)) + 64 for item in state["messages"])
            reserve += len(json.dumps([tool.args_schema.model_json_schema() for tool in tools],
                                      ensure_ascii=False)) + settings.max_output_tokens
            if context["token_usage"]["total_tokens"] + reserve > token_limit:
                stop("budget_exhausted", "experiment_token_reservation_exhausted")
                return state
        context["model_calls"] += 1
        event("model_call", "invoke", arguments={"call_number": context["model_calls"]})
        try:
            response = bound_model.invoke(
                state["messages"],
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
            return {"messages": messages}
        try:
            if not context["tool_observations"]:
                raise ReportValidationError("no_tool_observation")
            if variant in {"V", "K"}:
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
            messages.append(ToolMessage(
                content=json.dumps(result, ensure_ascii=False, default=str),
                tool_call_id=call["id"], name=name,
            ))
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
    try:
        # An inherited tracing environment must not upload source/tool contents.
        # Local SQLite is this phase's sole trace destination.
        with tracing_context(enabled=False):
            compiled.invoke(
                {"messages": [
                    SystemMessage(content=prompt),
                    HumanMessage(content=json.dumps({
                        "question": question,
                        "allowed_doc_ids": list(service.allowed_doc_ids)
                        if variant in {"B", "V", "K"} else list(doc_ids),
                        "variant": variant,
                        "retrieval": context["retrieval_configuration"],
                        **({"claims": [item.model_dump(mode="json") for item in
                                       verification_claims]} if variant in {"V", "K"} else {}),
                        **({"knowledge_context": service.knowledge_context,
                            "knowledge_policy": "published_only_draft_submit_no_agent_review"}
                           if variant == "K" else {}),
                        "budgets": {
                            "model_calls": settings.max_model_calls,
                            "tool_calls": settings.max_tool_calls,
                            "wall_seconds": settings.timeout_seconds,
                        },
                    }, ensure_ascii=False)),
                ]},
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
