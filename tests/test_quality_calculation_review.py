"""Fictional arithmetic contracts, never evidence of benchmark performance."""

import copy
import hashlib
import json

import pytest

from enterprise_agent import quality_calculation_review as review


def prediction(record, final=None):
    final = final or {"calculation_id": record["calculation_id"], "metric": "test_metric",
                      "value": record["result"], "unit": record["unit"], "evidence_ids": ["e1"]}
    return {"run": {"mode": "live_agent", "status": "completed", "report": {
        "calculations": [copy.deepcopy(final)],
        "calculation_records": {record["calculation_id"]: copy.deepcopy(record)}}},
        "events": [{"event_type": "calculation", "result": copy.deepcopy(record)}]}


def conversion():
    record = {"ok": True, "calculation_id": "c1", "operation": "convert_unit", "operands": ["0.18"],
              "from_unit": "亿元", "to_unit": "万元", "unit": "万元", "result": "1800",
              "evidence_ids": ["e1"]}
    program = {"operation": "convert_unit", "value": "0.18", "from_unit": "亿元",
               "to_unit": "万元", "result": "1800"}
    return {"calculation_program": [program]}, prediction(record)


def subtraction():
    record = {"ok": True, "calculation_id": "c1", "operation": "subtract", "operands": ["1800", "1500"],
              "input_unit": "万元", "unit": "万元", "result": "300", "decimal_places": 2,
              "rounding": "ROUND_HALF_UP", "evidence_ids": ["e1"]}
    return {"calculation_program": [{"operation": "subtract", "operands": ["1800", "1500"],
                                     "unit": "万元", "result": "300"}]}, prediction(record)


def test_conversion_program_uses_its_declared_interface():
    label, exported = conversion()
    result = review.review_calculations(label, exported)
    assert result["status"] == "pass"
    assert result["program_checks"][0]["actual_calculation_ids"] == ["c1"]


def test_unspecified_precision_does_not_impose_none():
    label, exported = subtraction()
    assert review.review_calculations(label, exported)["status"] == "pass"
    label["calculation_program"][0]["decimal_places"] = 0
    assert review.review_calculations(label, exported)["status"] == "fail"


@pytest.mark.parametrize("field,value", [("from_unit", "万元"), ("to_unit", "元"),
                                          ("result", "18"), ("operands", ["0.19"])])
def test_same_id_cannot_forge_actual_conversion_fields(field, value):
    label, exported = conversion()
    exported["run"]["report"]["calculation_records"]["c1"][field] = value
    assert review.review_calculations(label, exported)["status"] == "fail"


def test_wrong_actual_arithmetic_cannot_pass_matching_report():
    label, exported = subtraction()
    for record in [exported["events"][0]["result"],
                   exported["run"]["report"]["calculation_records"]["c1"]]:
        record["result"] = "301"
    exported["run"]["report"]["calculations"][0]["value"] = "301"
    assert review.review_calculations(label, exported)["status"] == "fail"


def test_missing_actual_event_and_ambiguous_duplicate_are_rejected():
    label, exported = conversion()
    exported["events"] = []
    assert review.review_calculations(label, exported)["status"] == "fail"
    label, exported = conversion()
    duplicate = copy.deepcopy(exported["events"][0])
    duplicate["result"]["operands"] = ["0.19"]
    exported["events"].append(duplicate)
    assert review.review_calculations(label, exported)["status"] == "fail"


@pytest.mark.parametrize("key,value", [("mode", "contract_test"), ("status", "invalid_report")])
def test_simulation_and_invalid_report_are_not_live_calculation_scores(key, value):
    label, exported = conversion()
    exported["run"][key] = value
    assert review.review_calculations(label, exported)["status"] == "not_run"


def test_review_freeze_requires_dev_then_detects_source_drift(tmp_path, monkeypatch):
    fingerprint = {"contract": "v1"}
    monkeypatch.setattr(review, "review_fingerprint", lambda root: copy.deepcopy(fingerprint))
    with pytest.raises(ValueError, match="actual dev"):
        review.freeze_calculation_review(tmp_path)
    path = tmp_path / review.OUTPUT / "summary-dev.public.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"review_fingerprint_sha256": hashlib.sha256(
        review._canonical(fingerprint).encode()).hexdigest()}), encoding="utf-8")
    review.freeze_calculation_review(tmp_path)
    assert review.assert_review_freeze(tmp_path, allow_historical_test=True)["status"].startswith("frozen")
    with pytest.raises(ValueError, match="authorization"):
        review.assert_review_freeze(tmp_path)
    fingerprint["contract"] = "v2"
    with pytest.raises(ValueError, match="drifted"):
        review.assert_review_freeze(tmp_path, allow_historical_test=True)


def test_only_calculation_capability_changes_in_public_projection(tmp_path, monkeypatch):
    label, exported = conversion()
    label.update(id="contract_dev", split="dev", is_synthetic=True)
    capabilities = {name: {"status": "human_pending", "reason": "fixture pending"}
                    for name in ("number", "unit", "value_period", "metric_scope", "citation", "abstention")}
    capabilities["calculation"] = {"status": "fail", "reason": "old interface limitation"}
    case = {"id": label["id"], "task_id": "fixture-task", "capabilities": capabilities,
            "category": "calculation_error", "is_synthetic": True, "status": "scored", "mode": "live_agent"}
    original = copy.deepcopy(case)
    monkeypatch.setattr(review, "assert_freeze", lambda *a, **kw: {})
    def load_labels(root, split, *, index=None, allow_historical_test=False):
        return [label]

    monkeypatch.setattr(review, "load_annotations", load_labels)
    monkeypatch.setattr(review, "score_public_tasks", lambda *a, **kw: ({}, [copy.deepcopy(case)], []))
    monkeypatch.setattr(review, "_sqlite_export", lambda *a, **kw: exported)
    monkeypatch.setattr(review, "review_fingerprint", lambda *a, **kw: {"contract": "v1"})
    for name in ("retrieval_comparison", "audit_splits", "publication_filter_checks", "historical_inventory"):
        monkeypatch.setattr(review, name, lambda *a, **kw: {})
    review.evaluate_calculation_review(tmp_path, object(), "dev", "fixture.jsonl")
    result = json.loads((tmp_path / review.OUTPUT / "cases-dev.public.json").read_text(encoding="utf-8"))["cases"][0]
    assert result["capabilities"]["calculation"]["status"] == "pass"
    for name in capabilities:
        if name != "calculation":
            assert result["capabilities"][name] == original["capabilities"][name]
    assert result["qa1_calculation_status"] == "fail"
    assert result["comparison_status"] == "same_actual_attempt_evaluator_correction_not_agent_improvement"
