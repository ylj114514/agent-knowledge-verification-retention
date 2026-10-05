"""Real corpus/tools/audit/graph integration with an explicitly injected test driver."""

import json

from langchain_core.messages import AIMessage, ToolMessage

from enterprise_agent import PROJECT_ROOT
from enterprise_agent.agent import run_agent
from enterprise_agent.catalog import DataCatalog
from enterprise_agent.config import ModelConfig
from test_agent import call


class ToolReturnDriver:
    """A test-only state driver, not a language model or model-accuracy benchmark."""

    def bind_tools(self, tools, **kwargs):
        assert {tool.name for tool in tools} >= {"list_documents", "read_document_fragment", "calculate"}
        return self

    def invoke(self, messages, **kwargs):
        outputs = [json.loads(message.content) for message in messages if isinstance(message, ToolMessage)]
        if not outputs:
            return call("list_documents", identifier="list")
        if len(outputs) == 1:
            return call("read_document_fragment", {"doc_id": "fixture", "pdf_page": 1}, "read")
        observation = outputs[1]
        if len(outputs) == 2:
            assert "研发投入 120 万元" in observation["raw_text"]
            return call("calculate", {"operation": "percentage", "operands": ["120", "1000"],
                "unit": "万元", "evidence_ids": [observation["evidence_id"]], "decimal_places": 2}, "calc")
        calculated = outputs[2]
        return AIMessage(content=json.dumps({"answerable": True,
            "facts": [{"company": "虚构甲", "report_period": "2024", "metric": "rd_investment",
                "value": "120", "unit": "万元", "evidence_ids": [observation["evidence_id"]],
                "statement": "虚构甲2024研发投入120万元"}],
            "calculations": [{"metric": "rd_intensity", "value": calculated["result"],
                "unit": calculated["unit"], "calculation_id": calculated["calculation_id"],
                "evidence_ids": calculated["evidence_ids"], "statement": "按选定模拟原表计算研发强度"}],
            "judgments": [], "missing_evidence": []}, ensure_ascii=False))


def test_graph_with_real_tools_and_corpus_has_no_label_channel(tmp_path):
    pages = tmp_path / "data/corpus/pages"
    pages.mkdir(parents=True)
    (pages.parent / "catalog.json").write_text(json.dumps([{"doc_id": "fixture",
        "company": "虚构甲", "report_period": "2024", "is_synthetic": True,
        "pages_path": "data/corpus/pages/fixture.json", "page_count": 1}]), encoding="utf-8")
    (pages / "fixture.json").write_text(json.dumps([{"pdf_page": 1,
        "text": "2024年模拟报告\n单位：万元\n研发投入 120 万元\n营业收入 1000 万元",
        "printed_page": None, "parse_status": "synthetic_fixture_checked"}]), encoding="utf-8")
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts/system.txt").write_text((PROJECT_ROOT / "prompts/system.txt").read_text(
        encoding="utf-8"), encoding="utf-8")
    (tmp_path / "data/evaluation").mkdir()
    (tmp_path / "data/evaluation/annotations.jsonl").write_text("NEVER_READ_GOLD", encoding="utf-8")
    result = run_agent("模拟研发强度", ["fixture"], config=ModelConfig(), root=tmp_path,
                       model=ToolReturnDriver())
    assert result["status"] == "completed"
    assert result["mode"] == "contract_test"
    assert result["tool_calls"] == 3
    assert result["report"]["calculations"][0]["value"] == "12"
    assert result["report"]["sources"][0]["doc_id"] == "fixture"
    catalog = DataCatalog(tmp_path)
    assert "NEVER_READ_GOLD" not in json.dumps(catalog.list_documents())
