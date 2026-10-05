"""New-version neutral paired experiment; no overwrite and no remote writes."""

import argparse
import json
from pathlib import Path

from enterprise_agent.config import PROJECT_ROOT
from enterprise_agent.research_experiment import run_paired_experiment


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=PROJECT_ROOT)
    parser.add_argument("--tasks", type=Path, required=True)
    parser.add_argument("--labels", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--knowledge-snapshot", type=Path)
    parser.add_argument("--contracts", type=Path)
    parser.add_argument("--retrieval-config", type=Path)
    parser.add_argument("--split", choices=["train", "dev", "test"], default="test")
    parser.add_argument("--task-id", action="append")
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--max-pairs", type=int, default=2)
    parser.add_argument("--max-model-calls", type=int, default=32)
    parser.add_argument("--max-tool-calls", type=int, default=72)
    parser.add_argument("--max-seconds", type=float, default=300)
    parser.add_argument("--max-tokens", type=int, default=250000)
    parser.add_argument("--mechanism-forced-search", action="store_true")
    args = parser.parse_args()
    result = run_paired_experiment(args.root, args.tasks, args.labels, args.out,
        knowledge_snapshot=args.knowledge_snapshot, contracts_path=args.contracts,
        retrieval_config=args.retrieval_config, split=args.split, task_ids=args.task_id,
        repeats=args.repeats, max_pairs=args.max_pairs, max_model_calls_total=args.max_model_calls,
        max_tool_calls_total=args.max_tool_calls, max_elapsed_seconds=args.max_seconds,
        max_tokens_total=args.max_tokens, mechanism_forced_search=args.mechanism_forced_search)
    print(json.dumps({"output": str(args.out), "usage": result["actual_budget_usage"],
                      "effect_claim": result["effect_claim"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
