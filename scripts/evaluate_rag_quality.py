"""Run evaluator-only dev quality checks; test is an explicitly gated regression."""

import argparse
import json
from pathlib import Path

from enterprise_agent.config import PROJECT_ROOT
from enterprise_agent.quality_evaluation import (
    evaluate_quality,
    freeze_quality_plan,
)


def main():
    parser = argparse.ArgumentParser(description="RAG质量评估器：标签仅评分端读取，公开产物不含标准答案")
    parser.add_argument("--root", type=Path, default=PROJECT_ROOT)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--split", choices=["dev", "test"])
    action.add_argument("--freeze", action="store_true")
    parser.add_argument("--predictions", type=Path,
                        help="每行仅{id,task_id}，从SQLite核对真实任务和公开问题")
    parser.add_argument("--allow-historical-test", action="store_true",
                        help="明确授权冻结后的历史固定回归，不称未见测试")
    parser.add_argument("--model-public-config", type=Path,
                        help="仅可提供无密钥的模型公共参数；不读取config/model.json")
    parser.add_argument("--skip-filter-checks", action="store_true")
    args = parser.parse_args()
    if args.split == "test" and not args.allow_historical_test:
        parser.error("test必须明确提供--allow-historical-test，且需已有开发冻结记录")
    from enterprise_agent.retrieval import EvidenceIndex
    root = args.root.resolve()
    index = EvidenceIndex(root)
    if args.freeze:
        public_config = json.loads(args.model_public_config.read_text(encoding="utf-8")) if args.model_public_config else None
        output = freeze_quality_plan(root, index, model_public_configuration=public_config)
        print("开发方案已冻结；索引：", output["fingerprint"]["index_version"])
    else:
        output = evaluate_quality(root, index, split=args.split,
                                  predictions_path=args.predictions,
                                  allow_historical_test=args.allow_historical_test,
                                  run_filter_checks=not args.skip_filter_checks)
        print("评估产物：", root / "artifacts/rag_quality/qa-v1/summary.public.json")
        for row in output["retrieval"]["metrics"]:
            if row["subset"] == "all":
                print(row["mode"], "完整覆盖Recall：", row["recall_complete"],
                      "支持区间分母：", row["evidence_denominator"])
        print("实际任务分类：", json.dumps(output["error_counts"], ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
