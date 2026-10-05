"""Collect a pinned, limited official TabFact subset; never overwrite an old version."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from enterprise_agent.public_benchmark_data import collect_tabfact, restore_originals


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--version", default="pb-v1")
    parser.add_argument("--commit", help="Exact 40-character official repository commit")
    parser.add_argument("--seed", type=int, default=20261005)
    parser.add_argument("--maximum-rows", type=int, default=30)
    parser.add_argument("--counts", type=int, nargs=3, metavar=("TRAIN", "DEV", "TEST"),
                        help="Fixed label-independent train/dev/test sample counts")
    parser.add_argument("--restore-raw", action="store_true",
                        help="Restore missing registered originals; never modify existing files")
    parser.add_argument("--include-evaluator-raw", action="store_true",
                        help="Also restore original labelled annotations, for evaluator audit only")
    args = parser.parse_args()
    if args.restore_raw:
        result = restore_originals(args.root, args.version,
                                   include_evaluator_raw=args.include_evaluator_raw)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    if args.include_evaluator_raw:
        parser.error("--include-evaluator-raw is only meaningful with --restore-raw")
    manifest = collect_tabfact(args.root, args.version, commit=args.commit, seed=args.seed,
                              counts=dict(zip(("train", "dev", "test"), args.counts,
                                              strict=True)) if args.counts else None,
                              maximum_rows=args.maximum_rows)
    print(json.dumps({"data_version": manifest["data_version"],
                      "upstream_commit": manifest["upstream_commit"],
                      "selected_counts": manifest["selected_counts"],
                      "files": len(manifest["files"]),
                      "labels_in_model_input": False}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
