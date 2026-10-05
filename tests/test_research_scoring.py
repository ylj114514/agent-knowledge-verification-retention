from enterprise_agent.research_scoring import score_task, summarize_scores


def fixture_record(status="supported"):
    return {"status": "completed", "report": {"records": [{"claim_id": "c1", "status": status,
        "checks": [{"observed_value": "1500", "observed_unit": "万元",
                    "period_binding": {"years": ["2023"]}}],
        "evidence": [{"doc_id": "d1", "source_version": "v1", "pdf_page": 1,
                      "line_start": 4, "line_end": 9}]}]}}


def labels(status="pending"):
    return {"expected_status": "supported", "independent_human_review": {"status": status},
            "expected_dimensions": {"numeric_value": {"expected": "1500", "auto_scoreable": True},
                "unit": {"expected": "万元", "auto_scoreable": True},
                "report_period": {"expected": "2023", "auto_scoreable": True},
                "metric_scope": {"expected": "rd_investment", "auto_scoreable": True},
                "citation_support": {"expected": True, "auto_scoreable": True}},
            "supporting_evidence": [{"doc_id": "d1", "source_version": "v1", "pdf_page": 1,
                                     "line_start": 6, "line_end": 8}]}


def task():
    return {"task_id": "t1", "is_synthetic": False, "claims": [{"claim_id": "c1"}]}


def test_pending_never_counts_as_accepted_pass():
    score = score_task(task(), labels(), fixture_record(), [])
    assert score["preliminary_status"] == "pass"
    assert score["accepted_status"] == "pending"
    summary = summarize_scores([score])["all"]
    assert summary["accepted_status"]["scored_denominator"] == 0
    assert summary["accepted_status"]["accuracy"] is None
    assert summary["dimensions"]["metric_scope"]["pending"] == 1


def test_completed_and_self_explanation_do_not_prove_correctness():
    result = fixture_record("contradicted")
    result["report"]["summary"] = "我确认所有内容正确且成功采用方法。"
    score = score_task(task(), labels("approved"), result, [])
    assert score["run_completed"] and score["accepted_status"] == "fail"
    assert score["knowledge_retrieval"]["returned_count"] == 0


def test_independent_numeric_and_unit_checks():
    label = labels()
    label["expected_dimensions"]["numeric_value"]["expected"] = "15000"
    label["expected_dimensions"]["unit"]["expected"] = "亿元"
    score = score_task(task(), label, fixture_record(), [])
    assert score["dimensions"]["numeric_value"]["outcome"] == "fail"
    assert score["dimensions"]["unit"]["outcome"] == "fail"
    assert score["dimensions"]["report_period"]["outcome"] == "pass"


def test_citation_requires_complete_expected_location_and_version():
    label = labels()
    label["supporting_evidence"][0]["line_end"] = 12
    score = score_task(task(), label, fixture_record(), [])
    assert score["dimensions"]["citation_support"]["outcome"] == "fail"
    label["supporting_evidence"][0]["line_end"] = 8
    label["supporting_evidence"][0]["source_version"] = "future"
    assert score_task(task(), label, fixture_record(), [])["dimensions"]["citation_support"]["outcome"] == "fail"


def test_missing_record_unscored_and_real_simulated_separate():
    first = score_task(task(), labels(), {"status": "model_error"}, [])
    simulated = score_task({**task(), "task_id": "t2", "is_synthetic": True}, labels(), fixture_record(), [])
    summary = summarize_scores([first, simulated])
    assert first["preliminary_status"] == "unscored"
    assert summary["real"]["preliminary_status"]["unscored"] == 1
    assert summary["synthetic"]["preliminary_status"]["pass"] == 1


def test_multiyear_header_without_numeric_column_binding_stays_pending():
    result = fixture_record()
    check = result["report"]["records"][0]["checks"][0]
    check["period_binding"] = {"years": ["2023", "2024"]}
    label = labels()
    label["expected_dimensions"]["report_period"]["expected"] = "2024"
    score = score_task(task(), label, result, [])
    assert score["dimensions"]["report_period"]["outcome"] == "pending"
    assert score["dimensions"]["report_period"]["observed"] == []


def test_numeric_column_binding_requires_value_and_explicit_verification():
    result = fixture_record()
    check = result["report"]["records"][0]["checks"][0]
    check["period_binding"] = {"years": ["2023", "2024"], "column_binding": {
        "report_period": "2024", "verified": True, "value": "1500"}}
    label = labels()
    label["expected_dimensions"]["report_period"]["expected"] = "2024"
    assert score_task(task(), label, result, [])["dimensions"]["report_period"]["outcome"] == "pass"
    check["period_binding"]["column_binding"]["value"] = "9999"
    assert score_task(task(), label, result, [])["dimensions"]["report_period"]["outcome"] == "pending"


def test_no_query_is_distinct_from_a_query_without_matching_knowledge():
    without = score_task(task(), labels(), fixture_record(), [])
    queried = score_task(task(), labels(), fixture_record(), [
        {"name": "search_knowledge", "result": {"ok": True, "results": []}}])
    assert without["knowledge_retrieval"]["outcome"] == "not_queried"
    assert queried["knowledge_retrieval"]["outcome"] == "queried_no_match"
