"""Regression mutations of actual diagnostics; never count as model attempts."""

import copy
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("quality_probes", ROOT / "scripts/assess_quality_probes.py")
PROBES = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PROBES)


def attempts():
    return json.loads((ROOT / "artifacts/rag_quality/qa-v1/live_probes_runs.json").read_text(encoding="utf-8"))["attempts"]


def test_actual_three_diagnostics_are_separate_from_benchmark():
    result = PROBES.assess(ROOT, attempts())
    assert len(result["cases"]) == 3
    assert all(row["status"] == "pass" for row in result["cases"])
    assert result["benchmark_accuracy"] is None
    assert result["gold_labels_read"] is False


def test_future_body_cannot_pass_time_check():
    mutated = copy.deepcopy(attempts()[0])
    future = next(event for event in attempts()[1]["audit"]["events"]
                  if event["event_type"] == "tool" and event["name"] == "read_evidence"
                  and event["result"].get("doc_id") == "syn_yunfan_2024_correction")
    mutated["audit"]["events"].append(future)
    row = PROBES.assess(ROOT, [mutated])["cases"][0]
    assert row["future_evidence_count"] == 1
    assert row["status"] == "fail"


def test_completed_wrong_amount_is_not_correct():
    mutated = copy.deepcopy(attempts()[0])
    next(fact for fact in mutated["audit"]["run"]["report"]["facts"]
         if fact["metric"] == "rd_investment")["value"] = "999"
    row = PROBES.assess(ROOT, [mutated])["cases"][0]
    assert row["checks"]["task_completed"] is True
    assert row["checks"]["source_bound_amount_and_period"] is False
    assert row["status"] == "fail"


def test_inventing_zero_for_missing_value_is_failure():
    mutated = copy.deepcopy(attempts()[2])
    mutated["audit"]["run"]["report"]["facts"].append({"metric": "rd_investment", "value": "0"})
    assert PROBES.assess(ROOT, [mutated])["cases"][0]["status"] == "fail"


def test_tool_demo_cannot_be_presented_as_live_diagnostic():
    mutated = copy.deepcopy(attempts()[0])
    mutated["audit"]["run"]["mode"] = "tool_demo"
    with pytest.raises(ValueError, match="tool demo"):
        PROBES.assess(ROOT, [mutated])
