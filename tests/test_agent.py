"""Injected models below test control contracts; they are not live-agent results."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from enterprise_agent.agent import run_agent
from enterprise_agent.audit import AuditStore
from enterprise_agent.config import ModelConfig, missing_configuration


def call(name, arguments=None, identifier="call-1"):
    return AIMessage(content="", tool_calls=[{
        "name": name, "args": arguments or {}, "id": identifier, "type": "tool_call",
    }])


def incomplete_report():
    return {
        "answerable": False, "facts": [], "calculations": [], "judgments": [],
        "missing_evidence": ["当前指定资料缺少同期营业收入，无法计算研发强度。"],
    }


class ContractModel:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.seen_messages = []

    def bind_tools(self, tools, **kwargs):
        self.bound_tools = tools
        return self

    def invoke(self, messages, **kwargs):
        self.seen_messages.append(list(messages))
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return response


class ContractService:
    """A graph-node contract fixture, not a financial tool implementation."""

    def __init__(self, catalog, allowed_doc_ids, store, task_id, session_id):
        self.evidence = {}
        self.calculations = {}
        self.store, self.task_id, self.session_id = store, task_id, session_id

    def as_langchain_tools(self):
        return []

    def dispatch(self, name, args):
        if name == "read_document_fragment":
            result = {
                "ok": True, "evidence_id": "e1", "company": "虚构公司", "pdf_page": 1,
                "printed_page": "1", "report_period": "2024", "text": "研发投入 5万元",
                "is_synthetic": True,
            }
            self.evidence["e1"] = result
        elif name == "calculate":
            result = {
                "ok": True, "calculation_id": "c1", "result": "5", "unit": "%",
                "evidence_ids": ["e1"], "operation": "percentage", "operands": ["5", "100"],
            }
            self.calculations["c1"] = result
        elif name == "list_documents":
            result = {"ok": True, "documents": [{"doc_id": "fixture", "is_synthetic": True}]}
        elif name == "raise_error":
            raise RuntimeError("raw provider secret must never reach logs")
        else:
            result = {"ok": False, "error": "unknown_tool"}
        self.store.record_event(self.task_id, self.session_id, "tool_call", name,
                                arguments=args, result=result)
        return result


@pytest.fixture
def graph_fixture(tmp_path, monkeypatch):
    import enterprise_agent.catalog
    import enterprise_agent.tools

    monkeypatch.setattr(enterprise_agent.catalog, "DataCatalog", lambda root: object())
    monkeypatch.setattr(enterprise_agent.tools, "ToolService", ContractService)
    (tmp_path / "prompts").mkdir()
    source = Path(__file__).resolve().parents[1] / "prompts" / "system.txt"
    (tmp_path / "prompts" / "system.txt").write_text(source.read_text(encoding="utf-8"),
                                                   encoding="utf-8")
    return tmp_path


def test_model_chooses_tools_and_reads_their_results_before_finishing(graph_fixture):
    report = {
        "answerable": True,
        "facts": [{
            "company": "虚构公司", "report_period": "2024", "metric": "研发投入",
            "value": "5", "unit": "万元", "evidence_ids": ["e1"], "statement": "原表研发投入。",
        }],
        "calculations": [{
            "metric": "研发强度", "value": "5", "unit": "%", "evidence_ids": ["e1"],
            "calculation_id": "c1", "statement": "工具计算的研发强度。",
        }], "judgments": [], "missing_evidence": [],
    }
    model = ContractModel([
        call("read_document_fragment", {"doc_id": "fixture", "pdf_page": 1}),
        call("calculate", {"operation": "percentage", "operands": ["5", "100"]}, "call-2"),
        AIMessage(content=json.dumps(report, ensure_ascii=False)),
    ])
    result = run_agent("查询并计算", ["fixture"], ModelConfig(), root=graph_fixture, model=model)
    assert result["status"] == "completed"
    assert result["mode"] == "contract_test"
    assert (result["model_calls"], result["tool_calls"]) == (3, 2)
    assert isinstance(model.seen_messages[1][-1], ToolMessage)
    assert json.loads(model.seen_messages[1][-1].content)["evidence_id"] == "e1"
    stored = AuditStore(graph_fixture / "runtime" / "audit.sqlite3").get_run(result["task_id"])
    assert stored["report"]["calculation_records"]["c1"]["result"] == "5"


def test_evidence_insufficient_report_and_new_sessions_do_not_reuse_context(graph_fixture):
    first = ContractModel([
        call("list_documents"), AIMessage(content=json.dumps(incomplete_report(), ensure_ascii=False))
    ])
    one = run_agent("缺失问题甲", ["fixture"], ModelConfig(), root=graph_fixture, model=first)
    second = ContractModel([
        call("list_documents"), AIMessage(content=json.dumps(incomplete_report(), ensure_ascii=False))
    ])
    two = run_agent("缺失问题乙", ["fixture"], ModelConfig(), root=graph_fixture, model=second)
    assert one["status"] == two["status"] == "completed"
    assert one["session_id"] != two["session_id"]
    assert len(second.seen_messages[0]) == 2
    assert "缺失问题甲" not in str(second.seen_messages[0])
    assert two["report"]["selected_documents"][0]["doc_id"] == "fixture"


def test_refusal_report_keeps_read_source_without_a_numeric_claim(graph_fixture):
    model = ContractModel([
        call("read_document_fragment", {"doc_id": "fixture", "pdf_page": 1}),
        AIMessage(content=json.dumps(incomplete_report(), ensure_ascii=False)),
    ])
    result = run_agent("证据不足", ["fixture"], ModelConfig(), root=graph_fixture, model=model)
    assert result["status"] == "completed" and result["report"]["facts"] == []
    assert result["report"]["missing_evidence_ids"] == ["e1"]
    assert result["report"]["sources"][0]["evidence_id"] == "e1"


def test_tool_budget_limits_parallel_tool_selection(graph_fixture):
    response = AIMessage(content="", tool_calls=[
        {"name": "list_documents", "args": {}, "id": "a", "type": "tool_call"},
        {"name": "list_documents", "args": {}, "id": "b", "type": "tool_call"},
    ])
    model = ContractModel([response])
    result = run_agent("查资料", ["fixture"], ModelConfig(max_tool_calls=1),
                       root=graph_fixture, model=model)
    assert result["status"] == "budget_exhausted"
    assert result["tool_calls"] == 1 and result["model_calls"] == 1
    assert result["report"] is None
    events = AuditStore(graph_fixture / "runtime" / "audit.sqlite3").events(result["task_id"])
    assert any(event["event_type"] == "tool_budget" for event in events)


def test_model_budget_stops_a_model_that_never_finishes(graph_fixture):
    model = ContractModel([call("list_documents"), call("list_documents", identifier="call-2")])
    result = run_agent("查资料", ["fixture"], ModelConfig(max_model_calls=2),
                       root=graph_fixture, model=model)
    assert result["termination_reason"] == "model_call_budget_exhausted"
    assert result["model_calls"] == 2 and result["report"] is None


def test_unknown_tool_returns_observable_error_and_model_can_finish(graph_fixture):
    model = ContractModel([
        call("not_a_tool"), call("list_documents", identifier="call-2"),
        AIMessage(content=json.dumps(incomplete_report(), ensure_ascii=False)),
    ])
    result = run_agent("查资料", ["fixture"], ModelConfig(), root=graph_fixture, model=model)
    assert result["status"] == "completed"
    assert json.loads(model.seen_messages[1][-1].content)["error"] == "unknown_tool"


def test_no_model_configuration_produces_no_preset_answer(graph_fixture, monkeypatch):
    monkeypatch.delenv("ENTERPRISE_AGENT_API_KEY", raising=False)
    result = run_agent("查询事实", ["fixture"], ModelConfig(), root=graph_fixture)
    assert result["status"] == "configuration_missing" and result["report"] is None
    assert result["model_calls"] == 0 and result["tool_calls"] == 0
    assert "model_name" in result["error"]["missing"]


def test_model_errors_do_not_log_credentials_even_with_custom_env_name(graph_fixture, monkeypatch):
    secret = "credential-never-save-123456789"
    monkeypatch.setenv("MY_CONNECTION", secret)
    model = ContractModel([RuntimeError(f"Authorization: Bearer {secret}")])
    config = ModelConfig(api_key_env="MY_CONNECTION", model_name="contract")
    result = run_agent("查询事实", ["fixture"], config, root=graph_fixture, model=model)
    assert result["status"] == "model_error"
    store = AuditStore(graph_fixture / "runtime" / "audit.sqlite3")
    log = json.dumps(store.export_run(result["task_id"]), ensure_ascii=False)
    assert secret not in log and "Bearer" not in log
    assert result["error"]["exception_type"] == "RuntimeError"


def test_fabricated_source_is_not_accepted_as_success(graph_fixture):
    report = incomplete_report()
    report.update(answerable=True, missing_evidence=[], facts=[{
        "company": "虚构公司", "report_period": "2024", "metric": "研发投入", "value": "5",
        "unit": "万元", "evidence_ids": ["made-up"], "statement": "未经工具读取。",
    }])
    model = ContractModel([
        call("list_documents"), AIMessage(content=json.dumps(report, ensure_ascii=False))
    ])
    result = run_agent("查询事实", ["fixture"], ModelConfig(), root=graph_fixture, model=model)
    assert result["status"] == "invalid_report"
    assert result["report"] is None


def test_missing_evidence_claim_requires_actual_tool_observation(graph_fixture):
    model = ContractModel([AIMessage(content=json.dumps(incomplete_report(), ensure_ascii=False))])
    result = run_agent("查询事实", ["fixture"], ModelConfig(), root=graph_fixture, model=model)
    assert result["status"] == "invalid_report"
    assert result["error"]["validation_code"] == "no_tool_observation"


def test_actual_tool_exception_terminates_and_logs_safe_error(graph_fixture):
    model = ContractModel([call("raise_error")])
    result = run_agent("查询事实", ["fixture"], ModelConfig(), root=graph_fixture, model=model)
    assert result["status"] == "tool_error"
    assert result["tool_calls"] == 1 and result["model_calls"] == 1
    log = json.dumps(AuditStore(graph_fixture / "runtime" / "audit.sqlite3").export_run(
        result["task_id"]
    ))
    assert "raw provider secret" not in log


def test_late_model_response_cannot_be_marked_success(graph_fixture, monkeypatch):
    import enterprise_agent.agent

    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr(enterprise_agent.agent, "time", SimpleNamespace(monotonic=lambda: clock.now))

    class LateModel(ContractModel):
        def invoke(self, messages, **kwargs):
            clock.now = 2.0
            return super().invoke(messages, **kwargs)

    model = LateModel([call("list_documents")])
    result = run_agent("查询事实", ["fixture"], ModelConfig(timeout_seconds=1),
                       root=graph_fixture, model=model)
    assert result["status"] == "timeout"
    assert result["model_calls"] == 1 and result["tool_calls"] == 0
    assert result["report"] is None


def test_request_timeout_has_explicit_termination_reason(graph_fixture):
    model = ContractModel([TimeoutError("transport details must not be logged")])
    result = run_agent("查询事实", ["fixture"], ModelConfig(), root=graph_fixture, model=model)
    assert result["status"] == "timeout"
    assert result["termination_reason"] == "model_request_timeout"


def test_inherited_remote_tracing_is_disabled(graph_fixture, monkeypatch):
    from langsmith.utils import tracing_is_enabled

    monkeypatch.setenv("LANGSMITH_TRACING", "true")

    class TraceCheckingModel(ContractModel):
        def invoke(self, messages, **kwargs):
            assert tracing_is_enabled() is False
            return super().invoke(messages, **kwargs)

    model = TraceCheckingModel([
        call("list_documents"), AIMessage(content=json.dumps(incomplete_report(), ensure_ascii=False))
    ])
    result = run_agent("查询事实", ["fixture"], ModelConfig(), root=graph_fixture, model=model)
    assert result["status"] == "completed"


def test_unsafe_connection_and_inline_secrets_are_rejected(monkeypatch):
    with pytest.raises(ValueError):
        ModelConfig(base_url="https://user:secret@example.test/v1")
    with pytest.raises(ValueError):
        ModelConfig(base_url="https://example.test/v1?key=secret")
    with pytest.raises(ValueError):
        ModelConfig(api_key="inline-key")
    monkeypatch.delenv("ENTERPRISE_AGENT_API_KEY", raising=False)
    assert missing_configuration(ModelConfig()) == ["model_name", "environment:ENTERPRISE_AGENT_API_KEY"]
