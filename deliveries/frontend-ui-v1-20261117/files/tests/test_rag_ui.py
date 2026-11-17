"""UI contracts use an explicit temporary fake index, never live-agent results."""

import copy
import json
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from ui_navigation import navigate_to

APP = Path(__file__).resolve().parents[1] / "app.py"


@pytest.fixture
def rag_page(monkeypatch, tmp_path):
    import enterprise_agent
    import enterprise_agent.catalog as catalog_module
    import enterprise_agent.config as config_module
    import enterprise_agent.retrieval as retrieval_module

    source_catalog = catalog_module.DataCatalog(enterprise_agent.PROJECT_ROOT)
    configuration = retrieval_module.load_retrieval_config(enterprise_agent.PROJECT_ROOT)
    configuration["retrieval"].update({
        "default_mode": "bm25", "top_k": 3, "candidate_k": 10,
        "parameter_status": "dev_frozen_ui_contract",
    })
    (tmp_path / "config").mkdir()
    (tmp_path / "config/retrieval.json").write_text(json.dumps(configuration), encoding="utf-8")
    manifest = tmp_path / configuration["index_dir"] / "manifest.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text("{}", encoding="utf-8")
    match = source_catalog.find_pages("midea_2023", "研发投入金额", 1)["matches"][0]
    source = source_catalog.read_fragment("midea_2023", match["pdf_page"], 1, 40)
    source.update({"evidence_id": "ui-contract-fixture", "source_version": "ui-contract-version",
                   "index_version": "ui-contract-index", "publication_date": "2024-03-28"})

    class ContractIndex:
        index_version = "ui-contract-index"
        config = configuration

        def __init__(self, root):
            self.calls = []

        def search(self, query, **kwargs):
            self.calls.append(("search", {"query": query, **kwargs}))
            if kwargs["mode"] == "bge":
                raise RuntimeError("BGE model is unavailable for this contract")
            return {"ok": True, "query": query, "mode": kwargs["mode"],
                    "filters": kwargs, "index_version": self.index_version,
                    "config": configuration,
                    "results": [{**source, "snippet": "研发投入表格原文预览", "score": 1.0}]}

        def read(self, evidence_id, **kwargs):
            self.calls.append(("read", {"evidence_id": evidence_id, **kwargs}))
            return dict(source)

    monkeypatch.setattr(enterprise_agent, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(catalog_module, "DataCatalog", lambda root: source_catalog)
    monkeypatch.setattr(config_module, "load_config", lambda **kwargs: config_module.ModelConfig())
    monkeypatch.setattr(retrieval_module, "load_retrieval_config", lambda root: copy.deepcopy(configuration))
    monkeypatch.setattr(retrieval_module, "EvidenceIndex", ContractIndex)
    st.cache_resource.clear()
    at = AppTest.from_file(str(APP), default_timeout=20).run()
    assert not at.exception
    yield at, tmp_path, source
    st.cache_resource.clear()


def test_b_uses_frozen_defaults_and_keeps_a(rag_page):
    at, _, _ = rag_page
    navigate_to(at, "企业分析测试场景")
    assert at.selectbox(key="agent_variant").value == "B"
    assert at.selectbox(key="agent_rag_mode").value == "bm25"
    assert at.number_input(key="agent_rag_top_k").value == 3
    assert at.button(key="run_live_agent").disabled
    at.selectbox(key="agent_variant").set_value("A").run()
    assert not at.exception
    assert at.selectbox(key="agent_variant").value == "A"
    assert any("无长期记忆" in option for option in at.selectbox(key="agent_variant").options)
    navigate_to(at, "资料与工具演示")
    assert any(button.label == "读取片段" for button in at.button)


def test_search_and_read_show_original_layout_and_audit(rag_page):
    from enterprise_agent.audit import AuditStore

    at, root, source = rag_page
    navigate_to(at, "资料与工具演示")
    at.multiselect(key="manual_rag_companies").set_value(["美的集团"])
    at.multiselect(key="manual_rag_periods").set_value(["2023"])
    at.text_input(key="manual_rag_available_on").set_value("2024-12-31")
    at.button(key="search_evidence_demo").click().run()
    assert not at.exception
    result = at.session_state["last_rag_search"]
    assert result["result"]["mode"] == "bm25"
    assert result["result"]["filters"]["companies"] == ["美的集团"]
    assert result["result"]["filters"]["report_periods"] == ["2023"]
    assert result["available_on"] == "2024-12-31"
    at.button(key="read_evidence_demo").click().run()
    assert not at.exception
    assert at.session_state["last_rag_read"]["result"].get("ok")
    assert any(code.value.rstrip() == source["raw_text"].rstrip() for code in at.code)
    assert any("公告日：2024-03-28" in caption.value for caption in at.caption)
    store = AuditStore(root / "runtime/audit.sqlite3")
    records = store.list_runs()
    assert all(record["mode"] == "tool_demo" and record["model_calls"] == 0 for record in records)
    assert {store.events(record["task_id"])[0]["name"] for record in records} == {
        "search_evidence", "read_evidence",
    }


def test_bge_error_never_becomes_bm25_result(rag_page):
    at, _, _ = rag_page
    navigate_to(at, "资料与工具演示")
    at.selectbox(key="manual_rag_mode").set_value("bge")
    at.button(key="search_evidence_demo").click().run()
    assert not at.exception
    result = at.session_state["last_rag_search"]["result"]
    assert result["ok"] is False
    assert "results" not in result
    assert any("没有改用其他检索模式" in message.value for message in at.error)


def test_invalid_available_date_disables_search(rag_page):
    at, _, _ = rag_page
    navigate_to(at, "资料与工具演示")
    at.text_input(key="manual_rag_available_on").set_value("2024-99-99").run()
    assert at.button(key="search_evidence_demo").disabled
    assert any("YYYY-MM-DD" in message.value for message in at.error)


def test_only_aggregate_metrics_are_displayed(rag_page, monkeypatch):
    at, root, _ = rag_page
    artifacts = root / "artifacts"
    artifacts.mkdir()
    (artifacts / "retrieval_test_summary.json").write_text(json.dumps({
        "status": "completed", "index_version": "ui-contract-index",
        "metrics": [{"mode": "bm25", "k": 3, "answerable_queries": 2,
                     "evidence_denominator": 3, "recall_complete": 2 / 3}],
        "question": "DO_NOT_DISPLAY_GOLD_SENTINEL", "gold_answer": "DO_NOT_DISPLAY_GOLD_SENTINEL",
        "denominator_explanation": "分母是可回答题的人工支持证据数。",
    }), encoding="utf-8")
    original_open = Path.open

    def deny_labels(path, *args, **kwargs):
        if "evaluation" in path.parts:
            raise PermissionError("UI may not access evaluation labels")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", deny_labels)
    navigate_to(at, "数据评测规范")
    assert not at.exception
    assert any("分母是" in element.value for element in at.markdown)
    displayed = [element.value for collection in (at.markdown, at.caption, at.info) for element in collection]
    assert all("DO_NOT_DISPLAY_GOLD_SENTINEL" not in value for value in displayed)
    assert all("DO_NOT_DISPLAY_GOLD_SENTINEL" not in str(table.value) for table in at.dataframe)
