"""One bounded, model-driven LangGraph agent; no checkpoint or long-term memory."""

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

from enterprise_agent.config import PROJECT_ROOT, ModelConfig, load_config, missing_configuration
from enterprise_agent.report import ReportValidationError, validate_report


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


def run_agent(
    question: str,
    doc_ids: list[str],
    config: ModelConfig | dict | str | Path | None = None,
    session_id: str | None = None,
    root: str | Path = PROJECT_ROOT,
    model: Any = None,
    variant: str = "A",
    retrieval_options: dict | None = None,
) -> dict:
    """Run tools chosen by the supplied tool-calling model.

    Injected models are labelled ``contract_test`` and cannot be logged as live
    experiments. Missing real connection configuration yields no preset answer.
    Only the current question and this run's tool messages enter the model.
    """
    from enterprise_agent.audit import AuditStore
    from enterprise_agent.catalog import DataCatalog
    from enterprise_agent.tools import ToolService

    root = Path(root)
    mode = "contract_test" if model is not None else "live_agent"
    store = AuditStore(root / "runtime" / "audit.sqlite3")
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
        "start_time": time.monotonic(),
    }

    def event(event_type: str, name: str, **kwargs: Any) -> None:
        store.record_event(task_id, session_id, event_type, name, **kwargs)

    def stop(status: str, reason: str, error: dict | None = None) -> None:
        context.update(status=status, termination_reason=reason, error=error)
        if error:
            event("run_error", reason, error=error)

    def finish() -> dict:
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
    if variant not in {"A", "B"}:
        stop("invalid_task", "invalid_variant", _safe_error("variant_must_be_A_or_B"))
        return finish()
    if variant == "A" and retrieval_options is not None:
        stop("invalid_task", "retrieval_options_require_B", _safe_error(
            "retrieval_options_require_B"
        ))
        return finish()
    if not question.strip() or not doc_ids or len(doc_ids) != len(set(doc_ids)):
        stop("invalid_task", "invalid_task", _safe_error("nonempty_question_unique_docs_required"))
        return finish()

    try:
        catalog = DataCatalog(root)
        if variant == "B":
            from enterprise_agent.rag_tools import RAGToolService
            from enterprise_agent.retrieval import EvidenceIndex

            index = EvidenceIndex(root)
            service = RAGToolService(
                catalog, list(doc_ids), store, task_id, session_id, index,
                retrieval_options=retrieval_options,
            )
            context["retrieval_configuration"] = service.retrieval_configuration
            context["index_version"] = service.index_version
        else:
            service = ToolService(catalog, list(doc_ids), store, task_id, session_id)
        tools = service.as_langchain_tools()
        prompt_name = "system_rag.txt" if variant == "B" else "system.txt"
        prompt = (root / "prompts" / prompt_name).read_text(encoding="utf-8-sig")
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
            report = validate_report(
                _final_text(response), service.evidence, service.calculations,
                selected_documents=context["selected_documents"],
            )
            context["report"] = report
            event("model_response", "final_report", result=report)
            stop("completed", "model_final_report")
        except ReportValidationError as exc:
            stop("invalid_report", "report_validation_failed", {
                "code": "report_validation_failed", "validation_code": str(exc)
            })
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
        if context["status"] == "running" and state["messages"][-1].tool_calls:
            return "tools"
        return END

    def after_tools(_state: AgentState) -> str:
        return "model" if context["status"] == "running" else END

    graph = StateGraph(AgentState)
    graph.add_node("model", model_node)
    graph.add_node("tools", tools_node)
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", after_model, {"tools": "tools", END: END})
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
                        if variant == "B" else list(doc_ids),
                        "variant": variant,
                        "retrieval": context["retrieval_configuration"],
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
