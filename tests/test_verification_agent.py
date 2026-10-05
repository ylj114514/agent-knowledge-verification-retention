"""V-mode graph contracts consume actual tools; injected models are not live LLMs."""

import hashlib
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from enterprise_agent.agent import _report_diagnostics, run_agent, run_verification
from enterprise_agent.audit import AuditStore
from enterprise_agent.catalog import DataCatalog
from enterprise_agent.config import ModelConfig
from enterprise_agent.verification import VerificationReport


DOC_ID = "synthetic_alpha_2024"
EVIDENCE_ID = "verification-contract-index:synthetic_alpha_2024:p1:L1-4"


class FixtureIndex:
    """Retrieval interface fixture; no pretend BGE or model-generated truth."""

    index_version = "verification-contract-index"
    config = {"mode": "bm25", "top_k": 5, "rrf_k": 60, "candidate_k": 20}

    def __init__(self, root):
        self.catalog = DataCatalog(root)

    def assert_current(self):
        pass

    def search(self, query, **kwargs):
        results = []
        if DOC_ID in kwargs["doc_ids"]:
            results.append({"evidence_id": EVIDENCE_ID, "doc_id": DOC_ID,
                            "pdf_page": 1, "line_start": 1, "line_end": 4,
                            "snippet": "模拟资料，必须读取原文"})
        return {"ok": True, "results": results, "query": query, "mode": kwargs["mode"],
                "index_version": self.index_version, "config": self.config}

    def read(self, evidence_id, doc_ids=None, available_on=None):
        if evidence_id != EVIDENCE_ID or DOC_ID not in doc_ids:
            raise ValueError("outside contract scope")
        fragment = self.catalog.read_fragment(DOC_ID, 1, max_lines=4)
        return {**fragment, "evidence_id": evidence_id, "index_version": self.index_version,
                "source_version": fragment["sha256"]}


@pytest.fixture
def verification_root(tmp_path, monkeypatch):
    text = "2024 年度研发数据\n单位：万元\n研发投入 5000\n营业收入 100000"
    raw = tmp_path / "data" / "raw"
    raw.mkdir(parents=True)
    (raw / "fixture.txt").write_text(text, encoding="utf-8")
    corpus = tmp_path / "data" / "corpus"
    corpus.mkdir()
    (corpus / f"{DOC_ID}.json").write_text(json.dumps([{
        "pdf_page": 1, "printed_page": "1", "parse_status": "synthetic_fixture",
        "text": text,
    }], ensure_ascii=False), encoding="utf-8")
    (corpus / "catalog.json").write_text(json.dumps([{
        "doc_id": DOC_ID, "company": "虚构甲企业", "report_period": "2024",
        "publication_date": "2025-03-20", "is_synthetic": True,
        "sha256": hashlib.sha256((raw / "fixture.txt").read_bytes()).hexdigest(),
        "url": "synthetic://verification-contract", "raw_path": "data/raw/fixture.txt",
        "pages_path": f"data/corpus/{DOC_ID}.json",
    }], ensure_ascii=False), encoding="utf-8")
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    source = Path(__file__).resolve().parents[1] / "prompts"
    for name in ("system.txt", "system_rag.txt", "system_verification.txt"):
        (prompts / name).write_text((source / name).read_text(encoding="utf-8"), encoding="utf-8")
    module = ModuleType("enterprise_agent.retrieval")
    module.EvidenceIndex = FixtureIndex
    monkeypatch.setitem(sys.modules, "enterprise_agent.retrieval", module)
    return tmp_path


def claim(**overrides):
    return {"claim_id": "rd_check", "claim_kind": "numeric_fact",
            "statement": "虚构甲企业2024年研发投入5000万元，待核验。",
            "company": "虚构甲企业", "report_period": "2024", "row_label": "研发投入",
            "value": "5000", "unit": "万元", **overrides}


def tool_call(name, args=None, identifier="call"):
    return AIMessage(content="", tool_calls=[{
        "name": name, "args": args or {}, "id": identifier, "type": "tool_call",
    }])


class ReactiveVerificationModel:
    """Select subsequent tools from observations; final labels come from core checks."""

    def __init__(self, invalid_final_once=False):
        self.invalid_final_once = invalid_final_once
        self.feedback = []
        self.seen_messages = []

    def bind_tools(self, tools, **kwargs):
        self.tool_names = {tool.name for tool in tools}
        return self

    def invoke(self, messages, **kwargs):
        self.seen_messages.append(list(messages))
        if isinstance(messages[-1], HumanMessage):
            request = json.loads(messages[-1].content)
            if request.get("type") == "report_validation_feedback":
                self.feedback.append(request)
                return AIMessage(content=json.dumps(self.final_report, ensure_ascii=False))
            self.initial_input = request
            self.claim = request["claims"][0]
            if self.claim["evidence_ids"]:
                return tool_call("read_evidence_context", {
                    "evidence_id": self.claim["evidence_ids"][0], "context_lines": 8,
                })
            return tool_call("search_evidence", {"query": self.claim["row_label"] or "研发"})
        assert isinstance(messages[-1], ToolMessage)
        observation = json.loads(messages[-1].content)
        assert observation["ok"], observation
        name = messages[-1].name
        if name == "search_evidence":
            return tool_call("read_evidence_context", {
                "evidence_id": observation["results"][0]["evidence_id"], "context_lines": 8,
            })
        if name == "read_evidence_context":
            return tool_call("check_claim", {
                "claim_id": self.claim["claim_id"], "evidence_ids": [observation["evidence_id"]],
            })
        if name == "check_claim":
            self.checked_status = observation["status"]
            return tool_call("save_verification_record", {
                "claim_id": self.claim["claim_id"], "check_ids": [observation["check_id"]],
                "suggestion": "保留实际检查结果；修订需另行审核。", "pending_questions": [],
            })
        if name == "save_verification_record":
            self.final_report = {"record_ids": [observation["record_id"]],
                                 "summary": "完成本条说法的可执行检查，候选记录未发布。"}
            report = {**self.final_report, "status": "unsupported_extra_field"}
            return AIMessage(content=json.dumps(
                report if self.invalid_final_once else self.final_report, ensure_ascii=False,
            ))
        raise AssertionError(f"Unexpected tool: {name}")


@pytest.mark.parametrize("overrides,expected", [
    ({}, "supported"),
    ({"unit": "亿元", "statement": "模拟错误：研发投入5000亿元。"}, "contradicted"),
    ({"report_period": "2023", "statement": "模拟错误：2023研发投入5000万元。"},
     "contradicted"),
    ({"row_label": "不存在的未披露指标", "statement": "待查缺失指标。"}, "insufficient_evidence"),
    ({"claim_kind": "contextual_statement", "statement": "研发具有行业领先性，待人工核验。"},
     "needs_human_review"),
])
def test_v_consumes_actual_checks_and_saves_candidate(verification_root, overrides, expected):
    model = ReactiveVerificationModel()
    result = run_verification([claim(**overrides)], [DOC_ID], ModelConfig(),
                              root=verification_root, model=model)
    assert result["status"] == "completed", result
    assert result["mode"] == "contract_test" and result["variant"] == "V"
    assert (result["model_calls"], result["tool_calls"]) == (5, 4)
    assert {"read_source_page", "read_evidence_context", "check_claim",
            "save_verification_record"} <= model.tool_names
    report = result["report"]
    assert report["report_kind"] == "knowledge_verification"
    assert report["records"][0]["status"] == expected == model.checked_status
    assert report["publication_status"] == "candidate_only"
    assert report["summary_kind"] == "model_explanation_not_verification"
    stored = AuditStore(verification_root / "runtime" / "audit.sqlite3")
    exported = stored.export_run(result["task_id"])
    assert exported["run"]["report"]["records"][0]["claim_id"] == "rd_check"
    assert any(item["name"] == "verification_claims" for item in exported["events"])
    assert "标准答案" not in json.dumps(model.initial_input, ensure_ascii=False)
    assert any(isinstance(message, ToolMessage) for message in model.seen_messages[-1])


def test_v_known_id_uses_context_without_required_search(verification_root):
    model = ReactiveVerificationModel()
    result = run_agent("核验指定片段", [DOC_ID], ModelConfig(), root=verification_root,
                       variant="V", claims=[claim(evidence_ids=[EVIDENCE_ID])], model=model)
    assert result["status"] == "completed", result
    assert (result["model_calls"], result["tool_calls"]) == (4, 3)
    assert model.initial_input["allowed_doc_ids"] == [DOC_ID]


def test_v_invalid_final_gets_own_schema_feedback(verification_root):
    model = ReactiveVerificationModel(invalid_final_once=True)
    result = run_verification([claim()], [DOC_ID], ModelConfig(),
                              root=verification_root, model=model)
    assert result["status"] == "completed", result
    assert result["report_repair_attempts"] == 1
    assert model.feedback[0]["report_schema"]["properties"].keys() == {"record_ids", "summary"}
    assert model.feedback[0]["diagnostics"]["code"] == "schema_validation_failed_without_echo"
    assert "unsupported_extra_field" not in json.dumps(model.feedback)


class RepeatingFakeReportModel:
    """This deliberately fails; a confidence statement cannot mint a saved record."""

    def bind_tools(self, tools, **kwargs):
        return self

    def invoke(self, messages, **kwargs):
        if len(messages) == 2:
            return tool_call("list_documents")
        return AIMessage(content=json.dumps({"record_ids": ["invented-record"],
                                             "summary": "我很确信内容正确。"}, ensure_ascii=False))


def test_v_rejects_unsaved_fabrication_after_bounded_repairs(verification_root):
    result = run_verification([claim()], [DOC_ID], ModelConfig(), root=verification_root,
                              model=RepeatingFakeReportModel())
    assert result["status"] == "invalid_report" and result["report"] is None
    assert result["report_repair_attempts"] == 2 and result["model_calls"] == 4
    assert result["error"]["validation_code"] == "verification_record_not_saved_in_current_task"


def test_v_cannot_finish_unchecked_when_budget_exhausted(verification_root):
    result = run_verification([claim()], [DOC_ID], ModelConfig(max_tool_calls=1),
                              root=verification_root, model=ReactiveVerificationModel())
    assert result["status"] == "budget_exhausted" and result["report"] is None
    assert result["tool_calls"] == 1
    assert result["termination_reason"] == "tool_call_budget_exhausted"


@pytest.mark.parametrize("claims", [[], [claim(), claim()]])
def test_v_invalid_claim_input_never_invokes_model(verification_root, claims):
    result = run_verification(claims, [DOC_ID], ModelConfig(), root=verification_root,
                              model=ReactiveVerificationModel())
    assert result["status"] == "invalid_task"
    assert result["model_calls"] == result["tool_calls"] == 0
    assert result["error"]["code"] == "invalid_verification_claims"


def test_a_cannot_silently_accept_verification_claims(verification_root):
    result = run_agent("测试原模式", [DOC_ID], ModelConfig(), root=verification_root,
                       model=ReactiveVerificationModel(), claims=[claim()])
    assert result["status"] == "invalid_task" and result["error"]["code"] == "claims_require_V"


def test_verification_schema_diagnostics_never_echo_input_values():
    diagnostics = _report_diagnostics(json.dumps({"record_ids": [], "summary": "private input"}),
                                       VerificationReport)
    assert "private input" not in json.dumps(diagnostics)
    assert diagnostics["errors"][0]["loc"] == ["record_ids"]


def test_v_missing_connection_has_no_preset_answer(verification_root, monkeypatch):
    monkeypatch.delenv("ENTERPRISE_AGENT_API_KEY", raising=False)
    result = run_verification([claim()], [DOC_ID], ModelConfig(), root=verification_root)
    assert result["status"] == "configuration_missing" and result["report"] is None
    assert result["model_calls"] == result["tool_calls"] == 0
