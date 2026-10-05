"""K contracts are injected/offline fixtures, never live model evidence."""

import hashlib
import json
from datetime import date, timedelta
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from enterprise_agent.agent import run_agent
from enterprise_agent.audit import AuditStore
from enterprise_agent.catalog import DataCatalog
from enterprise_agent.config import ModelConfig
from enterprise_agent.knowledge_store import KnowledgeStore
from enterprise_agent.knowledge_tools import KnowledgeToolService
from enterprise_agent.knowledge_usage import classify_knowledge_use

from test_verification_agent import (
    DOC_ID, EVIDENCE_ID, FixtureIndex, ReactiveVerificationModel, claim, tool_call,
    verification_root as source_fixture,
)

# Register the existing fixture without duplicating its synthetic-source setup.
verification_root = source_fixture


def fact_card():
    return {"kind": "fact", "fact": {"company": "虚构甲", "report_period": "2024",
                                      "metric": "rd_investment", "value": "5000", "unit": "万元"},
            "dependencies": [{"doc_id": "d1", "source_version": "h1"}]}


def observations(status="supported", source_version="h1"):
    evidence = {"doc_id": "d1", "source_version": source_version}
    return [{"name": "read_evidence", "event_id": 2, "result": {"ok": True, **evidence}},
            {"name": "check_claim", "event_id": 3, "result": {"ok": True, "status": status,
                "check_id": "check1", "claim": {"claim_kind": "numeric_fact", "company": "虚构甲",
                    "report_period": "2024", "row_label": "研发投入", "value": "5000", "unit": "万元"},
                "checked_fields": ["company", "report_period", "source_version", "row_label", "value", "unit"],
                "evidence": [evidence]}}]


def test_fact_reuse_requires_later_actual_reads_and_structured_check():
    result = classify_knowledge_use(fact_card(), observations(), 1, "contract_test")
    assert result["outcome"] == "used_verified"
    assert result["checks"]["causal_attribution"] == "not_established"
    assert result["checks"]["execution_mode"] == "contract_test"
    assert classify_knowledge_use(fact_card(), observations(), 4, "contract_test")["outcome"] == "not_used"


def test_free_method_and_changed_source_are_not_verified_reuse():
    assert classify_knowledge_use({"kind": "method", "steps": ["核对单位"]}, observations(), 1,
                                  "contract_test")["outcome"] == "needs_review"
    assert classify_knowledge_use(fact_card(), observations(source_version="h2"), 1,
                                  "contract_test")["outcome"] == "needs_review"


def test_self_reported_use_and_unsupported_status_do_not_mint_success():
    assert classify_knowledge_use(fact_card(), [], 1, "contract_test")["outcome"] == "not_used"
    assert classify_knowledge_use(fact_card(), observations(status="insufficient_evidence"), 1,
                                  "contract_test")["outcome"] == "needs_review"
    assert classify_knowledge_use(fact_card(), observations(status="contradicted"), 1,
                                  "contract_test")["outcome"] == "rejected_inapplicable"


@pytest.fixture
def knowledge_root(verification_root):
    root = verification_root
    source = Path(__file__).resolve().parents[1] / "prompts/system_retention.txt"
    (root / "prompts/system_retention.txt").write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    store = KnowledgeStore(root)
    version = hashlib.sha256((root / "data/raw/fixture.txt").read_bytes()).hexdigest()
    payload = {"kind": "fact", "title": "模拟研发投入事实", "body": "虚构甲企业2024研发投入5000万元。",
               "why_save": "演示跨会话知识读取与当前原文复核", "verification_plan": "每次重新核对原文公司年度与单位",
               "conditions": {"companies": ["虚构甲企业"], "report_periods": ["2024"],
                              "metrics": ["rd_investment"], "task_types": ["knowledge_verification"]},
               "exceptions": [], "steps": [], "is_synthetic": True,
               "fact": {"company": "虚构甲企业", "report_period": "2024", "metric": "rd_investment",
                        "value": "5000", "unit": "万元"}, "metric_scope": "明确模拟研发投入表",
               "dependencies": [{"doc_id": DOC_ID, "source_version": version}],
               "supporting_evidence": [{"evidence_id": EVIDENCE_ID, "doc_id": DOC_ID, "source_version": version,
                                        "quote": "单位：万元\n研发投入 5000"}]}
    draft = store.submit_draft(payload, "local_student", origin={"mode": "contract_test"})
    published = store.review(draft["knowledge_id"], "approve", "local_demo", "明确模拟合同审批，不冒充独立人审",
                             expected_version=draft["version"], validation={
                                 "source_checks": [{"evidence_id": EVIDENCE_ID, "quote": "单位：万元\n研发投入 5000",
                                                    "assessment": "对照真实模拟txt的原始数字和单位"}],
                                 "semantic_review": {"decision": "supports", "rationale": "仅模拟程序合同，不当独立人审成果"},
                                 "review_mode": "program_demo", "human_review_status": "pending"})
    return root, published


class KnowledgeReactiveModel(ReactiveVerificationModel):
    def __init__(self, *, submit=False, ignore_knowledge=False, invalid_final_once=False):
        super().__init__(invalid_final_once=invalid_final_once)
        self.submit = submit
        self.ignore_knowledge = ignore_knowledge

    def invoke(self, messages, **kwargs):
        last = messages[-1]
        if isinstance(last, HumanMessage):
            request = json.loads(last.content)
            if request.get("type") != "report_validation_feedback" and not self.ignore_knowledge:
                self.initial_input = request
                self.claim = request["claims"][0]
                return tool_call("search_knowledge", {"query": "研发投入", "limit": 5})
        if isinstance(last, ToolMessage):
            result = json.loads(last.content)
            if last.name == "search_knowledge":
                assert result["ok"]
                self.knowledge_results = result["results"]
                return tool_call("read_evidence_context", {"evidence_id": EVIDENCE_ID})
            if last.name == "read_evidence_context":
                self.source_observation = result
            if last.name == "save_verification_record" and self.submit:
                self.final_report = {"record_ids": [result["record_id"]], "summary": "本次实际核验完成，知识仅提交草稿。"}
                evidence = self.source_observation
                return tool_call("submit_knowledge_draft", {"payload": {
                    "kind": "method", "title": "模拟核对单位方法", "body": "读取原文后核对单位。",
                    "why_save": "记录可复核的核对步骤", "verification_plan": "新会话重新读取原文",
                    "steps": ["读原文", "核对单位"], "exceptions": ["多列需人工复核"],
                    "is_synthetic": True, "conditions": {"task_types": ["knowledge_verification"]},
                    "origin_records": [result["record_id"]],
                    "dependencies": [{"doc_id": DOC_ID, "source_version": evidence["source_version"]}],
                    "supporting_evidence": [{"evidence_id": evidence["evidence_id"], "doc_id": DOC_ID,
                                             "source_version": evidence["source_version"], "quote": "单位：万元"}]}})
            if last.name == "submit_knowledge_draft":
                assert result["ok"] and result["card"]["status"] == "draft"
                self.submitted_draft_id = result["card"]["knowledge_id"]
                return AIMessage(content=json.dumps(self.final_report, ensure_ascii=False))
        return super().invoke(messages, **kwargs)


def run_k(root, model, **options):
    return run_agent("核验模拟研发投入说法并使用适用知识", [DOC_ID], root=root, model=model,
                     config=ModelConfig(model_name="contract-fixture"), variant="K",
                     claims=[claim(evidence_ids=[EVIDENCE_ID])],
                     knowledge_context={"metrics": ["rd_investment"]}, **options)


def test_k_actual_graph_records_read_then_source_verified_reuse(knowledge_root):
    root, published = knowledge_root
    model = KnowledgeReactiveModel(submit=True)
    result = run_k(root, model)
    assert result["mode"] == "contract_test" and result["status"] == "completed", result
    assert result["report"]["records"][0]["status"] == "supported"
    assert result["knowledge"]["reads"][0]["knowledge_id"] == published["knowledge_id"]
    assert result["knowledge"]["usage"][0]["outcome"] == "used_verified"
    assert result["knowledge"]["usage"][0]["checks"]["execution_mode"] == "contract_test"
    assert {"search_knowledge", "submit_knowledge_draft", "report_knowledge_issue"}.issubset(model.tool_names)
    assert not {"review", "publish", "approve", "revoke"}.intersection(model.tool_names)
    store = KnowledgeStore(root)
    assert store.get_card(model.submitted_draft_id, "local_student")["status"] == "draft"
    query = store.search("单位", result["knowledge"]["context"], "local_student")
    assert model.submitted_draft_id not in {row["knowledge_id"] for row in query["results"]}
    events = AuditStore(root / "runtime/audit.sqlite3").export_run(result["task_id"])["events"]
    assert any(event["event_type"] == "knowledge_read" for event in events)
    assert any(event["event_type"] == "knowledge_usage" for event in events)
    assert not any("reasoning" in event["event_type"] for event in events)


def test_v_keeps_no_knowledge_tools_or_reads_even_with_published_store(knowledge_root):
    root, _ = knowledge_root
    model = ReactiveVerificationModel()
    result = run_agent("原V核验", [DOC_ID], root=root, model=model, variant="V",
                       config=ModelConfig(model_name="contract-fixture"), claims=[claim(evidence_ids=[EVIDENCE_ID])])
    assert result["status"] == "completed" and "knowledge" not in result
    assert "search_knowledge" not in model.tool_names
    assert not any(event["event_type"].startswith("knowledge_") for event in
                   AuditStore(root / "runtime/audit.sqlite3").export_run(result["task_id"])["events"])


def test_model_self_report_without_search_does_not_create_reuse(knowledge_root):
    root, _ = knowledge_root
    result = run_k(root, KnowledgeReactiveModel(ignore_knowledge=True))
    assert result["status"] == "completed"
    assert result["knowledge"]["reads"] == result["knowledge"]["usage"] == []


def test_k_keeps_report_repair_and_call_budget(knowledge_root):
    root, _ = knowledge_root
    result = run_k(root, KnowledgeReactiveModel(invalid_final_once=True))
    assert result["status"] == "completed" and result["report_repair_attempts"] == 1
    model = KnowledgeReactiveModel()
    result = run_agent("预算不足的K合同", [DOC_ID], root=root, model=model, variant="K",
                       claims=[claim(evidence_ids=[EVIDENCE_ID])],
                       knowledge_context={"metrics": ["rd_investment"]},
                       config=ModelConfig(model_name="contract-fixture", max_tool_calls=1))
    assert result["status"] == "budget_exhausted" and result["report"] is None
    assert result["knowledge"]["usage"][0]["outcome"] == "not_used"


@pytest.fixture
def knowledge_service(knowledge_root):
    root, _ = knowledge_root
    audit = AuditStore(root / "runtime/audit.sqlite3")
    run = audit.start_run("知识工具合同", [DOC_ID], mode="contract_test")
    return KnowledgeToolService(DataCatalog(root), [DOC_ID], audit, run["task_id"], run["session_id"],
                                FixtureIndex(root), [claim()], knowledge_context={"metrics": ["rd_investment"]},
                                execution_mode="contract_test")


@pytest.mark.parametrize("args", [{"query": "研发", "actor_id": "local_reviewer"},
                                  {"query": "研发", "context": {"doc_ids": []}},
                                  {"query": "研发", "statuses": ["draft"]}])
def test_model_cannot_change_actor_context_or_visibility(knowledge_service, args):
    assert knowledge_service.dispatch("search_knowledge", args)["ok"] is False
    assert knowledge_service.knowledge_reads == []


@pytest.mark.parametrize("extra", [{"status": "published"}, {"reader_ids": ["local_reviewer"]},
                                   {"origin_tasks": ["another_task"]}, {"origin_records": ["verification_fake"]},
                                   {"supporting_evidence": [{"evidence_id": "never_read", "doc_id": DOC_ID,
                                                             "source_version": "fake"}]},
                                   {"dependencies": [{"doc_id": "not_allowed", "source_version": "fake"}]}])
def test_model_draft_cannot_mint_policy_or_provenance(knowledge_service, extra):
    payload = {"kind": "method", "title": "草稿", "body": "候选核对方法", "why_save": "可复用步骤",
               "verification_plan": "复核原文", **extra}
    assert knowledge_service.dispatch("submit_knowledge_draft", {"payload": payload})["ok"] is False


def test_issue_requires_actual_read_and_never_approves(knowledge_service):
    assert knowledge_service.dispatch("report_knowledge_issue", {"knowledge_id": "unknown", "reason": "模型认为错了"})["ok"] is False
    found = knowledge_service.dispatch("search_knowledge", {"query": "研发"})
    id_ = found["results"][0]["knowledge_id"]
    result = knowledge_service.dispatch("report_knowledge_issue", {"knowledge_id": id_, "reason": "候选反馈：需要复核适用条件"})
    assert result["ok"]
    assert knowledge_service.knowledge_store.get_card(id_, "local_student")["status"] == "pending_review"
    assert knowledge_service.dispatch("approve", {"knowledge_id": id_})["ok"] is False


def test_historical_cutoff_does_not_return_future_source_knowledge(knowledge_root):
    root, _ = knowledge_root
    audit = AuditStore(root / "runtime/audit.sqlite3")
    run = audit.start_run("历史可用时间合同", [DOC_ID], mode="contract_test")
    service = KnowledgeToolService(DataCatalog(root), [DOC_ID], audit, run["task_id"], run["session_id"],
                                   FixtureIndex(root), [claim()], retrieval_options={"available_on": "2025-03-19"},
                                   knowledge_context={"metrics": ["rd_investment"], "available_on": "2025-03-21"})
    result = service.dispatch("search_knowledge", {"query": "研发"})
    assert result["ok"] and result["results"] == []
    assert service.available_on == service.knowledge_context["available_on"] == "2025-03-19"


def test_missing_date_defaults_to_today_and_excludes_future_dependencies(knowledge_root):
    root, _ = knowledge_root
    path = root / "data/corpus/catalog.json"
    documents = json.loads(path.read_text(encoding="utf-8"))
    documents[0]["publication_date"] = (date.today() + timedelta(days=1)).isoformat()
    path.write_text(json.dumps(documents, ensure_ascii=False), encoding="utf-8")
    audit = AuditStore(root / "runtime/audit.sqlite3")
    run = audit.start_run("未来来源合同", [DOC_ID], mode="contract_test")
    service = KnowledgeToolService(DataCatalog(root), [DOC_ID], audit, run["task_id"], run["session_id"],
                                   FixtureIndex(root), [claim()], knowledge_context={"metrics": ["rd_investment"]})
    assert service.available_on == date.today().isoformat()
    assert service.dispatch("search_knowledge", {"query": "研发"})["results"] == []


def test_publication_version_race_is_not_returned_as_a_successful_read(knowledge_service, monkeypatch):
    service = knowledge_service
    actual_record = service.knowledge_store.record_read

    def raced_record(knowledge_id, version, actor_id, task_id, session_id, context, event_id=None):
        service.knowledge_store.report_issue(knowledge_id, actor_id, "模拟并发待复核", task_id, expected_version=version)
        return actual_record(knowledge_id, version, actor_id, task_id, session_id, context, event_id)

    monkeypatch.setattr(service.knowledge_store, "record_read", raced_record)
    with pytest.raises(ValueError):
        service.dispatch("search_knowledge", {"query": "研发"})
    assert service.knowledge_reads == []
