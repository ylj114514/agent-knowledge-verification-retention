"""Evidence-chain sidecars do not promote PDF text checks to human approval."""

import json

import pytest

from enterprise_agent import PROJECT_ROOT
from enterprise_agent.research_corpus import build_research_corpus, source_span, write_new_json


@pytest.fixture
def facts():
    file = PROJECT_ROOT / "artifacts/research_next/rn-v1/corpus/facts.public.json"
    return json.loads(file.read_text(encoding="utf-8"))["facts"]


def test_fact_chain_keeps_original_parsed_chunk_and_source_version(facts):
    assert len(facts) == 10
    assert {f["doc_id"] for f in facts} == {
        "midea_2023", "midea_2024", "haier_2023", "haier_2024", "gree_2023", "gree_2024"}
    for fact in facts:
        assert len(fact["source_version"]) == 64
        assert fact["original_text"] and fact["parsed_text"] and fact["chunk_text"]
        assert fact["evidence_ids"] and fact["header_evidence"] and fact["cells"]
        assert fact["program_check"]["source_hash_matches_registration"]


def test_program_text_checks_do_not_certify_visual_cells_or_metric_scope(facts):
    for fact in facts:
        assert fact["program_check"]["column_relation_verified"] is False
        assert fact["program_check"]["metric_scope_semantics_verified"] is False
        assert fact["independent_human_review"]["status"] == "pending"
        assert fact["independent_human_review"]["reviewer"] is None
        assert all(c["verification_status"] == "assistant_observed_independent_human_pending" for c in fact["cells"])


def test_rd_investment_expensed_and_profit_expense_are_not_collapsed(facts):
    by_id = {f["fact_id"]: f for f in facts}
    assert by_id["haier24_expensed"]["metric"] == "rd_expensed_investment"
    assert by_id["haier24_expense"]["metric"] == "rd_expense"
    assert by_id["haier24_expensed"]["value"] != by_id["haier24_expense"]["value"]
    assert by_id["midea24_expense"]["metric"] == "rd_expense"


def test_multiyear_columns_and_wrapped_unit_are_explicit(facts):
    fact = next(f for f in facts if f["fact_id"] == "gree24_capital")
    assert [c["column_period"] for c in fact["cells"]] == ["2024", "2023"]
    assert fact["unit_evidence"]["line_start"] == 25
    assert fact["unit_evidence"]["line_end"] == 26
    assert "（元）" in fact["unit_evidence"]["quote"]


def test_missing_local_table_unit_remains_an_explicit_todo(facts):
    fact = next(f for f in facts if f["fact_id"] == "gree24_expense")
    assert fact["unit_evidence"] is None
    assert "No local unit" in fact["pending_reason"]


def test_support_span_rejects_bounds_beyond_original_page():
    with pytest.raises(ValueError, match="actual source"):
        source_span({"doc_id": "sample", "sha256": "x"}, {"pdf_page": 1}, "one\ntwo", (1, 3))


def test_versioned_sidecars_refuse_overwrite(tmp_path):
    file = tmp_path / "immutable.json"
    write_new_json(file, {"version": 1})
    with pytest.raises(FileExistsError):
        write_new_json(file, {"version": 2})
    assert json.loads(file.read_text(encoding="utf-8"))["version"] == 1


def test_corpus_builder_keeps_old_version():
    with pytest.raises(FileExistsError):
        build_research_corpus(PROJECT_ROOT, PROJECT_ROOT / "artifacts/research_next/rn-v1/corpus")
