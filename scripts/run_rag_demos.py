"""Actual model demonstrations on non-test coursework tasks, without gold labels."""

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from enterprise_agent import PROJECT_ROOT
from enterprise_agent.agent import run_agent
from enterprise_agent.audit import AuditStore
from enterprise_agent.config import load_config, missing_configuration

CASES = [
    {"id": "haier_2024_rd_fact", "case": "fact_query", "doc_ids": ["haier_2024"],
     "question": "查询海尔智家2024年年报中的研发投入总额，说明单位和指标口径，并引用原文。"},
    {"id": "midea_haier_2024_compare", "case": "comparison_calculation",
     "doc_ids": ["midea_2024", "haier_2024"],
     "question": "比较美的集团与海尔智家2024年的研发投入总额，统一成亿元；再分别用研发投入总额除以同期营业收入计算研发强度，结果保留两位小数。核对原表指标与单位，不用研发费用替代投入总额，计算必须调用工具，事实和计算分别列出并给出证据。"},
    {"id": "unprovided_future_period", "case": "insufficient_evidence",
     "doc_ids": ["midea_2023", "midea_2024"],
     "question": "仅根据选定的2023和2024年年报，能否确定美的集团2030年的研发投入？请核对资料覆盖期，不得将过去数值当作未来数值，也不得猜测。"},
    {"id": "historical_publication_cutoff", "case": "publication_time_filter",
     "doc_ids": ["haier_2024"],
     "question": "站在2025年3月1日当时，只使用该日前已经公开的资料，能否从所选年报确定海尔智家2024年的研发投入总额？核对公告日与报告覆盖期，缺少可用资料时明确说明。",
     "retrieval_options": {"available_on": "2025-03-01"}},
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=PROJECT_ROOT)
    parser.add_argument("--variant", choices=["A", "B"], default="B")
    parser.add_argument("--case", choices=[item["id"] for item in CASES])
    args = parser.parse_args()
    root = args.root.resolve()
    settings = load_config(root=root)
    target = root / "artifacts" / f"live_{args.variant}_demos.json"
    missing = missing_configuration(settings)
    if missing:
        target = target.with_name(f"live_{args.variant}_configuration_missing.json")
        target.write_text(json.dumps({"status": "not_run", "real_agent_verified": False,
                                     "missing": missing, "runs": []}, ensure_ascii=False, indent=2),
                          encoding="utf-8")
        print("No model configuration; no model result was generated.")
        return 2
    selected = [item for item in CASES if args.case is None or item["id"] == args.case]
    # Preserve previous actual attempts, including failed reports, across retries.
    previous = json.loads(target.read_text(encoding="utf-8")) if target.exists() else {}
    outputs = list(previous.get("runs", []))
    for case in selected:
        options = dict(case.get("retrieval_options", {})) if args.variant == "B" else None
        result = run_agent(case["question"], case["doc_ids"], config=settings, root=root,
                           variant=args.variant, retrieval_options=options)
        exported = AuditStore(root / "runtime/audit.sqlite3").export_run(result["task_id"])
        outputs.append({"id": case["id"], "case": case["case"], **exported})
        outputs[-1]["prompt_sha256"] = hashlib.sha256(
            (root / "prompts" / ("system.txt" if args.variant == "A" else "system_rag.txt")).read_bytes()
        ).hexdigest()
        print(case["id"], result["mode"], result["status"], result["termination_reason"],
              "model calls:", result["model_calls"], "tool calls:", result["tool_calls"])
        # Persist after every task, so an interrupted request does not lose earlier results.
        prompt_name = "system.txt" if args.variant == "A" else "system_rag.txt"
        target.write_text(json.dumps({
            "created_at": datetime.now(timezone.utc).isoformat(), "variant": args.variant,
            "status": "actual_model_runs", "real_agent_verified": any(
                item["run"]["status"] == "completed" for item in outputs),
            "prompt_sha256": hashlib.sha256((root / "prompts" / prompt_name).read_bytes()).hexdigest(),
            "runs": outputs,
            "boundary": "Demonstrations on development/non-test tasks; not an independent test-set accuracy estimate.",
        }, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
