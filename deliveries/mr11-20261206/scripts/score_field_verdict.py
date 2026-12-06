"""Compare two write policies on the identical archived fields."""

import json
import sqlite3
from collections import Counter
from run_field_verdict import (
    BASE,
    FROZEN,
    OUT,
    RAW,
    ROOT,
    RATINGS,
    read,
    file_hash,
    tasks,
    digest,
    messages,
    assess,
    write_new,
)
from score_workflow_capacity_dec04 import aggregate_cost


def main():
    f = read(FROZEN)
    assert all(file_hash(ROOT / p) == v for p, v in f["files"].items())
    assert all(file_hash(ROOT / "runtime" / p) == v for p, v in f["protected"].items())
    ratings = {r["slot"]: r for r in read(RATINGS) if r["arm"] == "LATE"}
    rows, records = [], []
    for (slot, g, entry), frozen in zip(tasks(), f["slots"], strict=True):
        r = ratings[slot]
        assert r.get("saved_entry") == entry and slot == frozen["slot"]
        v = read(RAW / "episodes" / (slot + ".json"))
        row = {
            "slot": slot,
            "grade": r["final_grade"],
            "entry": entry,
            "prior_reason": r.get("final", {}).get("reason"),
            "reference_assessment": r["final_assessment"],
            "baseline": "pass" if entry else "none",
            **v,
        }
        if entry is not None:
            req = read(BASE / "requests" / (slot + ".json"))
            packet = messages(g, entry)
            assert digest(packet) == frozen["payload_sha256"] and req["input"]["messages"] == packet
            assert (
                req["execution_mode"] == "live_model"
                and req["request_id"] == slot
                and req["actual_model_requests"] == 1
            )
            assert v == assess(req, g)
            records.append(req)
            row["citation_lines"] = v.get("lines", [])
        rows.append(row)
    assert len(rows) == 28 and len(records) == 27
    ids = {r["request_id"] for r in records}
    assert {
        p.stem for p in (BASE / "requests").glob("*.json") if not p.name.endswith(".intent.json")
    } == ids
    assert {
        p.name.removesuffix(".intent.json") for p in (BASE / "requests").glob("*.intent.json")
    } == ids
    cost = aggregate_cost(records)
    with sqlite3.connect((BASE / "budget.sqlite3").as_uri() + "?mode=ro", uri=True) as db:
        assert {
            t[0] for t in db.execute("SELECT request_id FROM requests WHERE actual_calls=1")
        } == ids
        assert (
            db.execute("SELECT sum(reported_tokens) FROM requests").fetchone()[0] == cost["tokens"]
        )
        assert db.execute("SELECT count(*) FROM tasks").fetchone()[0] == 27
    summary = {
        "n": len(rows),
        "eligible": len(records),
        "cost": cost,
        "states": dict(Counter(r["state"] for r in rows)),
    }
    for arm in ("baseline", "action"):
        summary[arm] = {
            grade: dict(Counter(r[arm] for r in rows if r["grade"] == grade)) for grade in "SACM"
        }
    for name, value in [("paired.public.json", rows), ("summary.public.json", summary)]:
        path = OUT / name
        if path.exists():
            assert read(path) == value
        else:
            write_new(path, value)
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
