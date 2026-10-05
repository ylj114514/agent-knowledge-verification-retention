"""Public-only quality page contracts use explicitly synthetic temporary fixtures."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest


@pytest.fixture
def quality_page(monkeypatch, tmp_path):
    import enterprise_agent.quality_ui as page

    source = {"evidence_id": "quality-ui-contract", "doc_id": "syn_contract", "company": "虚构契约企业",
              "report_period": "2024", "publication_date": "2025-03-01", "source_version": "contract-version",
              "pdf_page": 1, "line_start": 7, "line_end": 9, "is_synthetic": True,
              "raw_text": "【页面契约测试：不代表真实披露】\n单位：万元\n研发投入 | 100"}

    class ContractIndex:
        index_version = "quality-contract-index"

        def search(self, query, **arguments):
            if arguments["mode"] == "bge":
                raise RuntimeError("Explicit BGE contract failure")
            return {"ok": True, "query": query, "results": [{**source, "rank": 1, "score": 1.0}]}

    class ContractAuditor:
        def __init__(self, root, index):
            pass

        def compare_evidence(self, evidence_id, context_lines, reextract):
            assert evidence_id == source["evidence_id"]
            return {"fragment": dict(source), "original_source_excerpt": {**source,
                    "extraction_method": "synthetic_contract_only", "source_file_hash_verified": True},
                    "binding": {"metadata_equal": True, "text_equal": True, "normalized_text_equal": True,
                                "layout_equal": True, "layout_not_verified": True},
                    "unit_headers": [{**source, "within_fragment": True}], "context_refs": [],
                    "risks": [], "content_review_status": "pending"}

    monkeypatch.setattr(page, "_index_for_page", lambda *args: ContractIndex())
    monkeypatch.setitem(sys.modules, "enterprise_agent.quality_corpus", SimpleNamespace(CorpusQualityAuditor=ContractAuditor))
    configuration = {"retrieval": {"default_mode": "bm25", "top_k": 3, "candidate_k": 20, "rrf_k": 60}}
    documents = [{key: source[key] for key in ("doc_id", "company", "report_period", "is_synthetic")}]
    script = (
        "import streamlit as st\nfrom pathlib import Path\n"
        "from enterprise_agent.audit import AuditStore\n"
        "from enterprise_agent.quality_ui import display_quality_workspace\n"
        "st.session_state.setdefault('ui_session_id', 'quality-ui-contract-session')\n"
        f"root=Path({str(tmp_path)!r})\n"
        f"display_quality_workspace(root,None,AuditStore(root/'runtime/audit.sqlite3'),{documents!r},{configuration!r},None)\n"
    )
    return AppTest.from_string(script, default_timeout=20).run(), tmp_path, source


def test_absent_reports_are_not_run(quality_page):
    at, _, _ = quality_page
    assert not at.exception
    assert any("not_run" in message.value and "公开报告" in message.value for message in at.info)
    assert not any(button.label in {"发布长期记忆", "审核发布", "覆盖索引"} for button in at.button)


def test_filtered_search_and_original_comparison_are_observable(quality_page):
    from enterprise_agent.audit import AuditStore

    at, root, source = quality_page
    at.multiselect(key="quality_documents").set_value(["syn_contract"])
    at.multiselect(key="quality_companies").set_value(["虚构契约企业"])
    at.multiselect(key="quality_periods").set_value(["2024"])
    at.text_input(key="quality_available_on").set_value("2025-03-15").run()
    at.button(key="quality_search").click().run()
    assert not at.exception
    previous = at.session_state["quality_last_search"]
    assert previous["arguments"]["companies"] == ["虚构契约企业"]
    assert previous["arguments"]["report_periods"] == ["2024"]
    assert previous["arguments"]["available_on"] == "2025-03-15"
    at.button(key="quality_compare").click().run()
    assert not at.exception
    assert sum(code.value == source["raw_text"] for code in at.code) >= 2
    assert any("不证明" in caption.value for caption in at.caption)
    assert all(record["mode"] == "tool_demo" and record["model_calls"] == 0
               for record in AuditStore(root / "runtime/audit.sqlite3").list_runs())
    at.text_input(key="quality_available_on").set_value("2025-04-01").run()
    assert at.button(key="quality_compare").disabled
    assert any("上一次条件的结果" in warning.value for warning in at.warning)


def test_bge_failure_is_not_replaced_by_bm25(quality_page):
    at, _, _ = quality_page
    at.multiselect(key="quality_documents").set_value(["syn_contract"])
    at.selectbox(key="quality_mode").set_value("bge").run()
    at.button(key="quality_search").click().run()
    assert not at.exception
    result = at.session_state["quality_last_search"]["result"]
    assert result["ok"] is False
    assert "results" not in result
    assert any("没有" in error.value and "改用其他检索模式" in error.value for error in at.error)


def test_only_public_reports_are_read_and_extra_gold_fields_hidden(quality_page, monkeypatch):
    from enterprise_agent.quality_ui import read_public_report

    at, root, _ = quality_page
    folder = root / "artifacts/rag_quality/qa-v1"
    folder.mkdir(parents=True)
    summary = {"schema_version": "rag-quality-public-v1", "status": "completed", "split": "test",
               "annotation_review_status": "pending", "gold_answer": "PRIVATE_SENTINEL",
               "retrieval": {"status": "completed", "metrics": [{"subset": "real", "mode": "bm25", "k": 3,
                              "answerable_queries": 2, "evidence_denominator": 3, "recall_complete": 2 / 3,
                              "gold_spans": "PRIVATE_SENTINEL"}]},
               "agent": {"status": "not_run", "metrics": []}, "limitations": ["标注尚待人工核对。"]}
    (folder / "summary.public.json").write_text(json.dumps(summary), encoding="utf-8")
    cases = {"schema_version": "rag-quality-public-v1", "gold_answer": "PRIVATE_SENTINEL", "cases": [
        {"id": "public_case", "question": "公开的测试问题", "mode": "not_run", "status": "not_run",
         "category": "insufficient_evidence", "is_synthetic": True, "capabilities": {},
         "expected_answer": "PRIVATE_SENTINEL"}]}
    (folder / "cases.public.json").write_text(json.dumps(cases), encoding="utf-8")
    original_open = Path.open

    def deny_private(path, *args, **kwargs):
        if "evaluation" in path.parts or "verification_evaluation" in path.parts or "evaluation-only" in path.name:
            raise PermissionError("Private evaluator data may not enter the page")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", deny_private)
    at.run()
    assert not at.exception
    assert any("分母" in caption.value for caption in at.caption)
    rendered = [item.value for group in (at.markdown, at.caption, at.warning, at.info, at.json) for item in group]
    assert all("PRIVATE_SENTINEL" not in str(value) for value in rendered)
    assert all("PRIVATE_SENTINEL" not in str(table.value) for table in at.dataframe)
    with pytest.raises(ValueError):
        read_public_report(root, "details.evaluation-only.json")


def test_invalid_date_disables_query(quality_page):
    at, _, _ = quality_page
    at.multiselect(key="quality_documents").set_value(["syn_contract"])
    at.text_input(key="quality_available_on").set_value("2025-02-31").run()
    assert not at.exception
    assert at.button(key="quality_search").disabled


def test_revision_schema_shows_actual_checks_and_unpublished_method(quality_page):
    at, root, _ = quality_page
    folder = root / "artifacts/rag_quality/qa-v1"
    folder.mkdir(parents=True)
    revision = {"mode": "tool_demo", "model_calls": 0, "revisions": [{
        "revision_id": "revision_contract", "content_id": "simulated_candidate:unit_error",
        "scenario_kind": "simulated_error", "review_status": "pending", "reason": "页面契约：模拟改错单位。",
        "before": {"text": "虚构候选单位：亿元", "sha256": "contract-before"},
        "after": {"text": "虚构候选单位：万元", "sha256": "contract-after"},
        "actual_validations": [
            {"executed": True, "exact_reference_match": False, "unit_match": False,
             "context_complete": True, "passed": False, "method": "contract-check"},
            {"executed": True, "exact_reference_match": True, "unit_match": True,
             "context_complete": True, "passed": True, "method": "contract-check"}],
        "candidate_feedback": {"candidate_id": "feedback_contract", "method": "先核原文单位再修订候选。",
                               "conditions": ["明确单值和明确单位"], "basis": [{"doc_id": "syn_contract", "source_version": "contract"}],
                               "limitations": ["表格列对应关系须人工确认。"], "review_status": "pending",
                               "publication_status": "candidate_only", "indexed": False,
                               "eligible_for_agent_memory": False}}]}
    (folder / "revision_demo.json").write_text(json.dumps(revision), encoding="utf-8")
    at.run()
    assert not at.exception
    assert any(code.value == "虚构候选单位：亿元" for code in at.code)
    assert any(code.value == "虚构候选单位：万元" for code in at.code)
    table = next(item.value for item in at.dataframe if "版本检查" in item.value.columns)
    assert list(table["检查通过"]) == [False, True]
    assert any("人为模拟" in warning.value for warning in at.warning)
    assert any("是否入索引：False" in caption.value for caption in at.caption)
    assert any("尚未发布" in caption.value for caption in at.caption)


def test_live_synthetic_diagnostics_do_not_become_benchmark_accuracy(quality_page):
    at, root, _ = quality_page
    folder = root / "artifacts/rag_quality/qa-v1"
    folder.mkdir(parents=True)
    report = {"schema_version": "rag-quality-diagnostics-public-v1", "status": "completed",
              "is_synthetic": True, "benchmark_accuracy": None, "gold_answer": "PRIVATE_SENTINEL",
              "cases": [{"id": "diagnostic_contract", "task_id": "contract_task", "mode": "live_agent",
                         "run_status": "completed", "available_on": "2025-03-15", "is_synthetic": True,
                         "checks": {"actual_model_record": True, "future_evidence_leakage_absent": True,
                                    "gold_rule": "PRIVATE_SENTINEL"}, "status": "pass",
                         "future_evidence_count": 0, "read_doc_ids": ["syn_contract"],
                         "model_calls": 2, "tool_calls": 3, "human_review_status": "pending"}]}
    (folder / "probes.public.json").write_text(json.dumps(report), encoding="utf-8")
    at.run()
    assert not at.exception
    assert any("不计为留出测试集正确率" in warning.value for warning in at.warning)
    table = next(item.value for item in at.dataframe if "诊断案例" in item.value.columns)
    assert table.iloc[0]["任务 ID"] == "contract_task"
    assert table.iloc[0]["模式"] == "live_agent"
    assert table.iloc[0]["人工解释复核"] == "待人工复核"
    assert all("PRIVATE_SENTINEL" not in str(item.value) for item in at.table)
