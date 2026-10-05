"""Evaluator-only labels. No tool or Streamlit task imports this module."""

import argparse
import hashlib
import json
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

from enterprise_agent import PROJECT_ROOT
from enterprise_agent.tools import AMOUNT_UNITS

METRIC_ALIASES = {
    "研发投入": "rd_investment", "研发投入总额": "rd_investment", "研发投入合计": "rd_investment",
    "研发投入金额": "rd_investment", "营业收入": "revenue", "营收": "revenue",
    "研发强度": "rd_intensity", "研发投入占营业收入比例": "rd_intensity",
    "研发投入差额": "rd_difference", "研发投入增长率": "rd_growth_rate",
    "营业收入增长率": "revenue_growth_rate", "研发人员数量": "rd_personnel",
}


def read_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()
            if line.strip()]


def _metric(value):
    return METRIC_ALIASES.get(value, value)


def _numeric_match(expected, actual, tolerance):
    try:
        left, right = Decimal(str(expected["value"])), Decimal(str(actual["value"]))
        if not left.is_finite() or not right.is_finite():
            return False
        left_unit, right_unit = expected["unit"], actual["unit"]
        if left_unit in AMOUNT_UNITS and right_unit in AMOUNT_UNITS:
            left *= AMOUNT_UNITS[left_unit]
            right *= AMOUNT_UNITS[right_unit]
            tolerance *= AMOUNT_UNITS[left_unit]
        elif left_unit != right_unit:
            return False
        return abs(left - right) <= tolerance
    except (KeyError, InvalidOperation, ValueError):
        return False


def _identity_matches(expected, actual, sources):
    if _metric(expected.get("metric")) != _metric(actual.get("metric")):
        return False
    cited = [sources[item] for item in actual.get("evidence_ids", []) if item in sources]
    for key in ("company", "report_period"):
        target = expected.get(key)
        if not target:
            continue
        if actual.get(key):
            if str(actual[key]) != str(target):
                return False
        elif key == "company":
            companies = {source.get("company", source.get("document", {}).get("company"))
                         for source in cited}
            if companies != {target}:
                return False
        elif not any(str(target) == str(source.get("report_period"))
                     or str(target) in source.get("raw_text", source.get("text", ""))
                     for source in cited):
            return False
    return True


def _overlap(expected, actual):
    if expected["doc_id"] != actual.get("doc_id") or expected["pdf_page"] != actual.get("pdf_page"):
        return False
    lo, hi = expected.get("line_start", 1), expected.get("line_end", 10**6)
    return actual.get("line_start", 1) <= lo and actual.get("line_end", 0) >= hi


def score_prediction(annotation, prediction):
    """Automated numeric/provenance checks; interpretation still requires human review."""
    run = prediction.get("run", prediction)
    report = run.get("report") if run.get("status") == "completed" else None
    expected = annotation["standard_answer"]
    sources = {source["evidence_id"]: source for source in (report or {}).get("sources", [])}
    answerability = bool(report) and report.get("answerable") is expected["answerable"]
    tolerance = Decimal(annotation.get("numeric_absolute_tolerance", "0.000001"))
    candidates = (report or {}).get("facts", []) + (report or {}).get("calculations", [])
    used = set()
    matches = []
    for value in expected.get("values", []):
        selected = next((index for index, candidate in enumerate(candidates) if index not in used
                         and _identity_matches(value, candidate, sources)
                         and _numeric_match(value, candidate, tolerance)), None)
        matches.append(selected is not None)
        if selected is not None:
            used.add(selected)
    supporting = annotation.get("supporting_evidence", [])
    evidence_matches = [any(_overlap(item, source) for source in sources.values()) for item in supporting]
    missing_explanation = bool((report or {}).get("missing_evidence"))
    numeric_pass = bool(report) and all(matches) and answerability
    if not expected["answerable"]:
        numeric_pass = numeric_pass and missing_explanation
    evidence_pass = all(evidence_matches) if supporting else True
    return {
        "id": annotation["id"], "is_synthetic": annotation["is_synthetic"],
        "status": run.get("status", "missing_prediction"), "mode": run.get("mode", "unknown"),
        "answerability_match": answerability, "numeric_matches": matches,
        "numeric_pass": numeric_pass, "annotated_evidence_matches": evidence_matches,
        "annotated_evidence_pass": evidence_pass,
        "automated_checks_pass": numeric_pass and evidence_pass,
        "tool_calls": run.get("tool_calls", 0), "model_calls": run.get("model_calls", 0),
        "interpretation_review_required": True,
        "required_explanations": expected.get("required_explanations", []),
        "boundary": "不自动证明完整财务口径、解释判断或每个多余断言正确；需按评测规范复核。",
    }


def summarize(annotations, predictions):
    ids = [item["id"] for item in annotations]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate annotation id")
    mapping = {item["id"]: item for item in predictions}
    if len(mapping) != len(predictions) or set(mapping) - set(ids):
        raise ValueError("Duplicate prediction id or id outside requested split")
    if not mapping:
        return {"evaluation_status": "not_run", "metrics": None,
                "reason": "No predictions. Tool demonstrations are not agent predictions."}
    rows = [score_prediction(item, mapping.get(item["id"], {})) for item in annotations]
    groups = defaultdict(list)
    for row in rows:
        groups["synthetic" if row["is_synthetic"] else "real"].append(row)
    metrics = {}
    for name, items in groups.items():
        metrics[name] = {
            "questions": len(items),
            "prediction_coverage": sum(item["status"] != "missing_prediction" for item in items) / len(items),
            "numeric_pass_rate": sum(item["numeric_pass"] for item in items) / len(items),
            "answerability_match_rate": sum(item["answerability_match"] for item in items) / len(items),
            "annotated_evidence_pass_rate": sum(item["annotated_evidence_pass"] for item in items) / len(items),
            "automated_checks_pass_rate": sum(item["automated_checks_pass"] for item in items) / len(items),
            "total_tool_calls": sum(item["tool_calls"] for item in items),
            "total_model_calls": sum(item["model_calls"] for item in items),
        }
    modes = sorted({row["mode"] for row in rows})
    return {"evaluation_status": "scored", "metrics": metrics, "cases": rows, "modes": modes,
            "claim_boundary": "仅live_agent实际运行可用于模型能力成绩；契约测试与工具演示独立记录。"}


def _fingerprint(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description="评估器专用，评分标签不会交给Agent")
    parser.add_argument("--root", type=Path, default=PROJECT_ROOT)
    parser.add_argument("--split", choices=["train", "dev", "test"], default="test")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--predictions", type=Path)
    action.add_argument("--run-live", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    labels_path = args.root / "data/evaluation/annotations.jsonl"
    annotations = [item for item in read_jsonl(labels_path) if item["split"] == args.split]
    if args.run_live:
        from enterprise_agent.agent import run_agent
        from enterprise_agent.config import load_config, missing_configuration
        config = load_config(root=args.root)
        missing = missing_configuration(config)
        if missing:
            result = {"evaluation_status": "not_run", "metrics": None,
                      "reason": "真实模型未配置，未产生模型预测或准确率", "missing": missing}
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            print("真实Agent未验证；评估状态已保存。")
            return 2
        predictions = []
        # Only public question and selected document IDs cross the model boundary.
        for item in annotations:
            run = run_agent(item["question"], item["doc_ids"], config=config, root=args.root)
            predictions.append({"id": item["id"], "run": run})
        predictions_path = args.output.with_suffix(".predictions.jsonl")
        predictions_path.parent.mkdir(parents=True, exist_ok=True)
        predictions_path.write_text("\n".join(json.dumps(item, ensure_ascii=False) for item in predictions),
                                    encoding="utf-8")
    else:
        predictions = read_jsonl(args.predictions)
    if any(item.get("run", item).get("mode") != "live_agent" for item in predictions):
        raise ValueError("CLI评分仅接受live_agent记录；工具/契约测试不可计作模型成绩")
    result = summarize(annotations, predictions)
    result["split"] = args.split
    result["fingerprints"] = {"annotations_sha256": _fingerprint(labels_path),
                              "corpus_catalog_sha256": _fingerprint(args.root / "data/corpus/catalog.json"),
                              "system_prompt_sha256": _fingerprint(args.root / "prompts/system.txt")}
    result["external_prediction_boundary"] = "外部预测文件的真实性需与SQLite任务记录复核。"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"评估结果：{args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
