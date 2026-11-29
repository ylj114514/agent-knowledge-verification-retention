"""Read actual primary outputs for source-semantic review; never score by keywords."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path("D:/大四上实验课")
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
import run_memory_research_v11_bounded_unknown as m


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source")
    parser.add_argument("--group", choices=("FULL", "PATCH"), default="FULL")
    parser.add_argument("--seed")
    args = parser.parse_args()
    f = m.Formation(ROOT)
    plan = m.read(f.inputs)
    seeds = {s["seed_id"]: s for s in plan["seeds"]}
    for slot in plan["slots"]:
        if slot["source_id"] != args.source or slot["group"] != args.group or (args.seed and slot["seed_id"] != args.seed):
            continue
        path = f.archive / (slot["slot_id"] + ".json")
        if not path.exists():
            print("NOT_YET_SAVED", slot["slot_id"])
            continue
        raw = m.read(path)
        status, draft, _ = m.validate_revision(seeds[slot["seed_id"]], slot, raw, f.catalog().verify_quote)
        print("\nSLOT", slot["slot_id"], json.dumps(status))
        if draft is None:
            continue
        clauses = [("object", draft["object"])]
        for i, rule in enumerate(draft["rules"]):
            if rule["condition"]:
                clauses.append((f"rules[{i}].condition", rule["condition"]))
            clauses.append((f"rules[{i}].action", rule["action"]))
            clauses.extend((f"rules[{i}].exceptions[{j}]", c) for j, c in enumerate(rule["exceptions"]))
        for name, clause in clauses:
            print(name, clause["text"])
            print("  CITED", json.dumps([{"start": q["char_start"], "end": q["char_end"],
                                        "text": q["quote"]} for q in clause["evidence"]], ensure_ascii=False))
        print("UNKNOWNS", json.dumps(draft["not_established"], ensure_ascii=False))
        print("STEPS", json.dumps(draft["method_steps"], ensure_ascii=False))


if __name__ == "__main__":
    main()
