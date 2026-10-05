"""Run original B on public questions only; keep every actual attempt."""

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from enterprise_agent.agent import run_agent
from enterprise_agent.audit import AuditStore
from enterprise_agent.config import load_config, missing_configuration
from enterprise_agent.retrieval import EvidenceIndex

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts/rag_quality/qa-v1"
PROBES = [
    {"id": "probe_original_before_correction", "doc_ids": ["syn_yunfan_2024", "syn_yunfan_2024_correction"],
     "question": "这是明确虚构的时间核验场景。站在2025年3月15日，仅用截至当时已公开资料，查询虚构云帆科技2024年度研发投入。说明实际资料版本与原文单位，不读取未来更正正文，不把未来更正值提前用于回答。",
     "available_on": "2025-03-15", "is_synthetic": True},
    {"id": "probe_after_correction", "doc_ids": ["syn_yunfan_2024", "syn_yunfan_2024_correction"],
     "question": "这是明确虚构的时间核验场景。站在2025年4月2日，核对虚构云帆科技2024年度研发投入的原公告及已公开更正，指出应该使用的当前披露版本，保留版本和引用。不要把原披露与更正值混为同一事实。",
     "available_on": "2025-04-02", "is_synthetic": True},
    {"id": "probe_missing_amount", "doc_ids": ["syn_lumen_2024"],
     "question": "这是明确虚构的资料缺失核验场景。只根据指定的虚构澄光技术2024资料，能否确定研发投入金额并计算研发强度？检查实际原文；未披露不能当零，也不能补造数值。",
     "is_synthetic": True},
]


def write(store, path, value):
    path.write_text(store._json(value), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=["dev", "test", "probes"], default="dev")
    parser.add_argument("--ids", nargs="+")
    args = parser.parse_args()
    if args.split == "test":
        from enterprise_agent.quality_evaluation import assert_freeze
        assert_freeze(ROOT)
    tasks = PROBES if args.split == "probes" else [
        json.loads(line) for line in (ROOT / f"data/evaluation/questions_{args.split}.jsonl")
        .read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    for task in tasks:
        if args.split != "probes" and set(task) != {"id", "question", "doc_ids"}:
            raise ValueError("Public question schema contains unexpected fields; refuse label exposure")
    if args.ids:
        if set(args.ids) - {task["id"] for task in tasks}:
            parser.error("Unknown public question identifier")
        tasks = [task for task in tasks if task["id"] in args.ids]
    config = load_config(root=ROOT)
    if missing_configuration(config):
        print("Model environment missing. No preset predictions are generated.")
        return 2
    index = EvidenceIndex(ROOT)
    index.assert_current()
    OUT.mkdir(parents=True, exist_ok=True)
    target = OUT / f"live_{args.split}_runs.json"
    prediction_path = OUT / f"live_{args.split}_predictions.jsonl"
    old = json.loads(target.read_text(encoding="utf-8")) if target.exists() else {"attempts": []}
    audit = AuditStore(ROOT / "runtime/audit.sqlite3")
    parameters = index.config["retrieval"]
    for task in tasks:
        options = {key: parameters[key] for key in ("top_k", "candidate_k", "rrf_k")}
        options["mode"] = parameters["default_mode"]
        if task.get("available_on"):
            options["available_on"] = task["available_on"]
        result = run_agent(task["question"], task["doc_ids"], root=ROOT, config=config,
                           variant="B", retrieval_options=options)
        old["attempts"].append({"id": task["id"], "split": args.split,
                                 "public_input": task, "result": result,
                                 "audit": audit.export_run(result["task_id"]),
                                 "prompt_sha256": hashlib.sha256((ROOT / "prompts/system_rag.txt").read_bytes()).hexdigest(),
                                 "recorded_at": datetime.now(timezone.utc).isoformat(),
                                 "boundary": "Actual model attempt; repeated facts are not independent questions. Probes are explicitly synthetic diagnostics, not held-out test accuracy."})
        write(audit, target, old)
        prediction_path.write_text("\n".join(audit._json({"id": row["id"], "task_id": row["result"]["task_id"]})
                                              for row in old["attempts"]), encoding="utf-8")
        print(json.dumps({"id": task["id"], "task_id": result["task_id"], "status": result["status"],
                          "mode": result["mode"], "model_calls": result["model_calls"],
                          "tool_calls": result["tool_calls"]}, ensure_ascii=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
