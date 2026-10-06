"""Synthetic offline tests, not live-agent or benchmark performance."""
import copy
import hashlib
import json

import pytest

from enterprise_agent.experience_analysis import (
    analyze_records, exact_mcnemar, observed_experience_input, paired_bootstrap,
    structural_tool_errors, wilson_interval,
)


def test_wilson_matches_hand_counts_and_empty_has_no_interval():
    middle = wilson_interval(5, 10)
    assert middle["lower"] == pytest.approx(0.236593090512564, abs=1e-12)
    assert middle["upper"] == pytest.approx(0.763406909487436, abs=1e-12)
    assert wilson_interval(0, 10)["upper"] == pytest.approx(0.2775327998628892)
    assert wilson_interval(10, 10)["lower"] == pytest.approx(0.7224672001371107)
    assert wilson_interval(0, 0) is None


@pytest.mark.parametrize("successes,total", [(True, 1), (2, 1), (-1, 10), (0, -1), (1.0, 2)])
def test_wilson_rejects_invalid_counts(successes, total):
    with pytest.raises(ValueError):
        wilson_interval(successes, total)


def test_exact_mcnemar_small_sample_and_symmetric_directions():
    assert exact_mcnemar(0, 0)["p_value"] == 1
    assert exact_mcnemar(3, 0)["p_value"] == 0.25
    assert exact_mcnemar(5, 1)["p_value"] == pytest.approx(0.21875)
    assert exact_mcnemar(1, 5)["p_value"] == exact_mcnemar(5, 1)["p_value"]
    assert "does not establish equivalence" in exact_mcnemar(1, 1)["interpretation"]
    with pytest.raises(ValueError):
        exact_mcnemar(True, 1)


def test_bootstrap_is_paired_reproducible_and_preserves_known_delta():
    baseline = [False, False, True, True]
    comparison = [True, False, False, True]
    result = paired_bootstrap(baseline, comparison)
    assert result == paired_bootstrap(baseline, comparison)
    assert result["accuracy_difference"] == 0
    assert result["seed"] == 20261006
    assert result["iterations"] == 10000
    assert result["lower"] == -0.75
    assert result["upper"] == 0.75
    # Whole-pair resampling of identical outcomes must never introduce variance.
    equal = paired_bootstrap([True, False], [True, False])
    assert equal["lower"] == equal["upper"] == 0
    assert paired_bootstrap([], []) is None
    with pytest.raises(ValueError):
        paired_bootstrap([True], [False, True])
    with pytest.raises(ValueError):
        paired_bootstrap([1], [True])




def _row(sample, group="G0", correct=True, *, mode="live_agent", status="completed",
         table=None):
    prediction = ("entailed" if correct else "refuted") if status == "completed" else None
    predicted = {"entailed": 1, "refuted": 0}.get(prediction)
    live = mode == "live_agent"
    return {
        "sample_id": sample, "group": group,
        "public_task": {"sample_id": sample, "table_id": table or sample + ".csv",
                        "statement": "Claim for " + sample, "split": "test"},
        "result": {"mode": mode, "status": status, "model_calls": 2 if live else 1,
                   "tool_calls": 3, "report": {"prediction": prediction},
                   "token_usage": {"input_tokens": 120, "output_tokens": 80,
                                   "total_tokens": 200, "reported_calls": 2,
                                   "unreported_calls": 0}, "elapsed_seconds": 2.5},
        "score": {"official_binary_correct": bool(status == "completed" and correct),
                  "official_denominator": 1, "original_label": 1,
                  "predicted_label": predicted, "prediction_coverage": int(predicted is not None),
                  "actual_live_execution": live, "status": status},
        "experience_packet": None, "actual_events": [], "experience_execution": [],
    }


def _packet(text="Count matching rows", identifier="experience-one"):
    return {"schema_version": "experience-packet-v1", "calling_mode": "program_prefetch",
            "review_state": "published", "experiences": [
                {"experience_id": identifier, "knowledge_id": identifier, "version": 1,
                 "representation": "conditional_steps", "text": text,
                 "steps": [{"operation": "count"}], "trigger_types": ["count"],
                 "source_task_id": "formation-origin", "dependencies": []}
            ]}


def _with_input(row, packet):
    row = copy.deepcopy(row)
    row["experience_packet"] = packet
    if packet is None:
        row["actual_events"] = [
            {"event_id": 11, "event_type": "model_input", "result": {"messages": [
                {"role": "human", "content": "Verify the designated original statement."}
            ]}}
        ]
    else:
        sha = hashlib.sha256(json.dumps(packet, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        row["result"]["experience"] = {"provided_to_invocation": True, "provision_event_id": 10,
                                      "packet_sha256": sha}
        row["actual_events"] = [
            {"event_id": 10, "event_type": "experience_provision",
             "result": {"packet": packet, "packet_sha256": sha}},
            {"event_id": 11, "event_type": "model_input", "result": {"messages": [
                {"role": "human", "content": json.dumps(packet, ensure_ascii=False)}
            ]}},
        ]
    return row


def _error(operation="count", code="invalid_tool_input", *, executed=True):
    return {"event_type": "tool", "name": "calculate_table", "arguments": {"operation": operation},
            "result": {"ok": False, "executed": executed, "error": {"code": code}}}


def test_empty_records_and_all_contract_records_never_prefill_live_scores():
    empty = analyze_records([])
    assert empty["status"] == "no_results"
    assert empty["denominator"] == 0 and empty["by_group"] == {}
    assert empty["paired"] == {}
    rows = [_row("s", "G0", mode="contract_test"), _row("s", "G2", mode="contract_test")]
    output = analyze_records(rows)
    assert output["by_group"]["G0"]["accuracy"] is None
    assert output["by_group"]["G0"]["correct"] is None
    assert output["by_group"]["G0"]["wilson_95"] is None
    assert output["by_group"]["G0"]["cost"]["complete_token_total"] is None
    pair = output["paired"]["G0_vs_G2"]
    assert pair["excluded_pairs"]["not_live_pair"] == 1
    assert sum(pair["counts"].values()) == 0
    assert pair["exact_mcnemar"] is None


def test_fixed_denominator_keeps_missing_not_run_failure_and_abstention():
    rows = [_row("one"), _row("two", correct=False, status="model_error"),
            _row("three", mode="not_run", status="not_run"),
            _row("one", "G2"), _row("two", "G2"), _row("four", "G2")]
    output = analyze_records(rows)
    base = output["by_group"]["G0"]
    assert output["denominator"] == base["denominator"] == 4
    assert base["correct"] == 1 and base["accuracy"] == 0.25
    assert base["live_runs"] == 2 and base["missing_records"] == 1
    assert base["not_run"] == 1 and base["not_observed_correct"] == 3
    assert base["official_accuracy_reportable"] is None and base["wilson_95"] is None
    pair = output["paired"]["G0_vs_G2"]
    assert pair["counts"]["both_correct"] == 1
    assert pair["counts"]["wrong_to_correct"] == 1
    assert pair["excluded_pairs"]["missing_pair"] == 2
    assert sum(pair["counts"].values()) + sum(pair["excluded_pairs"].values()) == 4
    assert pair["accuracy_difference"] is None and pair["paired_bootstrap_95"] is None
    abstained = _row("abstain", correct=False)
    abstained["result"]["report"]["prediction"] = "insufficient_evidence"
    abstained["score"].update(predicted_label=None, prediction_coverage=0)
    summary = analyze_records([abstained])["by_group"]["G0"]
    assert summary["accuracy"] == 0 and summary["denominator"] == 1
    assert summary["live_prediction_coverage"] == 0


def test_complete_pairs_match_hand_four_cells_without_mutating_records():
    truth = [(True, True), (False, False), (False, True), (True, False)]
    rows = []
    for i, (a, b) in enumerate(truth):
        rows.extend([_row(str(i), correct=a), _row(str(i), "G2", b)])
    before = copy.deepcopy(rows)
    output = analyze_records(rows)
    assert rows == before
    assert output["by_group"]["G0"]["accuracy"] == 0.5
    assert output["by_group"]["G0"]["official_accuracy_reportable"] == 0.5
    assert output["by_group"]["G0"]["wilson_95"] == wilson_interval(2, 4)
    pair = output["paired"]["G0_vs_G2"]
    assert pair["counts"] == {"both_correct": 1, "both_wrong": 1,
                             "wrong_to_correct": 1, "correct_to_wrong": 1}
    assert pair["accuracy_difference"] == 0
    assert pair["exact_mcnemar"]["p_value"] == 1
    assert pair["paired_bootstrap_95"]["seed"] == 20261006
    assert output == analyze_records(list(reversed(rows)))


def test_all_g0_comparisons_include_failures_and_negative_transfer():
    rows = [_row("one", correct=True), _row("two", correct=False)]
    for group in ("G1", "G2", "A_NOSELECT", "B_NOVAL"):
        rows.extend([_row("one", group, False), _row("two", group, False, status="timeout")])
    output = analyze_records(rows)
    assert set(output["paired"]) == {"G0_vs_G1", "G0_vs_G2", "G0_vs_A_NOSELECT",
                                    "G0_vs_B_NOVAL", "G1_vs_G2", "G2_vs_A_NOSELECT",
                                    "G2_vs_B_NOVAL"}
    for key, pair in output["paired"].items():
        if not key.startswith("G0_vs_"):
            continue
        assert pair["counts"]["correct_to_wrong"] == 1
        assert pair["counts"]["both_wrong"] == 1
        assert pair["accuracy_difference"] == -0.5


def test_duplicates_conflicting_identity_and_mixed_split_are_rejected():
    with pytest.raises(ValueError, match="Duplicate"):
        analyze_records([_row("s"), _row("s")])
    changed = _row("s", "G2", table="other.csv")
    with pytest.raises(ValueError, match="conflicting original"):
        analyze_records([_row("s"), changed])
    changed = _row("other", "G2")
    changed["public_task"]["split"] = "dev"
    with pytest.raises(ValueError, match="one phase"):
        analyze_records([_row("s"), changed])
    with pytest.raises(ValueError, match="iterable"):
        analyze_records({"sample_id": "s"})
    with pytest.raises(ValueError, match="registered"):
        analyze_records([_row("s", "TYPO")])


def test_live_receipt_and_scoring_inconsistency_cannot_be_reported_as_success():
    no_receipt = _row("s")
    no_receipt["score"]["actual_live_execution"] = False
    assert analyze_records([no_receipt])["by_group"]["G0"]["accuracy"] is None
    bad = _row("s", correct=False, status="model_error")
    bad["score"]["official_binary_correct"] = True
    output = analyze_records([bad])
    assert output["by_group"]["G0"]["accuracy"] is None
    assert output["by_group"]["G0"]["score_errors"][0]["reason"] == (
        "correct_without_completed_binary_prediction")
    base, candidate = _row("s"), _row("s", "G2")
    candidate["score"]["prediction_coverage"] = 0
    pair = analyze_records([base, candidate])["paired"]["G0_vs_G2"]
    assert pair["excluded_pairs"]["unscored_pair"] == 1
    assert pair["exact_mcnemar"] is None


def test_shared_or_unknown_original_table_blocks_independence_inference():
    rows = []
    for sample in ("s", "t"):
        rows.extend([_row(sample, table="same-original.csv"),
                     _row(sample, "G2", table="same-original.csv")])
    output = analyze_records(rows)
    assert output["by_group"]["G0"]["accuracy"] == 1
    assert output["by_group"]["G0"]["wilson_95"] is None
    assert output["paired"]["G0_vs_G2"]["exact_mcnemar"] is None
    unknown = _row("s")
    del unknown["public_task"]["table_id"]
    assert not analyze_records([unknown])["by_group"]["G0"]["inference_eligible"]


def test_actual_packet_requires_receipt_hash_and_later_human_model_input():
    row = _with_input(_row("s", "G2"), _packet())
    found = observed_experience_input(row)
    assert found["verified"] is True and found["state"] == "actual_model_input_observed"
    assert found["experience_count"] == 1
    assert observed_experience_input(_row("s", "G2"))["verified"] is False
    mismatch = copy.deepcopy(row)
    mismatch["result"]["experience"]["packet_sha256"] = "not-the-packet-hash"
    assert observed_experience_input(mismatch)["state"] == "provision_hash_mismatch"
    earlier = copy.deepcopy(row)
    earlier["actual_events"][1]["event_id"] = 9
    assert observed_experience_input(earlier)["state"] == "provided_but_input_not_observed"
    wrong_role = copy.deepcopy(row)
    wrong_role["actual_events"][1]["result"]["messages"][0]["role"] = "assistant"
    assert observed_experience_input(wrong_role)["verified"] is False
    selected_only = _row("s", "G2")
    selected_only["selection"] = {"selected": [{"knowledge_id": "anything"}]}
    selected_only["experience_packet"] = _packet()
    assert observed_experience_input(selected_only)["verified"] is False


def test_observed_absence_needs_a_saved_request_and_no_experience_payload():
    absent = _with_input(_row("s", "G2"), None)
    assert observed_experience_input(absent)["state"] == "absence_observed_in_saved_model_input"
    assert observed_experience_input(absent)["verified"] is True
    absent["actual_events"][0]["result"]["messages"][0]["content"] = json.dumps(_packet())
    assert observed_experience_input(absent)["verified"] is False


def test_ablation_compares_actual_method_content_not_card_id_or_selection():
    g2 = _with_input(_row("s", "G2"), _packet(identifier="conditional-id"))
    same_method = _with_input(_row("s", "A_NOSELECT"), _packet(identifier="different-id"))
    output = analyze_records([g2, same_method])["ablations"]["A_NOSELECT"]
    assert output["states"] == {"no_effective_method_input_change": 1}
    assert output["packet_changed_pairs"] == 1 and output["effective_intervention_pairs"] == 0
    changed = _with_input(_row("s", "A_NOSELECT"), _packet(text="Compare a bounded numeric sum"))
    output = analyze_records([g2, changed])["ablations"]["A_NOSELECT"]
    assert output["effective_intervention_pairs"] == 1
    prepared = _row("s", "B_NOVAL")
    prepared["experience_packet"] = _packet(text="Changed but never logged")
    output = analyze_records([g2, prepared])["ablations"]["B_NOVAL"]
    assert output["states"] == {"unverified_actual_input": 1}


def test_a_quantity_failure_and_b_omission_are_distinct_ablation_outcomes():
    g2 = _with_input(_row("s", "G2"), _packet())
    absent_a = _with_input(_row("s", "A_NOSELECT"), None)
    absent_b = _with_input(_row("s", "B_NOVAL"), None)
    output = analyze_records([g2, absent_a, absent_b])
    a, b = output["ablations"]["A_NOSELECT"], output["ablations"]["B_NOVAL"]
    assert a["states"] == {"quantity_control_failed": 1}
    assert a["observed_method_content_changed_pairs"] == 1
    assert a["effective_intervention_pairs"] == 0
    assert b["states"] == {"effective_method_input_change": 1}
    both_empty = analyze_records([_with_input(_row("s", "G2"), None),
                                  _with_input(_row("s", "A_NOSELECT"), None)])
    assert both_empty["ablations"]["A_NOSELECT"]["effective_intervention_pairs"] == 0


def test_structural_errors_collapse_retries_and_shared_table_tasks():
    s, t, u = _row("s", table="one.csv"), _row("t", table="one.csv"), _row("u", table="two.csv")
    s["actual_events"] = [_error(), _error()]
    t["actual_events"] = [_error()]
    one_table = structural_tool_errors([s, t])
    pattern = one_table["details"][0]
    assert pattern["raw_event_count"] == 3 and pattern["distinct_sample_count"] == 2
    assert pattern["distinct_table_count"] == 1
    assert not pattern["repeated_across_independent_tables"]
    u["actual_events"] = [_error(), _error(operation="sum"), _error(code="other_code")]
    result = structural_tool_errors([s, t, u])
    pattern = next(item for item in result["details"]
                   if item["operation"] == "count" and item["error_code"] == "invalid_tool_input")
    assert pattern["raw_event_count"] == 4 and pattern["distinct_table_count"] == 2
    assert result["patterns_repeated_across_independent_tables"] == 1
    assert result["semantic_repeated_errors"] == {"status": "pending_independent_review", "count": None}


def test_uncoded_errors_budget_intercepts_and_contract_errors_are_not_repeated_structure():
    row = _row("s")
    row["actual_events"] = [_error(executed=False),
                            {"event_type": "tool", "name": "calculate_table",
                             "arguments": {"operation": "count"},
                             "result": {"ok": False, "error": "Narrative mentions invalid_tool_input"}}]
    contract = _row("t", mode="contract_test")
    contract["actual_events"] = [_error(), _error()]
    result = structural_tool_errors([row, contract])
    assert result["raw_coded_error_events"] == 0
    assert result["uncoded_error_events_not_classified"] == 1
    assert result["excluded_not_executed_intercepts"] == 1
    assert result["details"] == []


def test_group_cost_preserves_unknown_tokens_time_and_distinguishes_audit_counts():
    good, failure = _with_input(_row("good"), None), _row("failed", correct=False, status="execution_error")
    good["actual_events"].extend([_error(), _error(executed=False),
                                 {"event_type": "model_usage", "result": {"provider_model": "observed-v1"}}])
    failure["result"].update(model_calls=5, tool_calls=0, usage_unknown=True)
    failure["result"]["token_usage"] = {"total_tokens": 30, "reported_calls": 1, "unreported_calls": 0}
    del failure["result"]["elapsed_seconds"]
    contract = _row("fixture", mode="contract_test")
    contract["result"]["token_usage"]["total_tokens"] = 999999
    output = analyze_records([good, failure, contract])["by_group"]["G0"]["cost"]
    assert output["model_calls_counter_sum"] == 7
    assert output["observed_model_input_events"] == 1
    assert output["tool_calls_counter_sum"] == 3
    assert output["observed_tool_attempt_events"] == 2
    assert output["observed_executed_tool_events"] == 1
    assert output["reported_token_subtotals"]["total_tokens"] == 230
    assert output["complete_token_total"] is None and output["token_usage_unknown_runs"] == 1
    assert output["known_elapsed_seconds"] == 2.5 and output["elapsed_unknown_runs"] == 1
    assert output["complete_elapsed_seconds"] is None
    assert output["provider_models_observed"] == {"observed-v1": 1}
    assert output["excluded_non_live_runs"] == 1
    assert output["monetary_cost"] is None and output["monetary_cost_status"] == "unknown"


@pytest.mark.parametrize("field,value", [("total_tokens", True), ("total_tokens", -1),
                                         ("reported_calls", 1), ("unreported_calls", 1)])
def test_incomplete_or_invalid_provider_token_usage_remains_unknown(field, value):
    row = _row("s")
    row["result"]["token_usage"][field] = value
    cost = analyze_records([row])["by_group"]["G0"]["cost"]
    assert cost["token_usage_unknown_runs"] == 1 and cost["complete_token_total"] is None


def test_semantic_step_and_repeated_error_claims_always_remain_pending():
    row = _row("s", "G2")
    row["experience_execution"] = [{"outcome": "complete_observable_steps",
                                   "semantic_use": "model_claims_success"}]
    output = analyze_records([row])
    assert output["by_group"]["G2"]["observable_execution_outcomes"] == {"complete_observable_steps": 1}
    assert output["by_group"]["G2"]["experience_semantic_use"] == "pending_independent_review"
    assert output["semantic_repeated_errors"]["count"] is None


def test_main_and_ablation_paired_comparisons_keep_their_actual_direction():
    rows = []
    for sample in ("s", "t", "u"):
        rows.extend([_row(sample, "G0"), _row(sample, "G1", False),
                     _row(sample, "G2"), _row(sample, "A_NOSELECT", False),
                     _row(sample, "B_NOVAL", False)])
    output = analyze_records(rows)
    primary = output["paired"]["G1_vs_G2"]
    assert primary["baseline"] == "G1" and primary["comparison"] == "G2"
    assert primary["counts"]["wrong_to_correct"] == 3
    assert primary["accuracy_difference"] == 1
    assert primary["exact_mcnemar"]["p_value"] == 0.25
    for key in ("G2_vs_A_NOSELECT", "G2_vs_B_NOVAL"):
        pair = output["paired"][key]
        assert pair["baseline"] == "G2"
        assert pair["counts"]["correct_to_wrong"] == 3
        assert pair["accuracy_difference"] == -1
        assert pair["paired_bootstrap_95"]["lower"] == -1


def test_conflicting_evaluator_labels_cannot_form_paired_outcomes():
    base, candidate = _row("s"), _row("s", "G2")
    candidate["score"]["original_label"] = 0
    with pytest.raises(ValueError, match="evaluator label identity"):
        analyze_records([base, candidate])


def test_structural_error_requires_a_known_operation_and_explicit_code_fallback():
    row = _row("s")
    unknown = _error()
    unknown["arguments"] = {}
    fallback = _error(operation="sum")
    fallback["result"].update(error={"message": "No explicit nested code"}, error_code="bounded_error")
    row["actual_events"] = [unknown, fallback]
    result = structural_tool_errors([row])
    assert result["unknown_operation_error_events_not_classified"] == 1
    assert result["raw_coded_error_events"] == 1
    assert result["details"][0]["operation"] == "sum"
    assert result["details"][0]["error_code"] == "bounded_error"
