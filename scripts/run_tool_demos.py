"""Actual tool-only demonstrations, never simulated LLM/Agent predictions."""

import json
from pathlib import Path

from enterprise_agent import PROJECT_ROOT
from enterprise_agent.agent import run_agent
from enterprise_agent.audit import AuditStore
from enterprise_agent.catalog import DataCatalog
from enterprise_agent.config import load_config, missing_configuration
from enterprise_agent.tools import ToolService


def build_demos(root=PROJECT_ROOT):
    root = Path(root)
    catalog = DataCatalog(root)
    store = AuditStore(root / "runtime/audit.sqlite3")
    outputs = []

    def begin(question, doc_ids):
        run = store.start_run(question, doc_ids, mode="tool_demo")
        return run, ToolService(catalog, doc_ids, store, **run)

    def finish(run, report):
        events = store.events(run["task_id"])
        count = sum(event["event_type"] == "tool" for event in events)
        store.finish_run(run["task_id"], "completed", report, "actual_tools_only", 0, count)
        outputs.append(store.export_run(run["task_id"]))

    # No gold labels are read. Navigation derives directly from the selected document.
    real = next(doc for doc in catalog.documents if doc["doc_id"] == "midea_2024")
    run, service = begin("工具事实演示：读取美的2024年报研发投入原表", [real["doc_id"]])
    located = service.dispatch("find_document_pages", {
        "doc_id": real["doc_id"], "keyword": "研发投入金额", "max_results": 5})
    if not located["matches"]:
        raise ValueError("Expected R&D table not found; cannot invent evidence")
    match = located["matches"][0]
    fragment = service.dispatch("read_document_fragment", {
        "doc_id": real["doc_id"], "pdf_page": match["pdf_page"],
        "start_line": max(1, match["line"] - 8), "max_lines": 28})
    finish(run, {"case": "fact_query", "tool_output": fragment,
                 "note": "原文由实际工具读取；未调用模型，也未将预写结论当作Agent报告。"})

    # Values here are an explicit fixture test input, not a model's extracted answer.
    ids = ["syn_yunfan_2023", "syn_yunfan_2024"]
    run, service = begin("模拟工具计算：仅按选定原始版本计算单位变化、跨年份差额和研发强度", ids)
    observations = [service.dispatch("read_document_fragment", {"doc_id": doc_id, "pdf_page": 1})
                    for doc_id in ids]
    refs = [item["evidence_id"] for item in observations]
    first = service.dispatch("convert_unit", {"value": "1500", "from_unit": "万元",
                                               "to_unit": "亿元", "evidence_ids": [refs[0]]})
    second = service.dispatch("convert_unit", {"value": "0.18", "from_unit": "亿元",
                                                "to_unit": "亿元", "evidence_ids": [refs[1]]})
    difference = service.dispatch("calculate", {"operation": "subtract", "operands": [
        second["result"], first["result"]], "unit": "亿元", "evidence_ids": refs})
    growth = service.dispatch("calculate", {"operation": "growth_rate", "operands": [
        second["result"], first["result"]], "unit": "亿元", "evidence_ids": refs})
    intensity = service.dispatch("calculate", {"operation": "percentage", "operands": [
        "0.18", "12"], "unit": "亿元", "evidence_ids": [refs[1]]})
    finish(run, {"case": "comparison_calculation", "observations": observations,
                 "tool_output": [first, second, difference, growth, intensity],
                 "note": "虚构企业fixture中的显式测试输入，实际运算；不是模型自行读表的实验。"})

    run, service = begin("模拟证据不足：资料缺少研发投入，无法计算研发强度", ["syn_lumen_2024"])
    listed = service.dispatch("list_documents", {})
    fragment = service.dispatch("read_document_fragment", {"doc_id": "syn_lumen_2024", "pdf_page": 1})
    finish(run, {"case": "insufficient_evidence", "tool_output": {"catalog": listed, "fragment": fragment},
                 "note": "展示实际缺失资料的原文，未生成或伪造Agent拒答结果。"})

    target = root / "artifacts/tool_demo_runs.json"
    target.write_text(json.dumps({"mode": "tool_demo", "model_calls": 0, "runs": outputs},
                                ensure_ascii=False, indent=2), encoding="utf-8")
    settings = load_config(root=root)
    if missing_configuration(settings):
        missing = run_agent("查询美的2024年研发投入", [real["doc_id"]], root=root)
    else:
        missing = {"status": "configured_not_invoked_by_tool_demo", "model_calls": 0,
                   "note": "工具演示不会自行调用模型。实际Agent任务需从页面或评估器明确启动。"}
    (root / "artifacts/model_configuration_check.json").write_text(
        json.dumps(missing, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已保存3种实际工具演示；模型配置状态：{missing['status']}")
    return outputs


if __name__ == "__main__":
    build_demos()
