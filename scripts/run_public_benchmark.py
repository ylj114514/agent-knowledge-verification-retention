"""No-overwrite official subset runs; phase-wide ledger enforces user's budget."""
import argparse
import json
from pathlib import Path

from enterprise_agent.config import PROJECT_ROOT
from enterprise_agent.public_benchmark_experiment import freeze_experiment, run_public_round


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=PROJECT_ROOT)
    parser.add_argument("--version", default="pb-v1")
    parser.add_argument("--round", required=True)
    parser.add_argument("--split", choices=["dev", "test"], default="dev")
    parser.add_argument("--groups", nargs="+", choices=["V", "K_A", "K_P"], default=["V", "K_A"])
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--contracts", type=Path)
    parser.add_argument("--freeze", action="store_true")
    args = parser.parse_args()
    if args.freeze:
        result = freeze_experiment(args.root, args.version, args.snapshot,
                                   "program_prefetch" if "K_P" in args.groups else "autonomous")
        print(json.dumps({"freeze_id": result["freeze_id"]}))
        return
    contracts = json.loads(args.contracts.read_text(encoding="utf-8")) if args.contracts else None
    result = run_public_round(args.root, args.version, args.round, args.split, args.groups,
                              args.snapshot, contracts=contracts)
    print(json.dumps({"by_group": result["by_group"], "budget": result["budget"]}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(json.dumps({"status": "execution_failed", "exception_type": type(error).__name__,
                          "boundary": "Raw exception details suppressed to protect local credentials"}))
        raise SystemExit(1) from None
