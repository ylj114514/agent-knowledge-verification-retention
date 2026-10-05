"""Read-only replay of registered pb-v2 public experiments in the existing app.

This page never loads evaluator label files, private configuration or runtime DBs.
Saved evaluator outcomes are display-only and are never forwarded to an Agent.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

import streamlit as st

from enterprise_agent.public_benchmark_data import PublicBenchmarkCatalog

VERSION = "pb-v2"
ROOT_FILES = {"selection.public.json", "freeze.public.json", "comparison.public.json",
              "acceptance.public.json", "papers/manifest.public.json", "training/reuse.public.json"}
ROUND_FILE = re.compile(r"([a-z0-9][a-z0-9-]{0,63})/(configuration|summary|analysis(?:-v[0-9]+)?)\.public\.json")
PRIVATE_FIELDS = {"api_key", "authorization", "access_token", "password", "secret",
                  "reasoning_content", "hidden_reasoning", "private_reasoning"}
OUTCOME_NAMES = {"not_queried": "未查询", "query_failed": "查询失败",
                 "no_applicable_after_query": "查询后没有适用知识",
                 "found_not_provided": "找到但未提供", "provided_no_usage": "提供后未观察到采用",
                 "correct_execution": "正确执行适用方法", "misused_inapplicable": "误用不适用知识",
                 "needs_human_review": "语义采用仍待复核", "not_enabled": "未启用知识"}


def public_view(value):
    """Drop forbidden credential/private-reasoning fields from display objects."""
    if isinstance(value, dict):
        return {key: public_view(item) for key, item in value.items()
                if key.lower() not in PRIVATE_FIELDS}
    if isinstance(value, list):
        return [public_view(item) for item in value]
    return value


def read_iteration_public(root, relative):
    """Only approved JSON names inside the fixed public-results version."""
    if not isinstance(relative, str):
        raise ValueError("A public result name is required")
    match = ROUND_FILE.fullmatch(relative)
    if relative not in ROOT_FILES and not match:
        raise ValueError("Unregistered public result path")
    workspace = Path(root).resolve()
    base = (workspace / "artifacts/public_benchmark" / VERSION).resolve()
    if not base.is_relative_to(workspace):
        raise ValueError("Public version directory escapes project")
    target = (base / relative).resolve()
    if not target.is_relative_to(base):
        raise ValueError("Public result escapes version directory")
    if match and match[2] != "configuration":
        configuration = read_iteration_public(root, match[1] + "/configuration.public.json")
        if configuration is None:
            raise ValueError("Round has no registered public configuration")
    if not target.is_file():
        return None
    value = json.loads(target.read_text(encoding="utf-8"))
    if match and match[2] == "configuration" and (
            value.get("schema_version") != "public-iteration-round-v1"
            or value.get("version") != VERSION or value.get("round_id") != match[1]
            or value.get("execution_mode") not in {"live_agent", "contract_test"}):
        raise ValueError("Invalid round registration")
    return public_view(value)


def public_rounds(root):
    base = Path(root) / "artifacts/public_benchmark" / VERSION
    rounds = []
    if not base.is_dir():
        return rounds
    for directory in sorted(base.iterdir()):
        if not directory.is_dir() or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", directory.name):
            continue
        if not (directory / "configuration.public.json").is_file():
            continue
        try:
            configuration = read_iteration_public(root, directory.name + "/configuration.public.json")
            summary = read_iteration_public(root, directory.name + "/summary.public.json")
        except (ValueError, OSError):
            continue
        rounds.append({"configuration": configuration, "summary": summary})
    return rounds


def is_live_record(configuration, row):
    return (configuration.get("execution_mode") == "live_agent"
            and row.get("result", {}).get("mode") == "live_agent"
            and row.get("score", {}).get("actual_live_execution") is True)


def outcome_rows(configuration, summary):
    """Keep planned denominators; offline injected rows cannot claim live accuracy."""
    output, records = [], (summary or {}).get("records", [])
    planned = configuration.get("task_ids", [])
    for group in configuration.get("groups", []):
        rows = [r for r in records if r.get("group") == group and r.get("sample_id") in planned]
        ids = [r["sample_id"] for r in rows]
        valid = len(ids) == len(set(ids))
        live = [r for r in rows if is_live_record(configuration, r)] if valid else []
        correct = sum(r.get("score", {}).get("official_binary_correct") is True for r in live)
        coverage = sum(r.get("score", {}).get("prediction_coverage") == 1 for r in live)
        output.append({"group": group, "denominator": len(planned), "live_runs": len(live),
                       "correct": correct if live else None,
                       "accuracy": correct / len(planned) if live and planned else None,
                       "prediction_coverage": coverage, "missing_records": len(planned) - len(set(ids)),
                       "duplicate_records": len(ids) - len(set(ids)), "without_valid_prediction": len(planned) - coverage,
                       "status_counts": dict(Counter(r.get("result", {}).get("status", "unknown") for r in rows)),
                       "model_calls": sum(r.get("result", {}).get("model_calls", 0) for r in rows),
                       "tool_calls": sum(r.get("result", {}).get("tool_calls", 0) for r in rows),
                       "reported_tokens": sum(r.get("result", {}).get("token_usage", {}).get("total_tokens", 0) for r in rows),
                       "elapsed_seconds": round(sum(r.get("result", {}).get("elapsed_seconds", 0) for r in rows), 3),
                       "citation_semantic_pending": sum(r.get("score", {}).get("citation_semantic_support") ==
                                                        "not_scored_requires_independent_review" for r in rows),
                       "knowledge_states": dict(Counter(r.get("knowledge_usage_v3", {}).get("outcome", "not_enabled") for r in rows))})
    return output


def paired_outcomes(configuration, summary, baseline="V", candidate="K_P"):
    """Four outcome cells compare the same planned original statement identities."""
    if configuration.get("execution_mode") != "live_agent":
        return {"status": "not_live", "denominator": 0, "counts": {}, "records": []}
    records = {(r.get("sample_id"), r.get("group")): r for r in (summary or {}).get("records", [])}
    if len(records) != len((summary or {}).get("records", [])):
        return {"status": "invalid_duplicate_records", "denominator": 0, "counts": {}, "records": []}
    output = []
    for sample_id in configuration.get("task_ids", []):
        left, right = records.get((sample_id, baseline)), records.get((sample_id, candidate))
        if left is None or right is None:
            transition = "missing_pair"
        else:
            good_left = is_live_record(configuration, left) and left["score"].get("official_binary_correct") is True
            good_right = is_live_record(configuration, right) and right["score"].get("official_binary_correct") is True
            transition = {(True, True): "both_correct", (True, False): "correct_to_wrong",
                          (False, True): "wrong_to_correct", (False, False): "both_wrong"}[good_left, good_right]
        output.append({"sample_id": sample_id, "transition": transition,
                       "baseline_status": (left or {}).get("result", {}).get("status", "missing"),
                       "candidate_status": (right or {}).get("result", {}).get("status", "missing")})
    return {"status": "observed", "denominator": len(output),
            "counts": dict(Counter(r["transition"] for r in output)), "records": output}


def _source_view(catalog, task):
    st.write("原始待核验说法（不等于标准答案）：", task.get("statement", "未记录"))
    try:
        table = catalog.table(task["table_id"])
        original = catalog.read_raw_csv(task["table_id"])
    except (ValueError, OSError, KeyError):
        st.warning("原表不可读取或来源完整性检查未通过；没有补造证据。")
        return
    st.write("表格标题：", table["caption"])
    st.dataframe([{f"{column}: {header}": value
                   for column, (header, value) in enumerate(zip(table["headers"], row, strict=True))}
                  for row in table["rows"]], use_container_width=True)
    with st.expander("原CSV、完整行列与来源版本"):
        st.code(original["raw_text"])
        st.json({key: table.get(key) for key in (
            "table_id", "source_version", "source_url", "original_csv_sha256", "caption", "headers", "rows")})
        st.caption("列名前的序号用于展示位置，不改变原表头；文件与行列校验不证明所有语义解释正确。")


def _show_record(catalog, row, configuration):
    result, score = row.get("result", {}), row.get("score", {})
    st.write("组别：", row.get("group"), "任务：", result.get("task_id", "未记录"),
             "会话：", row.get("session_id", "未记录"))
    st.write("实际状态：", result.get("status", "未记录"),
             "终止原因：", result.get("termination_reason", result.get("reason", "未记录")))
    _source_view(catalog, row.get("public_task", {}))
    if not is_live_record(configuration, row):
        st.warning("本条未确认真实模型运行，不能算作在线基准成绩。")
    st.markdown("**实际回答与评估器记录**")
    if result.get("report"):
        st.json(result["report"])
    else:
        st.info("没有合法最终报告；失败仍保留在计划分母。")
    with st.expander("官方二分类评分与引用检查边界"):
        st.json(score)
        st.caption("这里只回放评估器已保存的评分，不读取标签文件，也不把评分或答案发送给Agent。")
    if result.get("error"):
        st.json(result["error"])
    events = row.get("actual_events", [])
    tools = [event for event in events if event.get("event_type") == "tool"]
    if tools:
        selected = st.selectbox("实际工具调用", list(range(len(tools))),
            format_func=lambda index: f"事件 {tools[index].get('event_id')} · {tools[index].get('name')}",
            key="pb2_tool_event")
        event = tools[selected]
        projection = next((item.get("result", {}) for item in events
            if item.get("event_type") == "context_projection"
            and item.get("result", {}).get("audit_event_id") == event.get("event_id")), None)
        left, right = st.columns(2)
        with left:
            st.write("完整原始工具记录")
            st.json(event)
        with right:
            st.write("实际提供给模型的证据表示")
            if projection:
                st.json(projection)
                st.caption("这是实际记录的序列化表示；缩短表示不等于删除原始证据。")
            else:
                st.write("本调用没有单独的压缩记录，以实际请求日志为准。")
    inputs = [event for event in events if event.get("event_type") == "model_input"]
    with st.expander("每次真实模型请求中的公开消息与预算准入"):
        st.caption("只显示实际发送的消息和工具信息，不生成或展示模型内部思考。")
        if inputs:
            request = st.selectbox("选择实际请求", list(range(len(inputs))),
                format_func=lambda index: f"请求 {index + 1} · 事件 {inputs[index].get('event_id')}",
                key="pb2_model_input")
            st.json(inputs[request])
        else:
            st.write("没有已保存的实际请求记录。")
        st.json([event for event in events if event.get("event_type") == "budget_admission"])
    with st.expander("知识查询、版本、实际提供与具体方法执行"):
        usage = row.get("knowledge_usage_v3", {})
        st.write("采用统计：", OUTCOME_NAMES.get(usage.get("outcome"), "未启用知识"))
        st.json(usage)
        st.json([event for event in events if event.get("event_type") in {
            "knowledge_query", "knowledge_provision", "knowledge_read"}])
        st.caption("程序预取与Agent自主查询分别计数。提供、执行观察、语义正确和因果改进分别判断；待核不算通过。")
    with st.expander("引用所指的实际原文"):
        sources = (result.get("report") or {}).get("sources", [])
        if sources:
            for source in sources:
                st.write("证据ID：", source.get("evidence_id", "未记录"))
                st.json(source)
        else:
            st.write("没有最终报告中的引用原文；可从已执行读取工具检查证据。")


def _round_caption(configuration):
    return {"old_dev": "旧开发题回归，已参与优化", "new_dev": "公开开发题，允许调参",
            "all_dev": "公开开发题，允许调参", "new_test": "预登记官方测试子样本"}.get(
                configuration.get("subset"), "未登记任务范围")


def display_public_iteration(root):
    """Additive classroom replay page; no model invocation or review publication."""
    root = Path(root)
    st.subheader("公开基准增量优化 · pb-v2")
    st.caption("研究知识库证据核验、受审核的方法沉淀、跨任务使用和来源更新；企业资料是应用场景。")
    st.info("本页为历史实际记录回放，不会调用模型。V/K使用相同公共核验规则、表格、检索和预算；K增加受管理知识。")
    manifest_path = root / "data/public_benchmark" / VERSION / "manifest.json"
    if not manifest_path.is_file():
        st.warning("公开数据尚未接入；不展示预设成绩。")
        return
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        rounds = public_rounds(root)
        selection = read_iteration_public(root, "selection.public.json")
        freeze = read_iteration_public(root, "freeze.public.json")
    except (ValueError, OSError):
        st.error("公开结果文件不能读取；请检查版本记录，没有自动视为通过。")
        return
    st.write("官方来源：", manifest.get("official_repository"), "来源提交：", manifest.get("upstream_commit"))
    st.write("基准与语言：", manifest.get("benchmark"), manifest.get("language"),
             "登记训练/开发/测试数：", manifest.get("selected_counts"))
    with st.expander("固定抽样、旧测试排除与标签隔离"):
        st.json({key: manifest.get(key) for key in ("created_at", "sampling", "transformations", "corpus_does_not_include", "not_claimed")})
        st.json(selection or {"status": "not_registered"})
        st.caption("数据任务和完整原表可读；官方答案只由评估器读取。没有官方逐行支持标签，不制造Recall@k。")
    with st.expander("训练资料与方法审核来源"):
        catalog = PublicBenchmarkCatalog(root, VERSION)
        tasks = catalog.tasks("train")
        if tasks:
            chosen = st.selectbox("训练原始说法", list(range(len(tasks))),
                format_func=lambda index: tasks[index]["sample_id"], key="pb2_training_task")
            _source_view(catalog, tasks[chosen])
        st.json(read_iteration_public(root, "training/reuse.public.json") or {"status": "not_recorded"})
        st.caption("复用已经实际审核的受限方法；本页不能发布新卡片。独立专家审核和课程用户审核分别记录。")
    st.markdown("**开发轮次与正式测试分别展示**")
    overview = []
    for round_ in rounds:
        cfg = round_["configuration"]
        for group in outcome_rows(cfg, round_["summary"]):
            overview.append({"轮次": cfg["round_id"], "范围": _round_caption(cfg), "组": group["group"],
                "唯一主要改动": cfg.get("major_change"), "真实正确/计划": (
                    f"{group['correct']}/{group['denominator']}" if group["correct"] is not None else "未运行或仅工程检查"),
                "有效回答/计划": f"{group['prediction_coverage']}/{group['denominator']}",
                "真实运行": group["live_runs"], "模型调用": group["model_calls"], "工具调用": group["tool_calls"],
                "实际token": group["reported_tokens"], "耗时秒": group["elapsed_seconds"],
                "引用语义待核": group["citation_semantic_pending"],
                "缺失记录": group["missing_records"], "重复记录": group["duplicate_records"]})
    if overview:
        st.dataframe(overview, use_container_width=True)
        st.caption("有效回答覆盖与准确率分别报告；失败没有合法预测但仍按错误计入分母。价格未可靠登记时金额成本保持未知。")
    else:
        st.info("尚无注册的实际实验轮次；不展示预设分数。")
    if not freeze:
        st.warning("最终方案尚未冻结，正式测试未运行。开发或旧题回归成绩不能当作未见测试成绩。")
    elif not any(r["configuration"].get("split") == "test" and r["summary"] for r in rounds):
        st.warning("已有冻结清单，尚无正式测试结果。")
    if rounds:
        chosen = st.selectbox("查看轮次", list(range(len(rounds))), index=len(rounds) - 1,
            format_func=lambda index: rounds[index]["configuration"]["round_id"], key="pb2_round")
        selected = rounds[chosen]
        cfg, summary = selected["configuration"], selected["summary"]
        st.write("任务范围：", _round_caption(cfg), "运行性质：", cfg.get("execution_mode"))
        with st.expander("该轮固定配置与原始版本记录"):
            st.json(cfg)
            st.json((summary or {}).get("budget", {"status": "not_finished"}))
        if summary:
            paired = paired_outcomes(cfg, summary)
            st.write("同任务V→K配对：", paired["counts"], "配对分母：", paired["denominator"])
            st.dataframe(paired["records"], use_container_width=True)
            st.caption("由错变对、由对变错、保持正确、保持错误全部保留。运行完成不等于正确；少量样本不证明因果提升。")
            st.write("知识阶段统计：", {r["group"]: {OUTCOME_NAMES.get(k, k): v for k, v in r["knowledge_states"].items()}
                for r in outcome_rows(cfg, summary)})
            rows = summary.get("records", [])
            if rows:
                selected_row = st.selectbox("逐题实际过程", list(range(len(rows))),
                    format_func=lambda index: rows[index]["group"] + " · " + rows[index]["sample_id"],
                    key="pb2_record")
                _show_record(PublicBenchmarkCatalog(root, VERSION), rows[selected_row], cfg)
        else:
            st.info("该轮已有配置，结果尚未完成；不填写预测或分数。")
        with st.expander("本轮失败分析与修正理由"):
            for name in ["analysis.public.json", "analysis-v2.public.json"]:
                analysis = read_iteration_public(root, cfg["round_id"] + "/" + name)
                if analysis:
                    st.write(name)
                    st.json(analysis)
    with st.expander("冻结版本与跨轮分析"):
        st.json(freeze or {"status": "not_frozen"})
        st.json(read_iteration_public(root, "comparison.public.json") or {"status": "not_recorded"})
        st.json(read_iteration_public(root, "acceptance.public.json") or {"status": "not_recorded"})
    with st.expander("论文方法与应用边界"):
        papers = read_iteration_public(root, "papers/manifest.public.json") or {}
        for paper in papers.get("papers", []):
            st.write(paper.get("title"), "原文版本：", paper.get("arxiv_version"))
            st.link_button("打开原始论文 · " + paper.get("id", "paper"), paper["pdf_url"])
            st.json({key: paper.get(key) for key in ("method_pages", "sha256", "official_code_url")})
        st.caption("记录的是对论文思路的工程借鉴；没有把论文作者的成绩当成本项目成绩，也不声称完整复现参考模型。")
    st.warning("英文小表格成绩不能代表全部企业PDF任务。语义引用、方法采用、审核权限与来源更新各自验收；待核不计为通过。")
    st.write("旧A/B/V/K、rn-v1、QA和pb-v1历史仍在原有页面；本页不删除旧失败版本。")
