"""Independent QA-v2 scoring correction; no Agent/model call and no QA-v1 writes."""

import argparse
from pathlib import Path

from enterprise_agent.config import PROJECT_ROOT
from enterprise_agent.quality_calculation_review import (
    evaluate_calculation_review, freeze_calculation_review,
)
from enterprise_agent.retrieval import EvidenceIndex


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=PROJECT_ROOT)
    parser.add_argument("--split", choices=["dev", "test"])
    parser.add_argument("--freeze", action="store_true")
    parser.add_argument("--predictions", type=Path)
    parser.add_argument("--allow-historical-test", action="store_true")
    args = parser.parse_args()
    if args.freeze:
        if args.split:
            parser.error("Freeze and evaluate are separate actions")
        result = freeze_calculation_review(args.root)
        print(result["status"])
        return 0
    if not args.split or not args.predictions:
        parser.error("Specify split and public prediction pointers, or --freeze")
    result = evaluate_calculation_review(args.root, EvidenceIndex(args.root), args.split,
                                         args.predictions,
                                         allow_historical_test=args.allow_historical_test)
    print(result["experiment_version"], args.split)
    for row in result["agent"]["metrics"]:
        if row["subset"] == "all" and row["capability"] == "calculation":
            print("calculation", row)
    print("Same-attempt evaluator corrections:", len(result["calculation_review_changes"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
