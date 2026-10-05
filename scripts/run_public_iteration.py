"""No-overwrite pb-v2 iteration, official evaluator, independent phase budget."""
import argparse
import json
from pathlib import Path

from enterprise_agent.config import PROJECT_ROOT
from enterprise_agent.public_benchmark_iteration import (
    IterationProfile, freeze_iteration, prepare_selection, run_iteration_round,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=PROJECT_ROOT)
    parser.add_argument("--version", default="pb-v2")
    parser.add_argument("--round")
    parser.add_argument("--split", choices=["dev", "test"], default="dev")
    parser.add_argument("--subset", choices=["old_dev", "new_dev", "all_dev", "new_test"])
    parser.add_argument("--groups", nargs="+", choices=["V", "K_A", "K_P"], default=["V", "K_P"])
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument("--contracts", type=Path)
    parser.add_argument("--context-mode", choices=["full", "compact_v1", "compact_v2"], default="full")
    parser.add_argument("--tool-contract", choices=["v1", "v2"], default="v1")
    parser.add_argument("--progress-feedback", action="store_true")
    parser.add_argument("--finalize-last-call", action="store_true")
    parser.add_argument("--finalize-after-calls", type=int, default=0, help="0 disables; 1..4 exploration calls before a real no-tools final request")
    parser.add_argument("--limit", type=int, help="Predeclared development prefix only; prohibited on test")
    parser.add_argument("--major-change", default="specified_in_round_configuration")
    parser.add_argument("--budget-allocation", choices=["base", "dev_extension_8"], default="base",
                        help="Fixed independent development extension; final test always uses base")
    parser.add_argument("--select", action="store_true")
    parser.add_argument("--freeze", action="store_true")
    args = parser.parse_args()
    if args.select:
        result = prepare_selection(args.root, args.version)
        print(json.dumps({"subsets": {key: len(value) for key, value in result["subsets"].items()},
                          "labels_read": False}))
        return
    if args.snapshot is None or args.contracts is None:
        parser.error("--snapshot and --contracts are required for frozen or actual runs")
    profile = IterationProfile(args.context_mode, args.tool_contract,
                               args.progress_feedback, args.finalize_last_call, args.finalize_after_calls)
    if args.freeze:
        if args.budget_allocation != "base":
            parser.error("Formal test freeze must use --budget-allocation base")
        result = freeze_iteration(args.root, args.version, args.snapshot, args.groups, profile,
                                  contracts=args.contracts)
        print(json.dumps({"freeze_id": result["freeze_id"], "test_samples": len(result["test_sample_ids"])}))
        return
    if args.round is None:
        parser.error("--round is required; old outputs are never overwritten")
    subset = args.subset or ("new_test" if args.split == "test" else "old_dev")
    result = run_iteration_round(args.root, args.version, args.round, args.split, subset,
        args.groups, args.snapshot, profile, contracts_path=args.contracts, max_samples=args.limit,
        major_change=args.major_change, budget_allocation=args.budget_allocation)
    print(json.dumps({"by_group": result["by_group"], "budget": result["budget"]}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(json.dumps({"status": "execution_failed", "exception_type": type(error).__name__,
                          "boundary": "Raw exception text suppressed; no fabricated result"}))
        raise SystemExit(1) from None
