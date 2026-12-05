"""Reconcile frozen masked annotations, source, wire payloads, usage and field decisions."""

from collections import Counter
import hashlib
import json
import sqlite3

from run_observation_order import (
    ROOT,
    RAW,
    OUT,
    FREEZE,
    NOTE,
    FINAL,
    inputs,
    read,
    validate,
    file_hash,
    write_new,
    wire,
)
from score_workflow_capacity_dec04 import aggregate_cost

ARMS = ("EARLY", "LATE")
STAGES = ("note", "final")
BASE = OUT.parent / "20261203-scope-fields-v1/evaluator/baseline-review.json"


def summarize(rows):
    return {
        "tasks": len(rows),
        "note": dict(Counter(r["note_grade"] for r in rows)),
        "final": dict(Counter(r["final_grade"] for r in rows)),
        "decision": dict(Counter(r["decision"] for r in rows)),
        "correct_note_and_final": sum(r["note_grade"] == r["final_grade"] == "S" for r in rows),
        "independent_notes": sum(r["independent_note"] for r in rows),
        "old_supported_kept": sum(
            r["old_grade"] == "source_supported_gap" and r["decision"] == "keep" for r in rows
        ),
        "old_contradictions_repaired": sum(
            r["old_grade"] == "contradicted_by_source" and r["final_grade"] == "S" for r in rows
        ),
        "old_ambiguities_resolved": sum(
            r["old_grade"] == "ambiguous_scope" and r["final_grade"] == "S" for r in rows
        ),
        "reason_problems": dict(Counter(r["reason_problem"] for r in rows if r["reason_problem"])),
        "billing": aggregate_cost([v for r in rows for v in r["_actual"]]),
    }


def main():
    frozen = read(FREEZE)
    assert all(
        file_hash(ROOT / p) == v for p, v in {**frozen["protected"], **frozen["files"]}.items()
    )
    labels = {stage: read(OUT / "evaluator" / (stage + "-assessment.json")) for stage in STAGES}
    baseline = {
        (s["source_id"], v["original_index"]): v for s in read(BASE)["records"] for v in s["items"]
    }
    archive = RAW / "mr-v8/requests"
    rows = []
    actual_ids = set()
    billed_tokens = 0
    for slot, arm, common, target in inputs():
        outpath = RAW / "episodes" / (slot + ".json")
        episode = read(outpath)
        src, number, _ = slot.split("-")
        idx = int(number[1:])
        source = baseline[src, idx]
        assert source["original_text"] == target
        key = src[-2:] + "-" + str(idx)
        row = {
            "source": src,
            "index": idx,
            "arm": arm,
            "slot": slot,
            "episode_sha256": file_hash(outpath),
            "old_grade": source["status"],
            "original": target,
            "topic": common["topic"],
            "_actual": [],
            "terminal": episode["terminal"],
            "independent_note": False,
            "reason_problem": labels["final"]["reason_problems"].get(key),
            "baseline_reference_ids": [c["ref_id"] for c in source["citations"]],
        }
        first_end = None
        for stage in STAGES:
            pair = sorted(
                ARMS, key=lambda a: hashlib.sha256(f"{stage}{src}-q{idx}-{a}".encode()).hexdigest()
            )
            assessment = labels[stage]
            grade = assessment["rows"][src][idx][pair.index(arm)]
            row[stage + "_grade"] = grade
            row[stage + "_assessment"] = (
                "未产生有效结果"
                if grade == "M"
                else "在完整原文中核对，保留了对应的具体条件或合理未知。"
                if grade == "S"
                else assessment["issues"][key]
            )
            obj = episode.get(stage)
            assert (obj is None) == (grade == "M")
            path = archive / (slot + "-" + stage + ".json")
            if stage == "final" and "note" not in episode:
                assert not path.exists()
                continue
            raw = read(path)
            assert raw["execution_mode"] == "live_model" and raw["task_id"] == slot
            assert raw["actual_model_requests"] == 1
            row["_actual"].append(raw)
            actual_ids.add(raw["request_id"])
            billed_tokens += (raw.get("usage") or {}).get("total_tokens", 0)
            payload = dict(common)
            if stage == "final" or arm == "EARLY":
                payload["not_established"] = target
            if stage == "final":
                payload["note"] = episode["note"]
                assert first_end <= raw["started_at"]
            else:
                first_end = raw["finished_at"]
            expected = [
                {"role": "system", "content": NOTE if stage == "note" else FINAL},
                {"role": "user", "content": wire(payload)},
            ]
            assert raw["input"]["messages"] == expected
            row[stage + "_request_sha256"] = file_hash(path)
            if obj:
                assert validate(json.loads(raw["text"]), stage, common["guide"]) == obj
                if stage == "note" and arm == "LATE":
                    row["independent_note"] = True
                row[stage] = obj
            else:
                assert raw["status"] == "request_failed"
        final = episode.get("final")
        row["decision"] = final["decision"] if final else "missing"
        row["saved_entry"] = (
            (final["replacement"] if row["decision"] == "revise" else target) if final else None
        )
        row["billing"] = aggregate_cost(row["_actual"])
        rows.append(row)
    assert [r["slot"] for r in rows] == frozen["slots"]
    ledger = (RAW / "mr-v8/budget.sqlite3").as_uri() + "?mode=ro"
    with sqlite3.connect(ledger, uri=True) as db:
        assert (
            set(x[0] for x in db.execute("select request_id from requests where actual_calls=1"))
            == actual_ids
        )
        assert (
            db.execute("select sum(reported_tokens) from requests").fetchone()[0] == billed_tokens
        )
        assert db.execute("select count(*) from tasks").fetchone()[0] == 56
    assert {
        p.stem for p in archive.glob("*.json") if not p.name.endswith(".intent.json")
    } == actual_ids
    assert {
        p.name.removesuffix(".intent.json") for p in archive.glob("*.intent.json")
    } == actual_ids
    by = {(r["source"], r["index"], r["arm"]): r for r in rows}
    common_pairs = {
        (src, i) for src, i, a in by if all(by[src, i, g]["decision"] != "missing" for g in ARMS)
    }
    pairs = {}
    for stage in STAGES:
        counts = Counter()
        for src, i, arm in by:
            if arm != ARMS[0]:
                continue
            x, y = (by[src, i, a][stage + "_grade"] == "S" for a in ARMS)
            counts[
                "both" if x and y else "early_only" if x else "late_only" if y else "neither"
            ] += 1
        pairs[stage] = dict(counts)
    groups = {a: summarize([r for r in rows if r["arm"] == a]) for a in ARMS}
    result = {
        "groups": groups,
        "pairs": pairs,
        "common_pairs": len(common_pairs),
        "matched": {
            a: summarize(
                [r for r in rows if r["arm"] == a and (r["source"], r["index"]) in common_pairs]
            )
            for a in ARMS
        },
        "by_source": {
            src: {
                a: summarize([r for r in rows if r["arm"] == a and r["source"] == src])
                for a in ARMS
            }
            for src in sorted({r["source"] for r in rows})
        },
        "failures": [r["slot"] for r in rows if r["decision"] == "missing"],
        "ledger_verified": True,
        "frozen_files_and_protected_databases_verified": True,
        "baseline_sha256": file_hash(BASE),
        "source": "4 historical guides, 28 pairs; no card access or publishing; not an autonomous agent trial",
        "reviewer": "development_assistant, separately masked within question by stage, not independent or double blinded",
        "grade_key": {
            "S": "supported",
            "C": "contradicted",
            "A": "ambiguous",
            "M": "no valid result",
        },
    }
    for row in rows:
        row.pop("_actual")
    for name, payload in [
        ("evaluator/paired-review.public.json", rows),
        ("summary.public.json", result),
    ]:
        path = OUT / name
        if path.exists():
            if read(path) != json.loads(json.dumps(payload)):
                raise ValueError(f"Archived review differs: {name}")
        else:
            write_new(path, payload)
    print(groups, pairs, result["common_pairs"])


if __name__ == "__main__":
    main()
