"""Evaluate already saved demo records; the Agent never imports this module."""

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    labels = json.loads((ROOT / "data/verification_evaluation/acceptance_labels.json").read_text(encoding="utf-8"))
    attempts = json.loads((ROOT / "artifacts/verification_demo_runs.json").read_text(encoding="utf-8"))["attempts"]
    expected = {row["example_id"]: row for row in labels["labels"]}
    details = []
    counters = {}
    for attempt in attempts:
        run = attempt["result"]
        label = expected.get(attempt["example_id"])
        if not label:
            continue
        records = (run.get("report") or {}).get("records", [])
        observed = records[0]["status"] if len(records) == 1 else None
        issues = records[0].get("issue_types", []) if len(records) == 1 else []
        passed = (run["status"] == "completed" and observed in label["allowed_statuses"]
                  and set(label.get("required_issue_types", [])) <= set(issues))
        details.append({"example_id": attempt["example_id"], "task_id": run["task_id"],
                        "mode": run["mode"], "task_status": run["status"], "observed_status": observed,
                        "observed_issue_types": issues, "passed_acceptance": passed,
                        "source_of_expected_status": label["basis"]})
        group = counters.setdefault(run["mode"], Counter())
        group["attempts"] += 1
        group["completed"] += run["status"] == "completed"
        group["passed_acceptance"] += passed
    required = {"tool_demo": set(expected),
                "live_agent": {"correct_content", "wrong_unit", "insufficient_evidence"}}
    coverage = {mode: {"required_examples": sorted(ids),
                       "missing_completed_examples": sorted(ids - {
                           row["example_id"] for row in details
                           if row["mode"] == mode and row["task_status"] == "completed"
                       })} for mode, ids in required.items()}
    report = {"generated_at": datetime.now(timezone.utc).isoformat(),
              "denominator": "Each recorded attempt is counted, including failures and retries. Modes are separate; repeated examples are not independent test facts.",
              "boundary": "Small source-derived acceptance cases, not a held-out accuracy experiment or evidence that long-term memory works. No model generated the scoring labels.",
              "by_mode": {name: dict(count) for name, count in counters.items()},
              "coverage": coverage, "details": details}
    (ROOT / "artifacts/verification_demo_assessment.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report["by_mode"], ensure_ascii=False))
    return 0 if (details and all(detail["passed_acceptance"] for detail in details)
                 and all(not group["missing_completed_examples"] for group in coverage.values())) else 1


if __name__ == "__main__":
    raise SystemExit(main())
