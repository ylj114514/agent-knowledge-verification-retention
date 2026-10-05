from enterprise_agent.evaluate import score_prediction, summarize


def example():
    annotation = {"id": "one", "is_synthetic": True, "standard_answer": {
        "answerable": True, "values": [{"metric": "rd_investment", "company": "甲",
                                         "report_period": "2024", "value": "120", "unit": "万元"}]},
        "supporting_evidence": [{"doc_id": "a", "pdf_page": 1, "line_start": 1, "line_end": 3}]}
    source = {"evidence_id": "a:p1:L1-3", "doc_id": "a", "pdf_page": 1,
              "company": "甲", "report_period": "2024", "line_start": 1, "line_end": 3}
    prediction = {"id": "one", "run": {"status": "completed", "mode": "contract_test", "report": {
        "answerable": True, "facts": [{"metric": "rd_investment", "company": "甲",
            "report_period": "2024", "value": "1200000", "unit": "元", "evidence_ids": [source["evidence_id"]]}],
        "calculations": [], "sources": [source], "missing_evidence": []}}}
    return annotation, prediction


def test_numeric_unit_company_and_full_context_checks():
    gold, prediction = example()
    assert score_prediction(gold, prediction)["automated_checks_pass"]
    prediction["run"]["report"]["facts"][0]["company"] = "乙"
    assert not score_prediction(gold, prediction)["numeric_pass"]
    prediction["run"]["report"]["facts"][0]["company"] = "甲"
    prediction["run"]["report"]["sources"][0]["line_start"] = 2
    assert not score_prediction(gold, prediction)["annotated_evidence_pass"]


def test_no_predictions_never_claims_zero_accuracy():
    gold, _ = example()
    assert summarize([gold], [])["metrics"] is None


def test_missing_case_stays_in_denominator_and_real_synthetic_are_separate():
    gold, prediction = example()
    second = {**gold, "id": "two", "is_synthetic": False}
    result = summarize([gold, second], [prediction])
    assert result["metrics"]["synthetic"]["numeric_pass_rate"] == 1
    assert result["metrics"]["real"]["prediction_coverage"] == 0
