"""Read-only MR10 public results; never call models or open runtime databases."""

from __future__ import annotations

import json
import math
from pathlib import Path

import streamlit as st

_RESULT_DIRECTORY = Path("artifacts/memory_research/mr-v10/20261118-segments-v2")
_FILES = {"summary.public.json", "per-task.public.json", "evidence-view.public.json"}
_MAX_BYTES = 8_000_000
_ARMS = {"PREFIX": "PREFIX · 前缀状态窗", "SEGMENT": "SEGMENT · 完整来源片段"}


def _read_public(root, filename):
    """Read one fixed public file, rejecting links, escapes and oversized input."""
    if filename not in _FILES:
        raise ValueError("Unregistered MR10 public file")
    workspace = Path(root)
    if workspace.is_symlink() or getattr(workspace, "is_junction", lambda: False)():
        raise ValueError("Linked project directory")
    workspace = workspace.resolve()
    target = workspace
    for part in (_RESULT_DIRECTORY / filename).parts:
        target = target / part
        if target.is_symlink() or getattr(target, "is_junction", lambda: False)():
            raise ValueError("Linked MR10 result path")
    if not target.resolve().is_relative_to(workspace):
        raise ValueError("MR10 result escapes project")
    if not target.exists():
        return None
    if not target.is_file() or target.stat().st_size > _MAX_BYTES:
        raise ValueError("MR10 result is not a bounded file")
    with target.open("rb") as source:
        raw = source.read(_MAX_BYTES + 1)
    if len(raw) > _MAX_BYTES:
        raise ValueError("MR10 result exceeds size limit")
    value = json.loads(raw.decode("utf-8"))
    if value is None:
        raise ValueError("MR10 public result is null")
    return value


def _number(value):
    return (type(value) in (int, float) and math.isfinite(value))


def _count(value):
    return value if type(value) is int and value >= 0 else "未记录"


def _validate_summary(summary):
    if not isinstance(summary, dict) or summary.get("unique_tasks") != 32:
        raise ValueError("Unexpected MR10 summary schema")
    groups = summary.get("groups")
    if not isinstance(groups, dict) or set(groups) != set(_ARMS):
        raise ValueError("Unexpected MR10 comparison groups")
    for group in groups.values():
        if (not isinstance(group, dict) or group.get("unique_tasks") != 32
                or group.get("repeats") != 2 or group.get("denominator") != 64):
            raise ValueError("Unexpected MR10 planned denominators")
        repeats = group.get("per_repeat")
        if not isinstance(repeats, dict) or set(repeats) != {"1", "2"}:
            raise ValueError("Missing MR10 repeat results")
        if any(type(value) is not int or not 0 <= value <= 32 for value in repeats.values()):
            raise ValueError("Invalid MR10 correct count")
        if group.get("correct") != sum(repeats.values()):
            raise ValueError("MR10 correct counts disagree")
    return summary


def _cost_cells(group):
    billing = group.get("peak_estimate_cny")
    if not isinstance(billing, dict):
        return "未知", "未知", "未记录"
    total = billing.get("normalized_peak_cny")
    known_part = billing.get("known_part_normalized_peak_cny")
    unknown = billing.get("unknown_requests")
    # An estimate is complete only when every billed request has known usage.
    complete = (_number(total) and total >= 0 and unknown == 0
                and type(billing.get("known_requests")) is int
                and billing["known_requests"] > 0)
    return (f"{total:.6f}" if complete else "未知",
            f"{known_part:.6f}" if _number(known_part) and known_part >= 0 else "未知",
            _count(unknown))


def _render_groups(summary):
    rows = []
    for arm, label in _ARMS.items():
        group = summary["groups"][arm]
        total_cost, known_cost, unknown_cost = _cost_cells(group)
        rows.append({
            "组别": label,
            "第 1 次正确 / 32 题": f"{group['per_repeat']['1']} / 32",
            "第 2 次正确 / 32 题": f"{group['per_repeat']['2']} / 32",
            "实际请求（含重试）": _count(group.get("requests")),
            "已知 token（含重试）": _count(group.get("known_tokens")),
            "用量未知请求": _count(group.get("unknown_usage_requests")),
            "完整费用估算（元）": total_cost,
            "仅已知部分费用（元）": known_cost,
            "计费未知请求": unknown_cost,
            "累计请求耗时（秒）": (round(group["elapsed_seconds"], 2)
                              if _number(group.get("elapsed_seconds")) else "未记录"),
        })
    st.dataframe(rows, hide_index=True, use_container_width=True)
    st.caption("正确数使用每槽首次请求；失败与未运行仍保留在每次 32 题分母中。"
               "token、费用和累计请求耗时含重试，累计耗时不等于并发墙钟时间。"
               "费用为统一峰价估算，不是实际账单；未知部分未计为 0。")

    difference = summary.get("mean_accuracy_difference")
    interval = summary.get("task_cluster_95_interval")
    left, right = st.columns(2)
    left.metric("平均正确率差 · SEGMENT − PREFIX",
                f"{difference * 100:+.2f} 个百分点" if _number(difference) else "未记录")
    valid_interval = (isinstance(interval, list) and len(interval) == 2
                      and all(_number(value) for value in interval)
                      and interval[0] <= interval[1])
    right.metric("任务簇重抽样 95% 区间",
                 f"[{interval[0] * 100:+.2f}, {interval[1] * 100:+.2f}] 个百分点"
                 if valid_interval else "未记录")
    st.caption("区间按 32 道任务聚类，先合并同题两次差异；不是把 64 个槽位当独立题。"
               "本公开汇总未提供 token 或费用的置信区间，不将正确率区间用于成本。")

    with st.expander("查看重复结果图与配对变化", expanded=False):
        st.bar_chart([
            {"重复": f"第 {repeat} 次（32 题）",
             **{arm: summary["groups"][arm]["per_repeat"][str(repeat)] for arm in _ARMS}}
            for repeat in (1, 2)
        ], x="重复", y=list(_ARMS), stack=False)
        st.caption("纵轴为正确题数；每组每次分母均为 32。")
        paired = summary.get("paired")
        if isinstance(paired, dict):
            st.dataframe([
                {"重复": f"第 {repeat} 次", "错转对": _count(values.get("0_to_1", 0)),
                 "对转错": _count(values.get("1_to_0", 0)),
                 "均对": _count(values.get("1_to_1", 0)),
                 "均错": _count(values.get("0_to_0", 0))}
                for repeat, values in paired.items() if isinstance(values, dict)
            ], hide_index=True, use_container_width=True)


def _validate_state_fields(state):
    if (type(state["state_index"]) is not int or state["state_index"] < 0
            or not isinstance(state["url"], str)
            or (state["action"] is not None and not isinstance(state["action"], str))):
        raise ValueError("Invalid evidence state location or content type")


def _validate_evidence_blocks(arm, blocks):
    """Allow only actual packet fields; original text is never filtered by words."""
    block_fields = ({"trajectory_id", "states"} if arm == "PREFIX" else
                    {"trajectory_id", "source_hash", "state_index", "url", "action", "fragments"})
    for block in blocks:
        if not isinstance(block, dict) or set(block) != block_fields:
            raise ValueError("Unexpected evidence block fields")
        if not isinstance(block["trajectory_id"], str) or not block["trajectory_id"]:
            raise ValueError("Invalid evidence trajectory identifier")
        if arm == "PREFIX":
            if not isinstance(block["states"], list):
                raise ValueError("Expected a list of original states")
            for state in block["states"]:
                if not isinstance(state, dict) or set(state) != {
                        "state_index", "url", "action", "accessibility_tree", "truncated_fields"}:
                    raise ValueError("Unexpected original state fields")
                _validate_state_fields(state)
                if (not isinstance(state["accessibility_tree"], str)
                        or not isinstance(state["truncated_fields"], list)
                        or any(not isinstance(field, str) for field in state["truncated_fields"])):
                    raise ValueError("Invalid original state text or truncation metadata")
        else:
            _validate_state_fields(block)
            if (not isinstance(block["source_hash"], str) or not block["source_hash"]
                    or not isinstance(block["fragments"], list)):
                raise ValueError("Invalid fragment provenance")
            for fragment in block["fragments"]:
                if not isinstance(fragment, dict) or set(fragment) != {
                        "field", "char_start", "char_end", "text"}:
                    raise ValueError("Unexpected source fragment fields")
                if (not isinstance(fragment["field"], str) or not fragment["field"]
                        or type(fragment["char_start"]) is not int
                        or type(fragment["char_end"]) is not int
                        or not 0 <= fragment["char_start"] <= fragment["char_end"]
                        or not isinstance(fragment["text"], str)):
                    raise ValueError("Invalid source fragment range or text type")


def _validate_evidence_view(value):
    if not isinstance(value, dict) or set(value) != {"tasks"}:
        raise ValueError("Unexpected MR10 evidence export schema")
    tasks = value["tasks"]
    if not isinstance(tasks, list) or len(tasks) != 32:
        raise ValueError("Expected all 32 original MR10 tasks")
    seen = set()
    for task in tasks:
        if not isinstance(task, dict) or set(task) != {"task_id", "question", *_ARMS}:
            raise ValueError("Unexpected evidence task fields")
        identifier, question = task["task_id"], task["question"]
        if (not isinstance(identifier, str) or not identifier or identifier in seen
                or not isinstance(question, str) or not question.strip()):
            raise ValueError("Invalid or duplicate original task")
        seen.add(identifier)
        for arm in _ARMS:
            packet = task[arm]
            if (not isinstance(packet, dict) or set(packet) != {"question", "evidence"}
                    or packet["question"] != question or not isinstance(packet["evidence"], list)):
                raise ValueError("Evidence packet does not match the original question")
            _validate_evidence_blocks(arm, packet["evidence"])
    return tasks


def _render_evidence_comparison(root):
    st.subheader("实际证据对照")
    st.caption("只读展示从冻结输入导出的原始证据包；保留各组实际原文与位置字段，"
               "不补造未检索到的内容。来源位置可回查不等于语义判断已正确。")
    try:
        value = _read_public(root, "evidence-view.public.json")
        if value is None:
            st.info("实际证据对照尚未导出；没有生成示例或替代证据。")
            return
        tasks = _validate_evidence_view(value)
    except (OSError, UnicodeError, ValueError, TypeError, RecursionError):
        st.error("实际证据文件无法读取或未通过范围、大小及格式检查；对照不可用。")
        return
    task_by_id = {task["task_id"]: task for task in tasks}
    selected = st.selectbox("选择原始流程题", list(task_by_id), key="mr10_evidence_task")
    task = task_by_id[selected]
    st.markdown("**完整原始问题**")
    st.write(task["question"])
    for column, (arm, label) in zip(st.columns(2), _ARMS.items()):
        with column, st.expander(label + " · 实际原文与定位", expanded=False):
            st.json(task[arm], expanded=False)


def render_workflow_memory_study(root):
    """Display only fixed, saved MR10 summaries and per-slot public outcomes."""
    st.subheader("流程经验检索研究 · MR10")
    st.caption("旧开发队列回归：受限文本记忆检索与固定读者问答。"
               "不是官方完整基准成绩，也不是完整 Agent 工作执行成功率。")
    st.write("同一 32 道流程题，每组重复 2 次；比较前缀状态窗与完整来源片段，"
             "证据包上限同为 24,000 字节。64 是每组读者槽位数，不是 64 道独立题。")
    st.caption("项目内说明：docs/memory-research-mr10/protocol.md · "
               "docs/memory-research-mr10/papers.md")

    try:
        summary = _read_public(root, "summary.public.json")
        if summary is not None:
            _validate_summary(summary)
    except (OSError, UnicodeError, ValueError, TypeError, RecursionError):
        st.error("MR10 汇总文件已无法读取或未通过范围、大小及格式检查；结果不可用。")
        summary = None
    else:
        if summary is None:
            st.info("结果尚未汇总：尚无已保存的 MR10 结果；可能尚未开始或尚未完成分析，"
                    "不展示默认成绩。")

    if summary is not None:
        st.caption("汇总保存时间：" + str(summary.get("at") or "未记录"))
        if summary.get("checkpoint_stop"):
            st.warning("原运行记录含停止状态：" + str(summary["checkpoint_stop"]))
        _render_groups(summary)
        with st.expander("运行状态与研究边界", expanded=False):
            st.json({
                "各组首次请求状态": {
                    arm: summary["groups"][arm].get("statuses", "未记录") for arm in _ARMS
                },
                "评分口径": summary.get("scoring", "未记录"),
                "来源检查": summary.get("source_checks", "未记录"),
                "独立人工审核": summary.get("independent_human_review", "未记录"),
            })

    with st.expander("逐题记录 · 每个重复与首次请求分别保留", expanded=False):
        try:
            records = _read_public(root, "per-task.public.json")
            if records is None:
                st.info("尚无逐题结果文件。")
            elif (not isinstance(records, list)
                  or any(not isinstance(row, dict) for row in records)):
                st.error("逐题结果格式不正确，未展示为已完成结果。")
            elif records:
                # Restrict displayed fields to public outcomes, never arbitrary payload text.
                fields = ("task_id", "repeat", "arm", "status", "correct", "unknown",
                          "primary_tokens", "primary_elapsed", "had_retry", "recovery_correct")
                st.dataframe([{key: row.get(key) for key in fields} for row in records],
                             hide_index=True, use_container_width=True)
                st.caption("correct 为首次请求判分，recovery_correct 为重试恢复后结果；"
                           "二者分开保留。缺失用量保持空值。")
            else:
                st.info("逐题结果文件为空。")
        except (OSError, UnicodeError, ValueError, TypeError, RecursionError):
            st.error("逐题文件已无法读取或未通过范围、大小及格式检查；未以空记录代替。")

    _render_evidence_comparison(root)
