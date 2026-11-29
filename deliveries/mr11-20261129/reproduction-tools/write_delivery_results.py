"""Join actual, separately reviewed outputs after the live run; never calls a model.

Requires both assistant rule-review files and the unknown-specialist review.
All new outputs are append-only. A matching existing evaluator copy is accepted;
a conflicting file is rejected. Drafts and model checks remain pending/unpublished.
"""
from __future__ import annotations

import copy
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("D:/大四上实验课")
WORK = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
import run_memory_research_v11_bounded_unknown as runner
from enterprise_agent.workflow_unknown_ui import _validate as validate_ui


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text("utf-8"))


def write_new(path, payload):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def copy_verified(source, target):
    if target.exists():
        if sha(source) != sha(target):
            raise ValueError(f"Refuse to replace different evaluator archive: {target}")
    else:
        with target.open("xb") as stream:
            stream.write(source.read_bytes())
    return {"source": str(source), "path": str(target), "sha256": sha(target)}


def score_counts(rows, field, key="status"):
    return dict(Counter(item[key] for row in rows for item in row[field]))


def actual_cost(bucket):
    # Legacy helper field is named normalized_peak_cny, but declared rates here
    # are the verified OFF-PEAK rates. Public comparison uses an honest name.
    value = bucket["cost"]
    return {
        "actual_requests": bucket["actual_requests"],
        "known_tokens": bucket["known_tokens"],
        "unknown_usage_requests": bucket["unknown_usage_requests"],
        "estimated_known_cost_cny": value["known_part_normalized_peak_cny"],
        "estimated_total_cost_cny": value["normalized_peak_cny"],
        "cache_hit_input_tokens": value["known_part_cache_hit_tokens"],
        "cache_miss_input_tokens": value["known_part_cache_miss_tokens"],
        "output_tokens": value["known_part_completion_tokens"],
        "aggregate_request_seconds": bucket["elapsed_seconds"],
        "diagnostic_retries": bucket["diagnostic_retries"],
        "is_account_bill": False,
    }


def main():
    f = runner.Formation(ROOT)
    required = [WORK / "rules-review-18-24-91.json", WORK / "rules-review-61-62.json",
                WORK / "evaluator-results/review-v1.json"]
    if any(not path.is_file() for path in required):
        raise FileNotFoundError("Wait for all actual semantic reviews: " + ", ".join(str(p) for p in required if not p.is_file()))
    outputs = [f.out / n for n in ("semantic-review.public.json", "comparison.public.json", "formation-reviewed.public.json", "delivery-results-integrity.public.json")]
    if any(path.exists() for path in outputs):
        raise FileExistsError("One or more new delivery outputs already exist; do not silently replace them")
    f.verify()
    public = read(f.out / "formation.public.json")
    costs = read(f.out / "formation.public.cost.json")
    audit = read(f.out / "source-audit.public.json")
    ledger = read(f.out / "ledger.final.public.json")
    checklist = read(f.out / "evaluator/semantic-checklist.json")["items"]
    plan = read(f.inputs)
    public_rows = {r["slot_id"]: r for r in public["records"]}
    expected_slots = {r["slot_id"] for r in plan["slots"]}
    assert len(expected_slots) == 76 and set(public_rows) == expected_slots
    parts = [read(p) for p in required[:2]]
    rows = [r for part in parts for r in part["records"]]
    by_id = {r["slot_id"]: r for r in rows}
    assert len(rows) == 76 and set(by_id) == expected_slots
    unknown = read(required[2])
    unknown_rows = {r["slot_id"]: r for r in unknown["records"]}
    assert len(unknown_rows) == 76 and set(unknown_rows) == expected_slots
    assert public["actual_model_requests"] == ledger["actual_requests"] == 95
    assert public["known_tokens"] == ledger["known_reported_tokens"] == 682139
    assert ledger["unknown_usage_requests"] == 0
    assert costs["retries"] == []
    assert len(audit["records"]) == 95
    assert all(r["status"] == "completed" and not r["supplementary_retry"] for r in audit["records"])
    assert public["published_cards"] == public["complete_agent_runs"] == 0
    assert public["official_task_accuracy"] is None
    source_ids = {s["source_id"] for s in plan["seeds"]}
    assert len(source_ids) == 5
    groups = {}
    secondary_by_source = {}
    secondary_by_repeat = {}
    ui_reviews = []
    merged_records = []
    for slot in plan["slots"]:
        slot_id = slot["slot_id"]
        row, u, real = by_id[slot_id], unknown_rows[slot_id], public_rows[slot_id]
        archive = f.archive / (slot_id + ".json")
        assert row["request_sha256"] == u["request_sha256"] == sha(archive)
        assert row["source_id"] == u["source_id"] == real["source_id"]
        assert row["group"] == u["group"] == real["group"]
        expected_items = {i["id"] for i in checklist if i["trajectory_id"] == row["source_id"]}
        assert {i["id"] for i in row["items"]} == expected_items
        assert len(row["items"]) == len(expected_items)
        assert all(i["status"] in {"supported", "contradicted", "omitted", "uncertain", "not_scored"} for i in row["items"])
        assert all(i["reason"] for i in row["items"])
        assert real["draft"] is not None and real["draft"]["semantic_status"] == "pending"
        assert real["draft"]["publication_authorized"] is False
        assert row["independent_human_review"] is False
        review = copy.deepcopy(row)
        review["unknown_review_summary"] = {
            "final_item_count": len(u["final_items"]),
            "status_counts": dict(Counter(i["status"] for i in u["final_items"])),
            "original_item_count": len(u["original_mappings"]),
            "strict_supported_repairs": sum(bool(i["strict_repair"]) for i in u["original_mappings"]),
            "source": "evaluator/unknown-final-review-v1.json",
        }
        review["overall"] = "needs_revision"
        merged_records.append(review)
        observed = []
        for finding in row.get("findings", []):
            if isinstance(finding, dict):
                observed.append(f"{finding.get('path', '')}: {finding.get('reason', finding.get('detail', finding.get('kind', 'needs review')))}")
            else:
                observed.append(str(finding))
        for item in u["final_items"]:
            if item["status"] != "source_supported_gap":
                observed.append(f"not_established[{item['final_index']}] ({item['status']}): {item['reason']}")
        if not observed:
            observed.append("This remains an unpublished candidate; complete downstream task execution was not evaluated.")
        ui_reviews.append({
            "slot_id": slot_id, "reviewer_kind": "development_assistant", "status": "needs_revision",
            "findings": " | ".join(observed),
            "scope": "实际首请求最终稿：固定规则清单、所附引用与unknown语义分别检查；助手核验，不是独立人审，不是Agent任务正确率；草稿仍pending。",
        })
    assert sum(len(r["items"]) for r in rows) == 404
    for group in ("FULL", "PATCH"):
        rr = [r for r in rows if r["group"] == group]
        real = [r for r in public["records"] if r["group"] == group]
        groups[group] = {
            "final_slot_denominator": 38,
            "usable_final_slots": sum(r["draft"] is not None for r in real),
            "primary_unknown": copy.deepcopy(unknown["summary"]["groups"][group]),
            "secondary_checklist": {
                "denominator": sum(len(r["items"]) for r in rr),
                "status_counts": score_counts(rr, "items"),
                "rules_only_status_counts": dict(Counter(i.get("rules_status", "not_scored") for r in rr for i in r["items"])),
                "scored_items": sum(i["status"] != "not_scored" for r in rr for i in r["items"]),
                "not_scored": sum(i["status"] == "not_scored" for r in rr for i in r["items"]),
                "boundary": "Frozen source-formation diagnostic items repeated over dependent revisions; not task accuracy or independent sample count.",
            },
            "citations": {"denominator": sum(len(r["citations"]) for r in rr), "status_counts": score_counts(rr, "citations")},
            "protected_fields": {"denominator": 38, "unchanged": sum(r["protected_fields"]["unchanged"] for r in real),
                                  "structural_preservation_not_semantic_truth": True},
            "revision_cost": actual_cost(costs["per_bucket"][group]),
            "complete_candidate_pass_claim": None,
        }
        for source in source_ids:
            sr = [r for r in rr if r["source_id"] == source]
            secondary_by_source.setdefault(source, {})[group] = {"denominator": sum(len(r["items"]) for r in sr), "status_counts": score_counts(sr, "items")}
        for repeat in (1, 2):
            sr = [r for r in rr if r["repeat"] == repeat]
            secondary_by_repeat.setdefault(str(repeat), {})[group] = {"denominator": sum(len(r["items"]) for r in sr), "status_counts": score_counts(sr, "items")}
    full = groups["FULL"]["revision_cost"]
    patch = groups["PATCH"]["revision_cost"]
    deltas = {}
    for name in ("known_tokens", "output_tokens", "estimated_known_cost_cny", "aggregate_request_seconds"):
        before, after = full[name], patch[name]
        deltas[name] = {"FULL": before, "PATCH": after, "absolute_change_patch_minus_full": after - before,
                        "relative_reduction": (before - after) / before if before else None}
    comparison = {
        "schema_version": "workflow-bounded-unknown-comparison-v1", "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "study_version": runner.VERSION, "status": "completed_assistant_review",
        "unit": {"independent_source_guides": 5, "historical_seed_drafts": 19, "repeats": 2, "final_slots": 76,
                 "paired_seed_repeat_records": 38, "independent_unseen_test_tasks": 0},
        "groups": groups,
        "shared_checker": copy.deepcopy(unknown["summary"]["shared_checker"]),
        "unknown_by_source": copy.deepcopy(unknown["summary"]["by_source"]),
        "unknown_by_repeat": copy.deepcopy(unknown["summary"]["by_repeat"]),
        "secondary_checklist_by_source": secondary_by_source,
        "secondary_checklist_by_repeat": secondary_by_repeat,
        "unknown_paired_records": copy.deepcopy(unknown["paired_records"]),
        "revision_only_deltas": deltas,
        "shared_cost": actual_cost(costs["per_bucket"]["SHARED_CHECK"]),
        "all_cost": {"actual_requests": 95, "known_tokens": 682139, "unknown_usage_requests": 0,
                     "estimated_known_cost_cny": costs["cost"]["known_part_normalized_peak_cny"],
                     "estimated_total_cost_cny": costs["cost"]["normalized_peak_cny"],
                     "aggregate_request_seconds": costs["elapsed_seconds"], "is_account_bill": False},
        "prices": {"period": costs["period"], "rates_cny_per_million": costs["rates_cny_per_million"],
                   "legacy_field_note": "normalized_peak_cny in the raw cost archive is a legacy field name; the actual declared price basis is off_peak."},
        "api_failures": 0, "diagnostic_retries": 0, "unresolved_usage": 0,
        "published_cards": 0, "official_agent_accuracy": None,
        "boundaries": [
            "Primary endpoint is source-supported repair of previously contradicted unknown items; deletion or narrowing to ambiguity is not a successful repair.",
            "Frozen rule checklist and attached-citation diagnostics are secondary, reported separately from unknown repair.",
            "All 19 available historical final drafts were included; the one previous missing final draft is excluded with its recorded eligibility reason, not filtered by today's results.",
            "Five guides and dependent draft repeats are too small for a significant general superiority claim; repeated slots are not new independent tasks.",
            "Shared-check cost is counted once in the actual total and shown separately from revision-only arm costs. Historical seed formation is sunk shared cost, not today's bill.",
            "Cost savings are observed request/token costs at the same off-peak rates and observed cache mix, not an account bill or downstream Agent efficiency claim.",
            "No old-day score comparison, official benchmark task accuracy, publication, cross-session deployment or independent human approval is claimed.",
            "PATCH protects specified fields by program; it also preserves existing defects and may introduce wrong unknown assertions. It has not repaired the primary target errors here.",
        ],
    }
    semantic = {"schema_version": "workflow-bounded-unknown-semantic-review-v1", "reviewer_kind": "development_assistant",
                "independent_human_review": False, "records": merged_records,
                "unknown_review_path": "evaluator/unknown-final-review-v1.json",
                "checklist_review_scope": "Frozen 27 items; five-guide repeated candidate formation diagnostics only",
                "primary_unknown_summary": copy.deepcopy(unknown["summary"]),
                "separate_from_model_checker": True, "publication_authorized": False}
    reviewed = copy.deepcopy(public)
    reviewed["semantic_review"] = ui_reviews
    validate_ui(reviewed)
    assert reviewed["records"] == public["records"] and reviewed["shared_checks"] == public["shared_checks"]
    assert len(json.dumps(reviewed, ensure_ascii=False).encode("utf-8")) < 4 * 1024 * 1024
    archives = []
    eval_dir = f.out / "evaluator"
    for source in [*required[:2], *sorted(WORK.glob("rules-review-*-integrity.json"))]:
        archives.append(copy_verified(source, eval_dir / source.name))
    for source in sorted((WORK / "evaluator-results").glob("*.json")):
        name = "unknown-final-review-v1.json" if source.name == "review-v1.json" else "unknown-" + source.name
        archives.append(copy_verified(source, eval_dir / name))
    for source in sorted((WORK / "evaluator-baseline").glob("*.json")):
        archives.append(copy_verified(source, eval_dir / ("baseline-" + source.name)))
    f.verify()
    write_new(outputs[0], semantic)
    write_new(outputs[1], comparison)
    write_new(outputs[2], reviewed)
    validate_ui(read(outputs[2]))
    receipt = {"status": "passed", "slots": 76, "checklist_item_checks": 404,
               "primary_unknown_item_checks": 480, "all_actual_primary_hashes_match": True,
               "source_and_freeze_unchanged": True, "published_cards": 0,
               "all_drafts_and_model_proposals_still_pending": True,
               "ui_schema_passed": True, "copied_evaluator_artifacts": archives,
               "outputs": [{"path": str(p), "sha256": sha(p)} for p in outputs[:3]],
               "review_inputs": [{"path": str(p), "sha256": sha(p)} for p in required],
               "account_bill_verified": False, "official_agent_accuracy": None}
    write_new(outputs[3], receipt)
    print(json.dumps({"status": "passed", "outputs": receipt["outputs"], "groups": {g: {"secondary_checklist": groups[g]["secondary_checklist"], "citations": groups[g]["citations"]} for g in groups}}, ensure_ascii=False))


if __name__ == "__main__":
    main()
