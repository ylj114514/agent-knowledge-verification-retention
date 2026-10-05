"""Persist observable QA findings and pending proposals, never formal memory."""

import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    qa1, qa2 = ROOT / "artifacts/rag_quality/qa-v1", ROOT / "artifacts/rag_quality/qa-v2"
    target = qa1 / "quality_issues.json"
    if target.exists():
        raise FileExistsError("Keep the previous issue list; create a new version")
    audit = json.loads((qa1 / "corpus_audit.json").read_text(encoding="utf-8"))
    trace = [json.loads(line) for line in (qa1 / "traceability.jsonl").read_text(encoding="utf-8").splitlines()]
    dev = json.loads((qa2 / "cases-dev.public.json").read_text(encoding="utf-8"))["cases"]
    test = json.loads((qa2 / "cases-test.public.json").read_text(encoding="utf-8"))["cases"]
    issues = []

    def append(category, status, statement, method, suggestion, basis, synthetic=False, conditions=None):
        issues.append({"issue_id": f"QA-{len(issues)+1:03}", "category": category,
                       "status": status, "statement": statement, "check_method": method,
                       "basis": basis, "is_synthetic": synthetic, "suggestion": suggestion,
                       "applicability": conditions or ["仅适用于已登记版本的指定资料/任务"],
                       "human_review_status": "pending", "publication_status": "candidate_only",
                       "formal_memory_published": False})

    for risk, category, description in [
        ("unit_header_outside_fragment", "切分错误风险", "近邻单位或表头在片段外"),
        ("qualifier_outside_fragment", "切分错误风险", "近邻否定词或限定条件在片段外"),
        ("table_cells_not_validated", "解析错误风险", "表格尚无已核实单元格对应")]:
        example = next(row for row in trace if any(item["code"] == risk for item in row["risks"]))
        append(category, "heuristic_human_pending", f"{audit['risk_counts'][risk]}个片段：{description}，未证实全部错误。",
               "原文页行追踪及启发式相邻位置检查", "回到原始PDF核对必要表头、单位、限定与行列，确认后另存新版本。",
               [{key: example[key] for key in ("evidence_id", "doc_id", "source_version", "original_location")},
                {"artifact": "artifacts/rag_quality/qa-v1/traceability.jsonl", "risk_code": risk}],
               conditions=["启发式命中仅列复核队列，不自动判财务事实错误", "同一片段可有多个风险，不能相加为错误数"])
    append("检索失败", "observed_fixed_regression", "真实历史测试完整证据Recall@5：BM25 10/20，BGE0/20，RRF5/20。",
           "固定配置对人工支持区间完整覆盖检查", "从开发案例定位切分/编码/查询问题；本轮测试不反复调参，后续另设实验版本。",
           [{"artifact": "artifacts/rag_quality/qa-v2/summary-test.public.json", "index_version": audit["index_version"]}])
    append("检索风险", "observed_risk_not_causal_proof", f"实际索引记录{audit['embedding_truncated_chunks']}个BGE输入超过固定512 tokens被截断。",
           "读取索引构建时记录", "在新的开发实验中比较更短切分和上下文关联；不能先认定截断解释了每个漏检。",
           [{"artifact": "data/indexes/current/manifest.json", "index_version": audit["index_version"]}])
    for case in dev:
        if case["capabilities"]["citation"]["status"] == "fail":
            append("证据读取或引用使用错误", "automatic_check_failed", "开发报告额外rd_expense指标的具体引用未获得当前指标标签规则下的支持。",
                   "逐说法引用绑定，核对实际已读原文，不能以报告整体覆盖代替单项支持",
                   "核对研发费用与费用化研发投入的指标名称及口径；复杂财务等价关系交人工复核。",
                   [{"task_id": case["task_id"], "public_case_id": case["id"],
                     "artifact": "artifacts/rag_quality/qa-v2/cases-dev.public.json"}])
    for case in dev + test:
        if case["category"] == "report_validation_failure":
            append("证据使用或报告格式错误", "actual_agent_report_rejected", "实际模型报告包含未放入带证据字段的数值判断，原校验器拦截；不是已证实金额错误。",
                   "SQLite实际终止状态及rejected_report事件", "新实验中要求数值说法进入facts/calculations并绑定来源，保留失败及调用预算。",
                   [{"task_id": case["task_id"], "public_case_id": case["id"], "variant": "B"}], case["is_synthetic"])
    append("评估器计算误报", "fixed_in_new_QA_v2", "QA-v1误用转换程序输入接口及未指定精度，造成3个计算误报。",
           "实际计算事件逐字段绑定并独立确定性复算；开发复核后新版本冻结，再历史重评",
           "使用QA-v2评分结果，原QA-v1成绩保留；不得宣称模型因此提升。",
           [{"artifact": "artifacts/rag_quality/qa-v2/scoring_errata.public.json", "review_version": "QA-v2"}])
    append("原始资料缺失", "expected_insufficient_evidence", "指定范围没有真实格力2025年报；虚构澄光研发金额未提供。",
           "公开任务资料范围与实际工具原文；不是零值推断", "明确缺少报告或金额，保留不可回答；完整拒答解释需人工复核。",
           [{"artifact": "artifacts/rag_quality/qa-v2/cases-test.public.json"},
            {"artifact": "artifacts/rag_quality/qa-v1/probes.public.json", "synthetic_probe_separate": True}])
    append("划分局限", "disclosed_no_silent_resplit", "1个美的2024研发投入事实跨训练任务与测试比较任务复用；历史测试已使用过。",
           "冻结后事实指纹和注册组检查", "保留原标注；后续新建更严格事实/企业/年份留出数据版本，不能冒称当前是完全未见测试。",
           [{"artifact": "artifacts/rag_quality/qa-v2/summary-test.public.json"}])
    append("模拟单位或上下文错误", "candidate_revision_verified", "独立候选中人为设置亿元/万元错误及遗漏限定；修订前失败、修订后与同类新开发输入通过。",
           "原文哈希、字面单位与限定检查，模型调用0", "候选修订及方法待审核，不激活原知识库版本、不发布记忆。",
           [{"artifact": "artifacts/rag_quality/qa-v1/revision_demo.json"}], True)
    result = {"created_at": datetime.now(timezone.utc).isoformat(), "issues": issues,
              "coverage": {"filter_error": "12实际工具检查未发现越过日期问题；不能证明所有可能过滤条件", "fabrication_without_evidence": "独立虚构缺失诊断未补造数值；4历史测试拒答解释保留人审", "parser_confirmed_failure": "本轮抽样尚未证实真实数值解析错误，风险不冒充已确认错误"},
              "boundary": "Actual failures, heuristic risks, expected missing evidence and artificial cases are separate; records are unapproved feedback, never formal memory."}
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"issues": len(issues), "formal_memory_published": False}, ensure_ascii=True))


if __name__ == "__main__":
    main()
