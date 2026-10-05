from enterprise_agent.retrieval_eval import (
    classify_agent_failure, score_ranking, span_coverage, summarize,
)


def test_coverage_requires_correct_document_and_all_original_lines():
    support = {"doc_id": "a", "pdf_page": 2, "line_start": 10, "line_end": 20}
    one = {"doc_id": "a", "pdf_page": 2, "line_start": 12, "line_end": 17}
    assert span_coverage(support, [one]) == {"complete": False, "overlap": True}
    assert span_coverage(support, [{**one, "doc_id": "b"}]) == {"complete": False, "overlap": False}
    pieces = [{**one, "line_start": 1, "line_end": 14}, {**one, "line_start": 15, "line_end": 30}]
    assert span_coverage(support, pieces)["complete"] is True
    pieces[1]["line_start"] = 16
    assert span_coverage(support, pieces)["complete"] is False


def test_recall_denominator_multi_support_and_unanswerable_exclusion():
    support = {"doc_id": "a", "pdf_page": 2, "line_start": 10, "line_end": 20}
    labels = {"answerable": True, "supporting_evidence": [support, {**support, "pdf_page": 3}]}
    result = [{**support, "evidence_id": "actual"}]
    score = score_ranking(labels, result, 3)
    assert score["support_denominator"] == 2
    assert score["recall_complete"] == .5
    assert score["all_evidence_complete"] is False
    unable = score_ranking({**labels, "answerable": False}, result, 3)
    assert unable["support_denominator"] == 0
    assert unable["recall_complete"] is None
    assert unable["returned_count"] == 1


def test_summary_group_macro_does_not_weight_paraphrase_count():
    records = []
    for group, quality in [("duplicated", 1), ("duplicated", 1), ("heldout", 0)]:
        scores = [{"k": k, "support_denominator": 1, "support_complete": quality,
                   "support_overlap": quality, "recall_complete": quality,
                   "all_evidence_complete": bool(quality), "returned_count": 1} for k in (1, 3, 5, 8)]
        records.append({"mode": "bm25", "group_id": group, "scores": scores})
    row = summarize(records)[0]
    assert row["evidence_denominator"] == 3
    assert row["recall_complete_macro"] == 2 / 3
    assert row["recall_complete_group_macro"] == .5


def test_failure_classification_rejects_contract_scores_and_preserves_runtime_failure():
    assert classify_agent_failure({}, {"run": {"mode": "contract_test"}, "events": []})[
        "category"] == "not_live_agent"
    failure = {"run": {"mode": "live_agent", "status": "invalid_report"}, "events": []}
    assert classify_agent_failure({}, failure)["category"] == "runtime_invalid_report"
    support = {"doc_id": "a", "pdf_page": 2, "line_start": 10, "line_end": 20}
    failure["events"] = [{"name": "read_evidence", "result": {"ok": True, **support}}]
    result = classify_agent_failure({"answerable": True, "supporting_evidence": [support]}, failure)
    assert result["category"] == "runtime_invalid_report"
    assert result["read_support_complete"] is True
    assert result["retrieval_support_complete"] is False


def test_failure_classification_distinguishes_retrieval_read_and_numeric_error(monkeypatch):
    monkeypatch.setattr("enterprise_agent.retrieval_eval.score_rag_prediction", lambda a, b: {
        "automated_checks_pass": False, "numeric_pass": False})
    support = {"doc_id": "a", "pdf_page": 2, "line_start": 10, "line_end": 20}
    annotation = {"answerable": True, "supporting_evidence": [support]}
    exported = {"run": {"mode": "live_agent", "status": "completed"}, "events": []}
    assert classify_agent_failure(annotation, exported)["category"] == "retrieval_incomplete_support"
    exported["events"].append({"name": "search_evidence", "result": {"ok": True, "results": [support]}})
    assert classify_agent_failure(annotation, exported)["category"] == "retrieved_but_not_fully_read"
    exported["events"].append({"name": "read_evidence", "result": {"ok": True, **support}})
    assert classify_agent_failure(annotation, exported)["category"] == "read_but_answer_or_calculation_incorrect"
