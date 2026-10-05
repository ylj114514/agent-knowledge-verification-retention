"""RAG control contracts use injected models, never claimed as live results."""

import json
import re
import sys
from pathlib import Path
from types import ModuleType

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from enterprise_agent.agent import run_agent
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
    assert tools.dispatch("list_documents", {})["documents"] == []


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
