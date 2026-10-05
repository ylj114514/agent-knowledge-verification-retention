"""QA-v2 evaluator-only correction of calculation-program interface matching.

The frozen QA-v1 scorer and baseline Agent are not changed. Labels are loaded
only here through the parent evaluator's authorization gate, never by Agent/UI.
"""

import hashlib
import json
from datetime import datetime, timezone
from decimal import InvalidOperation
from pathlib import Path

from .quality_evaluation import (
    PUBLIC_SCHEMA, REVIEW_STATUS, _amount, _canonical, _decimal,
    _sqlite_export, aggregate_agent, assert_freeze, audit_splits, historical_inventory,
    load_annotations, publication_filter_checks, retrieval_comparison, score_public_tasks,
)
from .tools import convert_amount, deterministic_calculate

OUTPUT = Path("artifacts/rag_quality/qa-v2")
VERSION = "QA-v2-calculation-interface-correction"
BINDING_FIELDS = ("calculation_id", "operation", "operands", "input_unit", "unit",
                  "from_unit", "to_unit", "result", "decimal_places", "rounding", "evidence_ids")


def _now():
    return datetime.now(timezone.utc).isoformat()


def _hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def _program_record_matches(program, record, final, tolerance):
    """Recompute actual tool output; an unspecified precision is unconstrained."""
    if record.get("operation") != program["operation"]:
        return False
    operands = record.get("operands", [])
    if program["operation"] == "convert_unit":
        if len(operands) != 1:
            return False
        checked_result = convert_amount(operands[0], record["from_unit"], record["to_unit"])
        return (number_equal(operands[0], program["value"])
                and record["from_unit"] == program["from_unit"]
                and record["to_unit"] == program["to_unit"]
                and record["unit"] == program["to_unit"] == final["unit"]
                and number_equal(record["result"], checked_result)
                and number_equal(final["value"], record["result"])
                and abs(_decimal(program["result"]) - _decimal(record["result"])) <= tolerance)
    if len(operands) != len(program["operands"]):
        return False
    input_unit = record.get("input_unit", record.get("unit"))
    input_match = all(_amount(left, input_unit) == _amount(right, program["unit"])
                      for left, right in zip(operands, program["operands"], strict=True))
    checked = deterministic_calculate(record["operation"], operands, input_unit,
                                      record.get("decimal_places"))
    precision_match = ("decimal_places" not in program
                       or record.get("decimal_places") == program["decimal_places"])
    return (input_match and precision_match
            and number_equal(record["result"], checked["result"])
            and number_equal(final["value"], record["result"])
            and final["unit"] == checked["unit"]
            and abs(_decimal(program["result"]) - _decimal(record["result"])) <= tolerance)


def number_equal(left, right):
    return _decimal(left) == _decimal(right)


def review_calculations(annotation, exported):
    programs = annotation.get("calculation_program", [])
    if not programs:
        return {"status": "not_applicable", "reason": "该任务没有标注的计算程序", "program_checks": []}
    run = (exported or {}).get("run", {})
    if run.get("mode") != "live_agent" or run.get("status") != "completed" or not run.get("report"):
        return {"status": "not_run", "reason": "没有合格的真实模型报告；计算正确性未评分", "program_checks": []}
    report, events = run["report"], exported.get("events", [])
    executed, duplicates = {}, set()
    for event in events:
        record = event.get("result") or {}
        if event.get("event_type") != "calculation" or not record.get("calculation_id"):
            continue
        id_ = record["calculation_id"]
        if id_ in executed and _canonical(executed[id_]) != _canonical(record):
            duplicates.add(id_)
        executed[id_] = record
    records = report.get("calculation_records", {})
    tolerance = _decimal(annotation.get("numeric_absolute_tolerance", "0.000001"))
    checks = []
    for program in programs:
        matching_ids = []
        for final in report.get("calculations", []):
            id_ = final.get("calculation_id")
            actual, claimed = executed.get(id_), records.get(id_)
            if (not actual or not claimed or id_ in duplicates or actual.get("ok") is False
                    or _canonical({key: actual.get(key) for key in BINDING_FIELDS}) !=
                    _canonical({key: claimed.get(key) for key in BINDING_FIELDS})):
                continue
            try:
                if _program_record_matches(program, actual, final, tolerance):
                    matching_ids.append(id_)
            except (ValueError, KeyError, InvalidOperation, TypeError):
                continue
        checks.append({"operation": program["operation"], "status": "pass" if matching_ids else "fail",
                       "actual_calculation_ids": matching_ids,
                       "precision_requirement": "specified" if "decimal_places" in program else "unspecified"})
    status = "pass" if all(check["status"] == "pass" for check in checks) else "fail"
    return {"status": status,
            "reason": "以实际运算事件逐字段绑定报告，确定性核验转换和计算；未要求精度时不新增精度要求；来源口径另行复核",
            "program_checks": checks}


def review_fingerprint(root):
    root = Path(root)
    parent = assert_freeze(root)
    names = ["src/enterprise_agent/quality_calculation_review.py", "scripts/review_quality_calculations.py",
             "tests/test_quality_calculation_review.py"]
    return {"experiment_version": VERSION, "parent_qa1_fingerprint": parent["fingerprint"],
            "parent_freeze_sha256": _hash(root / "artifacts/rag_quality/qa-v1/freeze.evaluation-only.json"),
            "review_source_sha256": {name: _hash(root / name) for name in names},
            "prediction_sha256": {split: _hash(root / f"artifacts/rag_quality/qa-v1/live_{split}_predictions.jsonl")
                                  for split in ("dev", "test")},
            "scope": "conversion_program_interface_and_optional_precision_only"}


def freeze_calculation_review(root):
    root = Path(root)
    dev_path = root / OUTPUT / "summary-dev.public.json"
    if not dev_path.exists():
        raise ValueError("Run actual dev review before QA-v2 freeze")
    dev = json.loads(dev_path.read_text(encoding="utf-8"))
    fingerprint = review_fingerprint(root)
    if dev.get("review_fingerprint_sha256") != hashlib.sha256(_canonical(fingerprint).encode()).hexdigest():
        raise ValueError("Dev review does not match final review source")
    path = root / OUTPUT / "freeze.evaluation-only.json"
    if path.exists():
        existing = json.loads(path.read_text(encoding="utf-8"))
        if existing["fingerprint"] != fingerprint:
            raise ValueError("Preserve differing QA-v2 freeze; create a new version")
        return existing
    frozen = {"created_at": _now(), "fingerprint": fingerprint,
              "status": "frozen_after_dev_calculation_review", "test_history": "historical_regrade_not_unseen",
              "baseline_agent_unchanged": True}
    _write(path, frozen)
    return frozen


def assert_review_freeze(root, *, allow_historical_test=False):
    if not allow_historical_test:
        raise ValueError("Explicit historical-test authorization required")
    path = Path(root) / OUTPUT / "freeze.evaluation-only.json"
    if not path.exists():
        raise ValueError("QA-v2 must be frozen before historical-test regrade")
    frozen = json.loads(path.read_text(encoding="utf-8"))
    if frozen["fingerprint"] != review_fingerprint(root):
        raise ValueError("QA-v2 source or parent freeze drifted")
    return frozen


def evaluate_calculation_review(root, index, split, predictions_path, *, allow_historical_test=False):
    root = Path(root)
    if split not in {"dev", "test"}:
        raise ValueError("Only dev and explicitly authorized historical test are supported")
    if split == "test":
        assert_review_freeze(root, allow_historical_test=allow_historical_test)
    else:
        assert_freeze(root, index)
    labels = load_annotations(root, split, index=index, allow_historical_test=allow_historical_test)
    _, cases, private = score_public_tasks(root, index, labels, predictions_path)
    annotations = {row["id"]: row for row in labels}
    changes, review_details = [], []
    for case in cases:
        original = case["capabilities"]["calculation"].copy()
        exported = _sqlite_export(root, case["task_id"]) if case.get("task_id") else None
        review = review_calculations(annotations[case["id"]], exported)
        case["capabilities"]["calculation"] = {key: review[key] for key in ("status", "reason")}
        case["qa1_calculation_status"] = original["status"]
        case["qa2_calculation_status"] = review["status"]
        case["experiment_version"] = VERSION
        if original["status"] != review["status"]:
            changes.append({"id": case["id"], "task_id": case["task_id"],
                            "qa1_status": original["status"], "qa2_status": review["status"]})
            if case["category"] == "calculation_error" and review["status"] == "pass":
                other_fail = any(value["status"] == "fail" for name, value in case["capabilities"].items()
                                 if name != "calculation")
                case["category"] = "read_or_report_error" if other_fail else "automatic_checks_pass_human_pending"
        case["comparison_status"] = "same_actual_attempt_evaluator_correction_not_agent_improvement"
        review_details.append({"id": case["id"], "review": review})
    full_labels = (sum((load_annotations(root, item, index=index, allow_historical_test=True)
                       for item in ("train", "dev", "test")), []) if split == "test" else None)
    fingerprint = review_fingerprint(root)
    summary = {"schema_version": PUBLIC_SCHEMA, "created_at": _now(), "split": split,
               "status": "completed_with_human_pending", "experiment_version": VERSION,
               "parent_version": "QA-v1", "parent_raw_scoring_preserved": True,
               "annotation_review_status": REVIEW_STATUS, "test_history": "historical_regrade_not_unseen",
               "retrieval": retrieval_comparison(index, labels), "agent": aggregate_agent(cases),
               "split_audit": audit_splits(root, labels, full_labels=full_labels),
               "filter_checks": publication_filter_checks(root, index),
               "historical_audit": historical_inventory(root),
               "review_fingerprint_sha256": hashlib.sha256(_canonical(fingerprint).encode()).hexdigest(),
               "calculation_review_changes": changes,
               "error_counts": {category: sum(case["category"] == category for case in cases)
                                for category in sorted({case["category"] for case in cases})},
               "before_after_comparison": {"status": "same_attempt_evaluator_correction_only",
                                           "agent_improvement_measurement": "not_run"},
               "limitations": ["QA-v2仅修复评分器转换接口与未规定精度处理；同批历史任务重评不是Agent提升或新的未见测试成绩。",
                               "运算通过只说明实际工具计算正确；年份列、口径、多列引用和带部分事实的拒答仍待独立人工复核。",
                               "注册改写组隔离；训练和测试比较题复用公开事实，尚未建立完全未见事实/年份划分。",
                               "其他分项逐项复用QA-v1冻版规则；保留QA-v1原始误报和QA-v2修正对照。"]}
    public_cases = {"schema_version": PUBLIC_SCHEMA, "created_at": summary["created_at"], "split": split,
                    "experiment_version": VERSION, "cases": cases}
    output = root / OUTPUT
    _write(output / f"summary-{split}.public.json", summary)
    _write(output / f"cases-{split}.public.json", public_cases)
    _write(output / "summary.public.json", summary)
    _write(output / "cases.public.json", public_cases)
    _write(output / f"details-{split}.evaluation-only.json",
           {"evaluation_only": True, "fingerprint": fingerprint, "parent_scoring": private,
            "calculation_review": review_details})
    return summary
