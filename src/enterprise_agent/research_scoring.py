"""rn-v1 evaluator-only, conservative preliminary scoring; never imported by tools."""

from decimal import Decimal, InvalidOperation

SCORING_VERSION = "claims-observable-rn-v1"
DIMENSIONS = ("numeric_value", "unit", "report_period", "metric_scope", "citation_support",
              "insufficiency", "calculation")


def _same_number(actual, expected):
    try:
        return Decimal(str(actual).replace(",", "")) == Decimal(str(expected).replace(",", ""))
    except (InvalidOperation, ValueError, TypeError):
        return False


def _supports_location(actual, expected):
    if isinstance(expected, str):
        return actual.get("evidence_id") == expected
    if not isinstance(expected, dict) or actual.get("doc_id") != expected.get("doc_id"):
        return False
    for field in ("source_version", "pdf_page"):
        if expected.get(field) is not None and actual.get(field) != expected[field]:
            return False
    begin = expected.get("line_start", expected.get("start_line"))
    end = expected.get("line_end", expected.get("end_line", begin))
    if begin is not None and end is not None:
        return actual.get("line_start", 10**9) <= begin and actual.get("line_end", -1) >= end
    return bool(expected.get("evidence_id") and actual.get("evidence_id") == expected["evidence_id"])


def score_task(task, label, result, events):
    """A completed run is not correct; pending reviews never become accepted passes."""
    report = result.get("report") or {}
    records = report.get("records", [])
    checks = [check for record in records for check in record.get("checks", [])]
    label_review = (label.get("independent_human_review") or {}).get("status", "pending")
    independent_approved = label_review in {"approved", "completed"}
    expected_status = label.get("expected_status")
    if isinstance(expected_status, dict):
        status_matches = bool(records) and all(expected_status.get(record.get("claim_id")) ==
                                               record.get("status") for record in records)
    else:
        status_matches = bool(records) and all(record.get("status") == expected_status for record in records)
    claim_ids = {item["claim_id"] for item in task.get("claims", [])}
    complete_coverage = {item.get("claim_id") for item in records} == claim_ids and bool(claim_ids)
    status_matches = status_matches and complete_coverage
    automatic = "pass" if status_matches else "fail" if records else "unscored"
    # Status agreement is not an independent financial or semantic validation.
    dimensions = {}
    expected_dimensions = label.get("expected_dimensions") or {}
    for dimension in DIMENSIONS:
        specification = expected_dimensions.get(dimension)
        if specification is None:
            dimensions[dimension] = {"outcome": "unscored", "reason": "No label for this dimension"}
            continue
        if not isinstance(specification, dict):
            specification = {"expected": specification, "auto_scoreable": False}
        expected = specification.get("expected")
        values = []
        if dimension == "numeric_value":
            values = [check["observed_value"] for check in checks if check.get("observed_value") is not None]
            matches = any(_same_number(value, expected) for value in values)
        elif dimension == "unit":
            values = [check["observed_unit"] for check in checks if check.get("observed_unit") is not None]
            matches = expected in values
        elif dimension == "report_period":
            # A year printed somewhere in a multi-year header does not bind a
            # numerical cell to that column. Only unambiguous or explicitly
            # verified numeric-column bindings are eligible for automatic scoring.
            for check in checks:
                binding = check.get("period_binding") or {}
                years = list(dict.fromkeys(str(year) for year in binding.get("years", [])))
                if len(years) == 1:
                    values.extend(years)
                elif len(years) > 1:
                    column = binding.get("column_binding") or {}
                    if (column.get("verified") is True and str(column.get("report_period")) in years
                            and check.get("observed_value") is not None
                            and _same_number(column.get("value"), check["observed_value"])):
                        values.append(str(column["report_period"]))
            matches = str(expected) in values
        elif dimension == "insufficiency":
            values = [record.get("status") == "insufficient_evidence" for record in records]
            matches = expected in values
        elif dimension == "calculation":
            values = [check.get("calculation", {}).get("result") for check in checks
                      if isinstance(check.get("calculation"), dict)]
            matches = any(_same_number(value, expected) for value in values if value is not None)
        elif dimension == "citation_support":
            evidence = [item for record in records for item in record.get("evidence", [])]
            support = label.get("supporting_evidence", [])
            values = [all(any(_supports_location(item, gold) for item in evidence) for gold in support)] if support else []
            matches = bool(values) and values[0] == expected
        else:
            values, matches = [], False  # row-label matching cannot prove financial scope.
        auto = specification.get("auto_scoreable") is True and dimension != "metric_scope"
        outcome = ("pass" if matches else "fail") if auto and values else "pending"
        dimensions[dimension] = {"outcome": outcome, "observed": values,
                                 "reason": "Position/structured-field check only; semantic support needs review"
                                 if dimension == "citation_support" else "Program observation or manual review required",
                                 "independent_review": "approved" if independent_approved else "pending"}
    search_calls = [event for event in events if event.get("name") == "search_knowledge"
                    and (event.get("result") or {}).get("ok") is True]
    returned = [card for event in search_calls for card in event["result"].get("results", [])]
    successful_reads = [event for event in events if event.get("name") in {
        "read_source_page", "read_evidence", "read_evidence_context", "read_document_fragment"}
                        and (event.get("result") or {}).get("ok") is True]
    failure_category = None
    if result.get("status") != "completed":
        failure_category = "execution_or_report_failure"
    elif not status_matches:
        failure_category = "evidence_not_found" if not successful_reads else "evidence_usage_or_label_disagreement"
    return {"task_id": task["task_id"], "is_synthetic": bool(task.get("is_synthetic")),
            "scoring_version": SCORING_VERSION, "run_completed": result.get("status") == "completed",
            "claims_covered": complete_coverage, "expected_status": expected_status,
            "observed_statuses": [item.get("status") for item in records],
            "preliminary_status": automatic,
            "accepted_status": automatic if independent_approved else "pending",
            "independent_human_review": label_review, "dimensions": dimensions,
            "knowledge_retrieval": {"query_count": len(search_calls), "returned_count": len(returned),
                                     "outcome": "found" if returned else
                                     "queried_no_match" if search_calls else "not_queried"},
            "failure_category": failure_category, "causal_effect": "not_established"}


def summarize_scores(rows):
    summaries = {}
    for cohort in ("all", "real", "synthetic"):
        selected = [row for row in rows if cohort == "all" or row["is_synthetic"] == (cohort == "synthetic")]
        summary = {"task_denominator": len(selected)}
        for field in ("preliminary_status", "accepted_status"):
            counts = {key: sum(row[field] == key for row in selected)
                      for key in ("pass", "fail", "pending", "unscored")}
            counts["scored_denominator"] = counts["pass"] + counts["fail"]
            counts["coverage"] = counts["scored_denominator"] / len(selected) if selected else None
            counts["accuracy"] = counts["pass"] / counts["scored_denominator"] if counts["scored_denominator"] else None
            summary[field] = counts
        summary["dimensions"] = {}
        for dimension in DIMENSIONS:
            counts = {key: sum(row["dimensions"][dimension]["outcome"] == key for row in selected)
                      for key in ("pass", "fail", "pending", "unscored")}
            counts["scored_denominator"] = counts["pass"] + counts["fail"]
            counts["coverage"] = counts["scored_denominator"] / len(selected) if selected else None
            summary["dimensions"][dimension] = counts
        summaries[cohort] = summary
    return summaries
