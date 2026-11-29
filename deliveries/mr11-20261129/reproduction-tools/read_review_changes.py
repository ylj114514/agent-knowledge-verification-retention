"""Show actual changes to previously inspected clauses; equality is not a semantic score."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path("D:/大四上实验课")
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
import run_memory_research_v11_bounded_unknown as m


def clauses(payload):
    values = {"object": payload["object"]}
    for i, rule in enumerate(payload["rules"]):
        for name in ("condition", "action"):
            if rule[name] is not None:
                values[f"rules[{i}].{name}"] = rule[name]
        for j, exception in enumerate(rule["exceptions"]):
            values[f"rules[{i}].exceptions[{j}]"] = exception
    return values


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source")
    parser.add_argument("--group", choices=("FULL", "PATCH"), default="FULL")
    args = parser.parse_args()
    f = m.Formation(ROOT)
    plan = m.read(f.inputs)
    seeds = {s["seed_id"]: s for s in plan["seeds"]}
    for slot in plan["slots"]:
        if slot["source_id"] != args.source or slot["group"] != args.group:
            continue
        path = f.archive / (slot["slot_id"] + ".json")
        if not path.exists():
            print("NOT_YET_SAVED", slot["slot_id"])
            continue
        seed = seeds[slot["seed_id"]]
        raw = m.read(path)
        original = m.parse_reference_draft(seed["seed_text"])
        status, draft, protected = m.validate_revision(seed, slot, raw, f.catalog().verify_quote)
        print("\nSLOT", slot["slot_id"], status["status"], status["validation_status"], protected)
        if draft is None:
            continue
        revised = json.loads(raw["text"]) if slot["group"] == "FULL" else {**original, **json.loads(raw["text"])}
        before, after = clauses(original), clauses(revised)
        references = {r["ref_id"]: r for r in seed["refs"]}
        for name in sorted(set(before) | set(after)):
            if before.get(name) == after.get(name):
                continue
            print("CHANGE", name, "BEFORE", json.dumps(before.get(name), ensure_ascii=False),
                  "AFTER", json.dumps(after.get(name), ensure_ascii=False))
            if after.get(name):
                print("CITED", json.dumps([{k: references[r["ref_id"]][k] for k in ("char_start", "char_end", "text")}
                                           for r in after[name]["evidence"]], ensure_ascii=False))
        if original["method_steps"] != revised["method_steps"]:
            print("STEPS_BEFORE", json.dumps(original["method_steps"], ensure_ascii=False))
            print("STEPS_AFTER", json.dumps(revised["method_steps"], ensure_ascii=False))
        print("UNKNOWNS", json.dumps(revised["not_established"], ensure_ascii=False))


if __name__ == "__main__":
    main()
