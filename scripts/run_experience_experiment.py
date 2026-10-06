"""Explicit, append-only stages; no automatic approval or final feedback loop."""
import argparse
import json
from pathlib import Path

from enterprise_agent.experience_experiment import (
    GROUPS, approve_experiences, base, development_decision, empty_snapshot,
    form_experiences, formation_registry, freeze_experiment, ledger, run_phase, revalidate_experiences, validate_unexposed_candidates,
)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=["formation-runs", "form", "revalidate", "development", "validate-candidates", "decision",
                                           "approve", "freeze", "final", "budget", "analysis"])
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--ids", nargs="*")
    parser.add_argument("--formation-version", choices=["formation", "formation-v2"], default="formation")
    parser.add_argument("--development-phase", choices=["development-v1", "development-v2"], default="development-v1")
    parser.add_argument("--analysis-output", choices=["analysis.public.json", "analysis-final.public.json"], default="analysis.public.json")
    parser.add_argument("--reviewer")
    parser.add_argument("--reason")
    parser.add_argument("--authorization")
    parser.add_argument("--human-confirmed", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    directory = base(root)
    if args.stage == "formation-runs":
        result = run_phase(root, "formation-runs-v1", "train", ["G0"], snapshot=empty_snapshot(root))
    elif args.stage == "form":
        result = form_experiences(root, formation_version=args.formation_version)
    elif args.stage == "revalidate":
        result = revalidate_experiences(root)
    elif args.stage == "development":
        formation = json.loads((formation_registry(root) / "experiences.public.json").read_text(encoding="utf-8"))
        result = run_phase(root, args.development_phase, "dev", ["G0", "G1", "G2", "A_NOSELECT"],
            experiences=formation["experiences"],
            snapshot=root / "runtime/public_benchmark/ev-v1/formation/knowledge.sqlite3")
    elif args.stage == "decision":
        result = development_decision(root, phase=args.development_phase)
    elif args.stage == "validate-candidates":
        result = {"trials": validate_unexposed_candidates(root)}
    elif args.stage == "approve":
        result = approve_experiences(root, args.ids, reviewer_display=args.reviewer or "",
            reason=args.reason or "", authorization_basis=args.authorization or "",
            human_confirmed=args.human_confirmed)
    elif args.stage == "freeze":
        result = freeze_experiment(root)
    elif args.stage == "final":
        approval = json.loads((directory / "approval.public.json").read_text(encoding="utf-8"))
        result = run_phase(root, "final-v1", "test", GROUPS, experiences=approval["experiences"],
            retained=approval["retained_ids"], snapshot=approval["knowledge_snapshot_path"])
    elif args.stage == "analysis":
        from enterprise_agent.experience_analysis import analyze_records
        from enterprise_agent.research_experiment import write_new
        result = {}
        for phase in ("formation-runs-v1", "development-v1", "development-v2", "final-v1"):
            records = [json.loads(p.read_text(encoding="utf-8")) for p in (directory / phase / "records").glob("*.json")]
            if records:
                if phase == "final-v1":
                    config = json.loads((directory / phase / "configuration.public.json").read_text(encoding="utf-8"))
                    subset = set(config["group_task_ids"]["A_NOSELECT"])
                    result[phase] = {"main_fifty": analyze_records([r for r in records if r["group"] in {"G0", "G1", "G2"}]),
                        "ablation_subset": analyze_records([r for r in records if r["sample_id"] in subset])}
                else:
                    result[phase] = analyze_records(records)
        write_new(directory / args.analysis_output, result)
    else:
        result = ledger(root).summary()
    print(json.dumps({"stage": args.stage, "output_directory": str(directory),
                      "result_keys": list(result)}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
