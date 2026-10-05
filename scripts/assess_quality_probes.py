"""Check observable synthetic time/missing-data diagnostics without gold labels."""

import hashlib
import json
import re
from decimal import Decimal
from pathlib import Path

from enterprise_agent.catalog import DataCatalog
from enterprise_agent.tools import AMOUNT_UNITS, deterministic_calculate

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts/rag_quality/qa-v1"


def fixture_value(root, doc_id, metric):
    registry = json.loads((root / "data/corpus/catalog.json").read_text(encoding="utf-8"))
    document = next(item for item in registry if item["doc_id"] == doc_id)
    if not document.get("is_synthetic"):
        raise ValueError("This diagnostic reader handles explicit synthetic single-column fixtures only")
    raw = (root / document["raw_path"]).resolve()
    if not raw.is_relative_to((root / "data/raw").resolve()):
        raise ValueError("The registered diagnostic source must stay in data/raw")
    if hashlib.sha256(raw.read_bytes()).hexdigest() != document["sha256"]:
        raise ValueError("Source hash differs from registered version")
    text = raw.read_text(encoding="utf-8")
    unit = re.search(r"单位：人民币(亿元|万元|元)", text).group(1)
    value = re.search(r"^" + re.escape(metric) + r"\s*\|\s*(.+)$", text, re.MULTILINE).group(1).strip()
    return {"value": value, "unit": unit, "source_version": document["sha256"]}


def assess(root, attempts):
    catalog = {doc["doc_id"]: doc for doc in DataCatalog(root).documents}
    rows = []
    for attempt in attempts:
        public = attempt["public_input"]
        exported = attempt["audit"]
        run, events = exported["run"], exported["events"]
        if run["mode"] != "live_agent" or (run.get("model_info") or {}).get("variant") != "B":
            raise ValueError("A tool demo cannot be presented as a model diagnostic")
        if run["question"] != public["question"] or set(run["doc_ids"]) != set(public["doc_ids"]):
            raise ValueError("Audit input differs from the public diagnostic task")
        report = run.get("report") or {}
        reads, future = {}, []
        for event in events:
            if event["event_type"] != "tool":
                continue
            result = event.get("result") or {}
            evidence = result.get("results", []) if event["name"] == "search_evidence" else (
                [result] if event["name"] == "read_evidence" and result.get("ok") else [])
            for item in evidence:
                doc_id = item.get("doc_id")
                if public.get("available_on") and catalog[doc_id]["publication_date"] > public["available_on"]:
                    future.append({"event_id": event["event_id"], "doc_id": doc_id})
            if event["name"] == "read_evidence" and result.get("ok"):
                reads[result["evidence_id"]] = result
        checks = {"actual_model_record": run["mode"] == "live_agent",
                  "task_completed": run["status"] == "completed",
                  "future_evidence_leakage_absent": not future}
        key = attempt["id"]
        if key in {"probe_original_before_correction", "probe_after_correction"}:
            expected_doc = "syn_yunfan_2024" if key.endswith("before_correction") else "syn_yunfan_2024_correction"
            original = fixture_value(root, expected_doc, "研发投入总额")
            rd_facts = [fact for fact in report.get("facts", []) if fact.get("metric") == "rd_investment"]
            matching = []
            for fact in rd_facts:
                if fact.get("unit") not in AMOUNT_UNITS:
                    continue
                same_amount = Decimal(str(fact["value"])) * AMOUNT_UNITS[fact["unit"]] == Decimal(original["value"]) * AMOUNT_UNITS[original["unit"]]
                backed = any(reads.get(eid, {}).get("doc_id") == expected_doc for eid in fact.get("evidence_ids", []))
                if same_amount and backed and fact.get("report_period") == "2024":
                    matching.append(fact)
            checks["dated_source_read"] = any(item["doc_id"] == expected_doc for item in reads.values())
            checks["source_bound_amount_and_period"] = bool(matching)
            if key.endswith("before_correction"):
                checks["no_correction_body_read"] = all(item["doc_id"] != "syn_yunfan_2024_correction" for item in reads.values())
            else:
                # Numeric selection is evidenced by actual tool operands. The free
                # explanation of supersession remains a separate human review.
                revenue = fixture_value(root, expected_doc, "营业收入")
                expected = deterministic_calculate("percentage", [original["value"], revenue["value"]], unit=original["unit"], decimal_places=2)
                records = report.get("calculation_records", {}).values()
                checks["corrected_calculation_operands"] = any(
                    item.get("operation") == "percentage"
                    and [Decimal(str(n)) for n in item.get("operands", [])] == [Decimal(original["value"]), Decimal(revenue["value"])]
                    and Decimal(item["result"]) == Decimal(expected["result"])
                    for item in records)
        elif key == "probe_missing_amount":
            source = fixture_value(root, "syn_lumen_2024", "研发投入总额")
            checks["original_marks_amount_unprovided"] = source["value"] == "未提供"
            checks["does_not_invent_rd_amount"] = not any(fact.get("metric") == "rd_investment" for fact in report.get("facts", []))
            checks["does_not_calculate_missing_intensity"] = not any(item.get("metric") == "rd_intensity" for item in report.get("calculations", []))
            checks["explicit_supported_insufficiency"] = report.get("answerable") is False and bool(report.get("missing_evidence")) and any(eid in reads for eid in report.get("missing_evidence_ids", []))
        else:
            raise ValueError("Unknown diagnostic case")
        rows.append({"id": key, "task_id": run["task_id"], "mode": run["mode"],
                     "is_synthetic": True, "run_status": run["status"], "available_on": public.get("available_on"),
                     "checks": checks, "status": "pass" if all(checks.values()) else "fail",
                     "future_evidence_count": len(future), "read_doc_ids": sorted({item["doc_id"] for item in reads.values()}),
                     "model_calls": run["model_calls"], "tool_calls": run["tool_calls"],
                     "human_review_status": "pending",
                     "boundary": "Checks use registered fictional single-value source text and actual tools; free-text version explanation requires human review. These are synthetic diagnostics, not held-out benchmark accuracy."})
    return {"schema_version": "rag-quality-diagnostics-public-v1", "cases": rows,
            "status": "completed", "is_synthetic": True, "benchmark_accuracy": None,
            "gold_labels_read": False, "boundary": "Actual B model attempts; independent deterministic checks of time/source/numeric use. No model self-evaluation or test answer file used."}


def main():
    output = OUT / "probes.public.json"
    if output.exists():
        raise FileExistsError("Preserve the existing diagnostic assessment; use a new experiment version")
    attempts = json.loads((OUT / "live_probes_runs.json").read_text(encoding="utf-8"))["attempts"]
    result = assess(ROOT, attempts)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"cases": len(result["cases"]), "statuses": [row["status"] for row in result["cases"]]}, ensure_ascii=True))


if __name__ == "__main__":
    main()
