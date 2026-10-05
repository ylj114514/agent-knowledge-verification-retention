"""RAG control contracts use injected models, never claimed as live results."""

import json
import re
import sys
from pathlib import Path
from types import ModuleType

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from enterprise_agent.agent import _report_diagnostics, run_agent
from enterprise_agent.audit import AuditStore
from enterprise_agent.catalog import DataCatalog
from enterprise_agent.config import ModelConfig
from enterprise_agent.rag_tools import RAGToolService


class FixtureIndex:
    """A deterministic interface fixture over the test corpus, not BGE."""

    index_version = "contract-index-001"
    config = {"mode": "rrf", "top_k": 5, "rrf_k": 60, "candidate_k": 50}

    def __init__(self, root, config=None):
        self.catalog = DataCatalog(root)
        self.calls = []

    def assert_current(self):
        """The fake's inputs never change; real snapshot tests below use EvidenceIndex."""

    def search(self, query, **kwargs):
        self.calls.append({"query": query, **kwargs})
        documents = self.catalog.list_documents(kwargs["doc_ids"])
        results = [{
            "evidence_id": f"contract-index-001:{item['doc_id']}:p1:L1-4",
            "doc_id": item["doc_id"], "company": item["company"],
            "report_period": item["report_period"], "pdf_page": 1,
            "line_start": 1, "line_end": 4, "snippet": "研发投入、营业收入表",
        } for item in documents[:kwargs["top_k"]]]
        return {"ok": True, "query": query, "mode": kwargs["mode"],
                "index_version": self.index_version, "config": self.config,
                "filters": kwargs, "results": results}

    def read(self, evidence_id, doc_ids=None, available_on=None):
        doc_id = evidence_id.split(":")[1]
        if doc_id not in doc_ids:
            raise ValueError("outside fixture task scope")
        return {**self.catalog.read_fragment(doc_id, 1, max_lines=4),
                "evidence_id": evidence_id, "index_version": self.index_version,
                "source_version": "fixture-source-hash"}


@pytest.fixture
def rag_root(tmp_path):
    corpus = tmp_path / "data" / "corpus"
    corpus.mkdir(parents=True)
    documents = []
    for doc_id, company, period, published in [
        ("alpha_2024", "虚构甲企业", "2024", "2025-03-20"),
        ("beta_2024", "虚构乙企业", "2024", "2025-04-20"),
        ("alpha_2023", "虚构甲企业", "2023", "2024-04-01"),
    ]:
        path = corpus / f"{doc_id}.json"
        path.write_text(json.dumps([{
            "pdf_page": 1, "printed_page": "1", "parse_status": "synthetic_fixture",
            "text": f"{period} 年度研发数据\n单位：万元\n研发投入 5000\n营业收入 100000",
        }], ensure_ascii=False), encoding="utf-8")
        documents.append({
            "doc_id": doc_id, "company": company, "report_period": period,
            "publication_date": published, "is_synthetic": True,
            "sha256": "0" * 64, "pages_path": f"data/corpus/{doc_id}.json",
        })
    (corpus / "catalog.json").write_text(json.dumps(documents, ensure_ascii=False),
                                         encoding="utf-8")
    (tmp_path / "prompts").mkdir()
    source = Path(__file__).resolve().parents[1] / "prompts"
    for name in ("system.txt", "system_rag.txt"):
        (tmp_path / "prompts" / name).write_text((source / name).read_text(encoding="utf-8"),
                                                 encoding="utf-8")
    return tmp_path


def service(root, options=None):
    catalog = DataCatalog(root)
    store = AuditStore(root / "runtime" / "audit.sqlite3")
    run = store.start_run("合约工具", [item["doc_id"] for item in catalog.documents],
                          mode="contract_test")
    index = FixtureIndex(root)
    instance = RAGToolService(
        catalog, [item["doc_id"] for item in catalog.documents], store,
        run["task_id"], run["session_id"], index, options,
    )
    return instance, store, run


def test_global_scope_filters_legacy_and_new_tools(rag_root):
    tools, _, _ = service(rag_root, {
        "companies": ["虚构甲企业"], "report_periods": ["2024"],
        "available_on": "2025-04-01", "top_k": 2,
    })
    assert tools.allowed_doc_ids == ["alpha_2024"]
    result = tools.dispatch("list_documents", {})
    assert [item["doc_id"] for item in result["documents"]] == ["alpha_2024"]
    assert not tools.dispatch("read_document_fragment", {
        "doc_id": "beta_2024", "pdf_page": 1,
    })["ok"]
    assert not tools.dispatch("find_document_pages", {
        "doc_id": "alpha_2023", "keyword": "研发",
    })["ok"]
    search = tools.dispatch("search_evidence", {
        "query": "研发投入", "companies": ["虚构乙企业"],
        "report_periods": ["2023"], "available_on": "2030-01-01",
    })
    assert search["ok"] and search["results"] == []
    assert tools.index.calls[-1]["doc_ids"] == []
    assert tools.index.calls[-1]["companies"] == []
    assert tools.index.calls[-1]["available_on"] == "2025-04-01"
    assert not tools.dispatch("search_evidence", {"query": "研发", "top_k": 3})["ok"]


def test_publication_date_is_not_report_coverage_year(rag_root):
    tools, _, _ = service(rag_root, {"report_periods": ["2024"], "available_on": "2024-12-31"})
    assert tools.allowed_doc_ids == []
    result = tools.dispatch("search_evidence", {"query": "2024研发投入"})
    assert result["ok"] and result["results"] == []
    listed = tools.dispatch("list_documents", {})
    assert listed["documents"] == []
    assert {item["doc_id"] for item in listed["excluded_documents"]} == {"alpha_2024", "beta_2024"}
    assert all(set(item) == {"doc_id", "company", "report_period", "publication_date", "reason"}
               for item in listed["excluded_documents"])
    assert all(item["reason"] == "publication_after_available_on"
               for item in listed["excluded_documents"])
    assert not tools.dispatch("read_document_fragment", {"doc_id": "alpha_2024", "pdf_page": 1})["ok"]


def test_search_is_navigation_read_registers_current_task_evidence(rag_root):
    tools, store, run = service(rag_root, {"companies": ["虚构甲企业"], "report_periods": ["2024"]})
    search = tools.dispatch("search_evidence", {"query": "研发投入与营业收入"})
    identifier = search["results"][0]["evidence_id"]
    assert search["citation_ready"] is False and tools.evidence == {}
    assert not tools.dispatch("read_evidence", {"evidence_id": "another-run-id"})["ok"]
    read = tools.dispatch("read_evidence", {"evidence_id": identifier})
    assert read["ok"] and "单位：万元" in read["raw_text"]
    assert read["index_version"] == tools.index_version and identifier in tools.evidence
    events = store.events(run["task_id"])
    assert any(item["name"] == "retrieval_scope" for item in events)
    assert any(item["name"] == "search_evidence" and item["arguments"]["query"]
               for item in events)
    assert any(item["name"] == "read_evidence" and item["evidence"]
               and item["evidence"]["line_start"] == 1
               for item in events)
    second, _, _ = service(rag_root)
    assert not second.dispatch("read_evidence", {"evidence_id": identifier})["ok"]


def test_changed_index_cannot_silently_reuse_ids(rag_root):
    tools, _, _ = service(rag_root)
    tools.index.index_version = "changed-index"
    result = tools.dispatch("search_evidence", {"query": "研发投入"})
    assert result["ok"] is False and tools.offered_evidence == {}


def test_tool_schemas_retain_baseline_and_add_two_tools(rag_root):
    tools, _, _ = service(rag_root)
    schemas = {item.name: item for item in tools.as_langchain_tools()}
    assert set(schemas) == {
        "list_documents", "find_document_pages", "read_document_fragment", "convert_unit",
        "calculate", "search_evidence", "read_evidence",
    }
    assert schemas["search_evidence"].invoke({"query": "研发投入"})["ok"]


def test_b_legacy_page_read_records_versioned_citation_before_audit(rag_root):
    tools, store, run = service(rag_root)
    result = tools.dispatch("read_document_fragment", {"doc_id": "alpha_2024", "pdf_page": 1})
    assert result["ok"] and result["evidence_id"].startswith("page:contract-index-001:")
    assert result["source_version"] == "0" * 64
    assert len(result["page_sha256"]) == len(result["raw_text_sha256"]) == 64
    assert tools.evidence[result["evidence_id"]]["index_version"] == "contract-index-001"
    event = [item for item in store.events(run["task_id"])
             if item["name"] == "read_document_fragment"][-1]
    assert event["result"]["evidence_id"] == result["evidence_id"]
    assert event["evidence"]["page_sha256"] == result["page_sha256"]


@pytest.mark.parametrize("cached", [False, True])
def test_changed_real_page_refuses_b_read_navigation_and_search(rag_root, cached):
    from enterprise_agent.retrieval import EvidenceIndex, build_index, load_retrieval_config

    config = load_retrieval_config(Path(__file__).resolve().parents[1])
    config["index_dir"] = "data/indexes/contract-snapshot"
    build_index(rag_root, config=config, include_bge=False)
    index = EvidenceIndex(rag_root, config=config)
    catalog = DataCatalog(rag_root)
    if cached:
        assert "研发投入 5000" in catalog.read_fragment("alpha_2024", 1)["raw_text"]
    store = AuditStore(rag_root / "runtime" / "audit.sqlite3")
    run = store.start_run("真实索引快照合约", ["alpha_2024"], mode="contract_test")
    tools = RAGToolService(catalog, ["alpha_2024"], store, run["task_id"], run["session_id"], index,
                           {"mode": "bm25"})
    search = tools.dispatch("search_evidence", {"query": "研发投入", "mode": "bm25"})
    assert search["ok"] and search["results"]
    identifier = search["results"][0]["evidence_id"]
    path = rag_root / "data" / "corpus" / "alpha_2024.json"
    pages = json.loads(path.read_text(encoding="utf-8"))
    pages[0]["text"] = pages[0]["text"].replace("研发投入 5000", "研发投入 9999")
    path.write_text(json.dumps(pages, ensure_ascii=False), encoding="utf-8")
    for name, arguments in [
        ("list_documents", {}),
        ("read_document_fragment", {"doc_id": "alpha_2024", "pdf_page": 1}),
        ("find_document_pages", {"doc_id": "alpha_2024", "keyword": "研发投入"}),
        ("search_evidence", {"query": "研发投入", "mode": "bm25"}),
        ("read_evidence", {"evidence_id": identifier}),
    ]:
        result = tools.dispatch(name, arguments)
        assert result["ok"] is False, (name, result)
        assert "rebuild" in result["error"]["message"].lower()
    assert tools.evidence == {}


class ReactiveContractModel:
    """A deterministic tool-result consumer; this does not validate a real LLM."""

    def bind_tools(self, tools, **kwargs):
        self.tool_names = [item.name for item in tools]
        return self

    def invoke(self, messages, **kwargs):
        def call(name, arguments):
            return AIMessage(content="", tool_calls=[{
                "name": name, "args": arguments, "id": f"call-{len(messages)}",
                "type": "tool_call",
            }])

        if not isinstance(messages[-1], ToolMessage):
            self.initial_input = json.loads(messages[-1].content)
            return call("search_evidence", {"query": "2024研发投入 营业收入 单位"})
        observation = json.loads(messages[-1].content)
        if messages[-1].name == "search_evidence":
            return call("read_evidence", {"evidence_id": observation["results"][0]["evidence_id"]})
        if messages[-1].name == "read_evidence":
            self.source = observation
            self.rd = re.search(r"研发投入 (\d+)", observation["raw_text"])[1]
            self.revenue = re.search(r"营业收入 (\d+)", observation["raw_text"])[1]
            return call("calculate", {
                "operation": "percentage", "operands": [self.rd, self.revenue],
                "unit": "万元", "evidence_ids": [observation["evidence_id"]],
                "decimal_places": 2,
            })
        if messages[-1].name == "calculate":
            refs = [self.source["evidence_id"]]
            report = {
                "answerable": True,
                "facts": [{"company": self.source["company"], "report_period": "2024",
                           "metric": "rd_investment", "value": self.rd, "unit": "万元",
                           "evidence_ids": refs, "statement": "虚构表格原始研发投入。"}],
                "calculations": [{"metric": "rd_intensity", "value": observation["result"],
                                  "unit": observation["unit"], "evidence_ids": refs,
                                  "calculation_id": observation["calculation_id"],
                                  "statement": "由已读表格投入与收入计算。"}],
                "judgments": [], "missing_evidence": [], "missing_evidence_ids": [],
            }
            return AIMessage(content=json.dumps(report, ensure_ascii=False))
        raise AssertionError("Unexpected contract tool result")


def test_b_graph_search_read_compute_and_a_default_compatibility(rag_root, monkeypatch):
    fixture_module = ModuleType("enterprise_agent.retrieval")
    fixture_module.EvidenceIndex = FixtureIndex
    monkeypatch.setitem(sys.modules, "enterprise_agent.retrieval", fixture_module)
    model = ReactiveContractModel()
    result = run_agent(
        "计算虚构甲企业2024年研发强度", ["alpha_2024", "beta_2024"], ModelConfig(),
        root=rag_root, model=model, variant="B", retrieval_options={"companies": ["虚构甲企业"]},
    )
    assert result["status"] == "completed" and result["variant"] == "B"
    assert result["mode"] == "contract_test"
    assert result["model_calls"] == 4 and result["tool_calls"] == 3
    assert result["report"]["calculations"][0]["value"] == "5"
    assert result["index_version"] == "contract-index-001"
    assert model.initial_input["allowed_doc_ids"] == ["alpha_2024"]
    assert result["report"]["sources"][0]["raw_text"].startswith("2024 年度")
    stored = AuditStore(rag_root / "runtime" / "audit.sqlite3").get_run(result["task_id"])
    assert stored["model_info"]["variant"] == "B"


def test_b_cannot_cite_search_only_and_has_no_cross_session_evidence(rag_root, monkeypatch):
    fixture_module = ModuleType("enterprise_agent.retrieval")
    fixture_module.EvidenceIndex = FixtureIndex
    monkeypatch.setitem(sys.modules, "enterprise_agent.retrieval", fixture_module)

    class SearchOnlyModel(ReactiveContractModel):
        def invoke(self, messages, **kwargs):
            if not isinstance(messages[-1], ToolMessage):
                return AIMessage(content="", tool_calls=[{
                    "name": "search_evidence", "args": {"query": "研发投入"},
                    "id": "search-only", "type": "tool_call",
                }])
            identifier = json.loads(messages[-1].content)["results"][0]["evidence_id"]
            return AIMessage(content=json.dumps({
                "answerable": True, "facts": [{"company": "虚构甲企业", "report_period": "2024",
                                              "metric": "rd_investment", "value": "5000",
                                              "unit": "万元", "evidence_ids": [identifier],
                                              "statement": "未实际读取的数值。"}],
                "calculations": [], "judgments": [], "missing_evidence": [],
            }, ensure_ascii=False))

    result = run_agent("查询研发投入", ["alpha_2024"], ModelConfig(), root=rag_root,
                       model=SearchOnlyModel(), variant="B")
    assert result["status"] == "invalid_report"
    assert result["error"]["validation_code"] == "citation_not_read_in_current_task"


def test_bom_model_config_and_optional_thinking_mode(tmp_path):
    path = tmp_path / "model.json"
    path.write_text(json.dumps({"model_name": "contract", "thinking_mode": "disabled"}),
                    encoding="utf-8-sig")
    config = ModelConfig.from_file(path)
    assert config.model_name == "contract" and config.thinking_mode == "disabled"
    with pytest.raises(ValueError):
        ModelConfig(thinking_mode="secret")


class RepairContractModel(ReactiveContractModel):
    """React to schema feedback using this fixture's actual tool-derived candidate."""

    def __init__(self, always_invalid=False, request_tool_on_repair=False):
        self.always_invalid = always_invalid
        self.request_tool_on_repair = request_tool_on_repair
        self.feedback = []

    def invoke(self, messages, **kwargs):
        if isinstance(messages[-1], HumanMessage):
            request = json.loads(messages[-1].content)
            if request.get("type") == "report_validation_feedback":
                self.feedback.append(request)
                if self.request_tool_on_repair:
                    return AIMessage(content="", tool_calls=[{
                        "name": "list_documents", "args": {}, "id": "repair-tool",
                        "type": "tool_call",
                    }])
                return AIMessage(content=json.dumps(
                    self.invalid_report if self.always_invalid else self.valid_report,
                    ensure_ascii=False,
                ))
        response = super().invoke(messages, **kwargs)
        if isinstance(messages[-1], ToolMessage) and messages[-1].name == "calculate":
            self.valid_report = json.loads(response.content)
            self.invalid_report = {
                **self.valid_report, "unsupported_extra_field": "invalid field",
            }
            return AIMessage(content=json.dumps(self.invalid_report, ensure_ascii=False))
        return response


def _fixture_index_module(monkeypatch):
    fixture_module = ModuleType("enterprise_agent.retrieval")
    fixture_module.EvidenceIndex = FixtureIndex
    monkeypatch.setitem(sys.modules, "enterprise_agent.retrieval", fixture_module)


def test_b_rejected_report_gets_safe_schema_feedback_and_model_repairs(rag_root, monkeypatch):
    _fixture_index_module(monkeypatch)
    model = RepairContractModel()
    result = run_agent("计算虚构甲企业研发强度", ["alpha_2024"], ModelConfig(),
                       root=rag_root, model=model, variant="B")
    assert result["status"] == "completed" and result["report_repair_attempts"] == 1
    assert result["model_calls"] == 5 and result["tool_calls"] == 3
    feedback = model.feedback[0]
    assert feedback["error"]["validation_code"] == "invalid_report_schema"
    assert feedback["report_schema"]["additionalProperties"] is False
    assert "company" not in feedback["report_schema"]["$defs"]["Calculation"]["properties"]
    assert feedback["diagnostics"] == {
        "code": "schema_validation_failed_without_echo",
        "errors": [{"loc": ["unsupported_extra_field"], "type": "extra_forbidden"}],
    }
    assert "standard_answer" not in feedback and "facts" not in feedback
    events = AuditStore(rag_root / "runtime" / "audit.sqlite3").events(result["task_id"])
    rejected = [item for item in events if item["name"] == "rejected_report"]
    assert len(rejected) == 1 and "unsupported_extra_field" in rejected[0]["result"]["candidate_text"]
    assert any(item["name"] == "final_report" for item in events)


def test_b_repair_has_two_attempt_limit_and_never_expands_model_budget(rag_root, monkeypatch):
    _fixture_index_module(monkeypatch)
    endless = RepairContractModel(always_invalid=True)
    result = run_agent("计算虚构甲企业研发强度", ["alpha_2024"], ModelConfig(),
                       root=rag_root, model=endless, variant="B")
    assert result["status"] == "invalid_report" and result["report"] is None
    assert result["report_repair_attempts"] == 2 and result["model_calls"] == 6
    assert len(endless.feedback) == 2
    exhausted = RepairContractModel(request_tool_on_repair=True)
    limited = run_agent("计算虚构甲企业研发强度", ["alpha_2024"], ModelConfig(max_model_calls=5),
                        root=rag_root, model=exhausted, variant="B")
    assert limited["status"] == "budget_exhausted" and limited["report"] is None
    assert limited["model_calls"] == 5 and limited["tool_calls"] == 4
    assert limited["termination_reason"] == "model_call_budget_exhausted"
    assert limited["report_repair_attempts"] == 1


def test_b_rejected_candidate_is_redacted_and_provider_reasoning_not_saved(rag_root, monkeypatch):
    _fixture_index_module(monkeypatch)
    credential = "known-credential-for-contract-only"
    monkeypatch.setenv("CUSTOM_CONNECTION", credential)

    class SecretCandidateModel(ReactiveContractModel):
        def invoke(self, messages, **kwargs):
            if isinstance(messages[-1], HumanMessage):
                return AIMessage(content="", tool_calls=[{
                    "name": "list_documents", "args": {}, "id": "catalog-only",
                    "type": "tool_call",
                }])
            return AIMessage(content=f"Invalid public report {credential}",
                             additional_kwargs={"reasoning_content": "private-reasoning-sentinel"})

    result = run_agent("查询研发投入", ["alpha_2024"],
                       ModelConfig(api_key_env="CUSTOM_CONNECTION", max_model_calls=2),
                       root=rag_root, model=SecretCandidateModel(), variant="B")
    assert result["status"] == "invalid_report"
    export = AuditStore(rag_root / "runtime" / "audit.sqlite3").export_run(result["task_id"])
    serialized = json.dumps(export, ensure_ascii=False)
    assert credential not in serialized and "private-reasoning-sentinel" not in serialized
    rejected = [item for item in export["events"] if item["name"] == "rejected_report"]
    assert "[REDACTED]" in rejected[0]["result"]["candidate_text"]


def test_b_json_parse_feedback_has_no_candidate_echo_and_model_removes_fence(rag_root, monkeypatch):
    _fixture_index_module(monkeypatch)

    class FenceRepairModel(ReactiveContractModel):
        def invoke(self, messages, **kwargs):
            if isinstance(messages[-1], HumanMessage):
                request = json.loads(messages[-1].content)
                if request.get("type") == "report_validation_feedback":
                    self.feedback = request
                    return AIMessage(content=json.dumps(self.report, ensure_ascii=False))
                return AIMessage(content="", tool_calls=[{
                    "name": "list_documents", "args": {}, "id": "catalog-only",
                    "type": "tool_call",
                }])
            self.report = {
                "answerable": False, "facts": [], "calculations": [], "judgments": [],
                "missing_evidence": ["截至日期前没有可用资料，不能查询研发投入。"],
                "missing_evidence_ids": [],
            }
            return AIMessage(content="Here is the candidate-echo-sentinel:\n```json\n"
                             + json.dumps(self.report, ensure_ascii=False) + "\n```")

    model = FenceRepairModel()
    result = run_agent("查询截至日期的资料", ["alpha_2024"], ModelConfig(), root=rag_root,
                       model=model, variant="B", retrieval_options={"available_on": "2024-12-31"})
    assert result["status"] == "completed" and result["model_calls"] == 3
    assert model.feedback["diagnostics"] == {"code": "json_parse_failed_without_echo"}
    serialized = json.dumps(model.feedback, ensure_ascii=False)
    assert "candidate-echo-sentinel" not in serialized
    assert "首字符必须是{" in model.feedback["instruction"]
    assert "末字符必须是}" in model.feedback["instruction"]
    assert "禁止Markdown围栏" in model.feedback["instruction"]


def test_pydantic_report_diagnostic_records_location_type_not_input_values():
    secret_input = "input-value-must-not-echo"
    diagnostics = _report_diagnostics(json.dumps({
        "answerable": "invalid-bool", "facts": [], "calculations": [], "judgments": [],
        "missing_evidence": [], "unexpected_field": secret_input,
    }))
    assert diagnostics["code"] == "schema_validation_failed_without_echo"
    assert all(set(error) == {"loc", "type"} for error in diagnostics["errors"])
    assert secret_input not in json.dumps(diagnostics)
