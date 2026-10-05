import copy

import pytest

from enterprise_agent.report import (
    ReportValidationError,
    render_report_markdown,
    validate_report,
)


def supported_report():
    return {
        "answerable": True,
        "facts": [{
            "company": "虚构甲公司", "report_period": "2024", "metric": "研发投入",
            "value": "5", "unit": "万元", "evidence_ids": ["e1"],
            "statement": "虚构甲公司本期研发投入为五万元。",
        }],
        "calculations": [{
            "metric": "研发强度", "value": "5.00", "unit": "%", "calculation_id": "c1",
            "evidence_ids": ["e1", "e2"], "statement": "以同口径研发投入除以营业收入。",
        }],
        "judgments": ["资料能支持投入规模比较，不能据此推断研发效率。"],
        "missing_evidence": [],
    }


EVIDENCE = {
    "e1": {"doc_id": "mock-a", "company": "虚构甲公司", "report_period": "2024",
           "pdf_page": 2, "printed_page": "1", "text": "研发投入 5万元"},
    "e2": {"doc_id": "mock-a", "company": "虚构甲公司", "report_period": "2024",
           "pdf_page": 2, "printed_page": "1", "text": "营业收入 100万元"},
}
CALCULATIONS = {
    "c1": {"ok": True, "result": "5", "unit": "%", "evidence_ids": ["e1", "e2"]}
}


def test_report_records_only_used_sources_and_actual_calculations():
    result = validate_report(supported_report(), {**EVIDENCE, "unused": {}}, CALCULATIONS)
    assert [item["evidence_id"] for item in result["sources"]] == ["e1", "e2"]
    assert result["calculation_records"] == CALCULATIONS
    markdown = render_report_markdown(result)
    assert "计算结果" in markdown and "PDF 页 2" in markdown


@pytest.mark.parametrize("change,error", [
    (lambda r: r["facts"][0].update(evidence_ids=["not-read"]), "citation_not_read"),
    (lambda r: r["calculations"][0].update(calculation_id="not-run"), "calculation_not_executed"),
    (lambda r: r["calculations"][0].update(value="50"), "calculation_value_or_unit"),
    (lambda r: r["calculations"][0].update(unit="亿元"), "calculation_value_or_unit"),
    (lambda r: r["calculations"][0].update(evidence_ids=["e1"]), "original_evidence"),
    (lambda r: r.update(judgments=["研发强度为5%，无需引用"]), "numeric_judgment"),
    (lambda r: r["facts"][0].update(value="NaN"), "invalid_report_schema"),
    (lambda r: r["facts"][0].update(company="虚构乙公司"), "company_or_period"),
    (lambda r: r["facts"][0].update(report_period="2023"), "company_or_period"),
])
def test_rejects_unseen_sources_fabricated_calculations_and_numeric_judgments(change, error):
    report = copy.deepcopy(supported_report())
    change(report)
    with pytest.raises(ReportValidationError, match=error):
        validate_report(report, EVIDENCE, CALCULATIONS)


def test_evidence_insufficiency_is_valid_without_numeric_claims():
    report = {
        "answerable": False, "facts": [], "calculations": [], "judgments": [],
        "missing_evidence": ["未提供另一家企业同期、同口径的研发投入资料。"],
    }
    assert validate_report(report, {}, {})["answerable"] is False
    report["missing_evidence"] = []
    with pytest.raises(ReportValidationError, match="identify_missing"):
        validate_report(report, {}, {})


def test_empty_success_is_not_a_completed_analysis():
    with pytest.raises(ReportValidationError, match="no_complete_evidence"):
        validate_report({
            "answerable": True, "facts": [], "calculations": [], "judgments": [],
            "missing_evidence": [],
        }, {}, {})


def test_uncited_deterministic_math_is_not_evidence_for_company_facts():
    calculations = {"c1": {**CALCULATIONS["c1"], "evidence_ids": []}}
    with pytest.raises(ReportValidationError, match="original_evidence"):
        validate_report(supported_report(), EVIDENCE, calculations)


def test_explicit_prior_year_column_can_support_a_prior_period_fact():
    report = supported_report()
    report["facts"][0]["report_period"] = "2023"
    evidence = copy.deepcopy(EVIDENCE)
    evidence["e1"]["raw_text"] = "2024年度报告\n单位：万元\n2024年 2023年（调整后）\n研发投入 6 5"
    assert validate_report(report, evidence, CALCULATIONS)["facts"][0]["report_period"] == "2023"


def missing_report():
    return {
        "answerable": False, "facts": [], "calculations": [], "judgments": [],
        "missing_evidence": ["指定页只给营业收入，未提供研发投入，无法计算。"],
    }


def test_refusal_preserves_actual_read_context_without_inventing_facts():
    from enterprise_agent.evaluate import score_prediction

    result = validate_report(missing_report(), {"e1": EVIDENCE["e1"]}, {})
    assert result["facts"] == []
    assert result["missing_evidence_ids"] == ["e1"]
    assert result["sources"][0]["evidence_id"] == "e1"
    assert result["missing_evidence_sources_mode"] == "observed_context"
    source = result["sources"][0]
    source.update(line_start=1, line_end=3)
    gold = {
        "id": "contract-only", "is_synthetic": True,
        "standard_answer": {"answerable": False, "values": []},
        "supporting_evidence": [{"doc_id": "mock-a", "pdf_page": 2,
                                 "line_start": 1, "line_end": 3}],
    }
    scored = score_prediction(gold, {"status": "completed", "mode": "contract_test", "report": result})
    assert scored["numeric_pass"] and scored["annotated_evidence_pass"]


def test_refusal_can_select_missing_context_but_cannot_fabricate_it():
    report = {**missing_report(), "missing_evidence_ids": ["e1"]}
    result = validate_report(report, EVIDENCE, {})
    assert len(result["sources"]) == 1
    assert result["missing_evidence_sources_mode"] == "model_selected"
    report["missing_evidence_ids"] = ["never-read"]
    with pytest.raises(ReportValidationError, match="missing_context_not_read"):
        validate_report(report, EVIDENCE, {})


def test_catalog_only_refusal_does_not_claim_a_page_was_read():
    documents = [{"doc_id": "mock-a", "company": "虚构甲公司", "report_period": "2024"}]
    result = validate_report(missing_report(), {}, {}, selected_documents=documents)
    assert result["sources"] == [] and result["selected_documents"] == documents
    assert "尚未读取可引用页内证据" in render_report_markdown(result)


def test_two_decimal_report_matches_actual_rounded_tool_result():
    from enterprise_agent.tools import deterministic_calculate

    actual = deterministic_calculate("percentage", ["14583311", "372037280"], "千元",
                                     decimal_places=2)
    assert actual["result"] == "3.92"
    assert actual["unrounded_result"] != actual["result"]
    report = supported_report()
    report["calculations"][0]["value"] = "3.92"
    calculated = {"c1": {"ok": True, "evidence_ids": ["e1", "e2"], **actual}}
    result = validate_report(report, EVIDENCE, calculated)
    assert result["calculations"][0]["value"] == "3.92"
    assert result["calculation_records"]["c1"]["unrounded_result"] == actual["unrounded_result"]
