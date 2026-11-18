"""Read-only comparison of mixed-field and observation-only retrieval keys."""

from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

from enterprise_agent.workflow_memory_ui import (
    _cost_cells,
    _count,
    _number,
    _validate_evidence_blocks,
)

_DIRECTORY = Path("artifacts/memory_research/mr-v10/20261118-fields")
_FILES = {"summary.public.json", "per-task.public.json", "evidence-view.public.json"}
_ARMS = {"MIXED": "MIXED · URL / 动作 / 原文", "OBSERVATION": "OBSERVATION · URL / 原文"}
_MAX_BYTES = 8_000_000
_READ_ERRORS = (OSError, UnicodeError, ValueError, TypeError, RecursionError)


def _read_public(root, filename):
    if filename not in _FILES:
        raise ValueError("Unregistered fields-study file")
    workspace = Path(root)
    if workspace.is_symlink() or getattr(workspace, "is_junction", lambda: False)():
        raise ValueError("Linked project directory")
    workspace = workspace.resolve()
    target = workspace
    for part in (_DIRECTORY / filename).parts:
        target = target / part
        if target.is_symlink() or getattr(target, "is_junction", lambda: False)():
            raise ValueError("Linked fields-study path")
    if not target.resolve().is_relative_to(workspace):
        raise ValueError("Public result escapes project")
    if not target.exists():
        return None
    if not target.is_file() or target.stat().st_size > _MAX_BYTES:
        raise ValueError("Public result is not a bounded file")
    with target.open("rb") as source:
        raw = source.read(_MAX_BYTES + 1)
    if len(raw) > _MAX_BYTES:
        raise ValueError("Public result exceeds size limit")
    value = json.loads(raw.decode("utf-8"))
    if value is None:
        raise ValueError("Public result is null")
    return value


def _validate_summary(value):
    if not isinstance(value, dict) or value.get("unique_tasks") != 32:
        raise ValueError("Unexpected fields-study summary")
    groups = value.get("groups")
    if not isinstance(groups, dict) or set(groups) != set(_ARMS):
        raise ValueError("Unexpected comparison arms")
    for group in groups.values():
        if (not isinstance(group, dict) or group.get("unique_tasks") != 32
                or group.get("repeats") != 2 or group.get("denominator") != 64):
            raise ValueError("Unexpected planned denominators")
        repeats = group.get("per_repeat")
        if (not isinstance(repeats, dict) or set(repeats) != {"1", "2"}
                or any(type(count) is not int or not 0 <= count <= 32 for count in repeats.values())
                or group.get("correct") != sum(repeats.values())):
            raise ValueError("Invalid repeat results")
    return value


def _render_summary(summary):
    rows = []
    for arm, label in _ARMS.items():
        group = summary["groups"][arm]
        full, known, unknown = _cost_cells(group)
        rows.append({
            "组别": label,
            "第 1 次正确 / 32 题": f"{group['per_repeat']['1']} / 32",
            "第 2 次正确 / 32 题": f"{group['per_repeat']['2']} / 32",
            "实际请求（含重试）": _count(group.get("requests")),
            "已知 token（含重试）": _count(group.get("known_tokens")),
            "用量未知请求": _count(group.get("unknown_usage_requests")),
            "完整费用估算（元）": full, "已知部分费用（元）": known,
            "计费未知请求": unknown,
            "首次请求原始状态": json.dumps(group.get("statuses", "未记录"), ensure_ascii=False),
        })
    st.dataframe(rows, hide_index=True, use_container_width=True)
    st.caption("正确数采用首次请求；失败和未运行保留在每次 32 题分母。费用与 token 包括重试。"
               "费用为统一单价估算，不是实际账单；未知费用不计为 0。")
    difference = summary.get("mean_accuracy_difference")
    interval = summary.get("task_cluster_95_interval")
    left, right = st.columns(2)
    left.metric("平均正确率差 · OBSERVATION − MIXED",
                f"{difference * 100:+.2f} 个百分点" if _number(difference) else "未记录")
    valid = (isinstance(interval, list) and len(interval) == 2
             and all(_number(item) for item in interval) and interval[0] <= interval[1])
    right.metric("任务簇重抽样 95% 区间",
                 f"[{interval[0] * 100:+.2f}, {interval[1] * 100:+.2f}] 个百分点"
                 if valid else "未记录")
    st.caption("按 32 道任务聚类；两次重复不是 64 道独立题。此区间只用于正确率差。")
    if summary.get("checkpoint_stop"):
        st.warning("原运行停止状态：" + str(summary["checkpoint_stop"]))


def _render_records(root):
    with st.expander("逐题原始结果与重试恢复", expanded=False):
        try:
            records = _read_public(root, "per-task.public.json")
            if records is None:
                st.info("逐题记录尚未汇总。")
                return
            if (not isinstance(records, list)
                    or any(not isinstance(row, dict) or row.get("arm") not in _ARMS
                           for row in records)):
                raise ValueError("Unexpected per-task records")
            fields = ("task_id", "repeat", "arm", "status", "correct", "unknown",
                      "had_retry", "recovery_correct", "primary_tokens", "primary_elapsed")
            if records:
                st.dataframe([{key: row.get(key) for key in fields} for row in records],
                             hide_index=True, use_container_width=True)
                st.caption("status / correct 保留首次失败及判分；had_retry 与 recovery_correct "
                           "单列重试及恢复结果，不用恢复结果覆盖首次失败。")
            else:
                st.info("逐题记录为空。")
        except _READ_ERRORS:
            st.error("逐题记录无法读取或格式不合规；结果不可用。")


def _validate_evidence(value):
    if not isinstance(value, dict) or set(value) != {"tasks"}:
        raise ValueError("Unexpected evidence export")
    tasks = value["tasks"]
    if not isinstance(tasks, list) or len(tasks) != 32:
        raise ValueError("Expected all 32 original tasks")
    seen = set()
    for task in tasks:
        if not isinstance(task, dict) or set(task) != {"task_id", "question", *_ARMS}:
            raise ValueError("Unexpected task fields")
        identifier, question = task["task_id"], task["question"]
        if (not isinstance(identifier, str) or not identifier or identifier in seen
                or not isinstance(question, str) or not question.strip()):
            raise ValueError("Invalid original task")
        seen.add(identifier)
        for arm in _ARMS:
            packet = task[arm]
            if (not isinstance(packet, dict) or set(packet) != {"question", "evidence"}
                    or packet["question"] != question or not isinstance(packet["evidence"], list)):
                raise ValueError("Packet does not match original question")
            _validate_evidence_blocks("SEGMENT", packet["evidence"])
    return tasks


def _render_evidence(root):
    st.markdown("**两组实际原文与定位**")
    try:
        value = _read_public(root, "evidence-view.public.json")
        if value is None:
            st.info("实际证据尚未导出；不生成替代示例。")
            return
        tasks = _validate_evidence(value)
    except _READ_ERRORS:
        st.error("实际证据无法读取或未通过字段检查；对照不可用。")
        return
    by_id = {task["task_id"]: task for task in tasks}
    selected = st.selectbox("选择原始流程题（第二轮）", list(by_id), key="mr10_fields_evidence_task")
    task = by_id[selected]
    st.write(task["question"])
    for column, (arm, label) in zip(st.columns(2), _ARMS.items()):
        with column, st.expander(label + " · 实际证据", expanded=False):
            st.json(task[arm], expanded=False)
    st.caption("OBSERVATION 只从检索键排除动作；命中证据中的原始动作与位置仍保留。"
               "位置一致不等于语义正确。")


def render_workflow_memory_fields_study(root):
    """Render only the second round's three fixed public JSON artifacts."""
    st.subheader("流程经验检索 · 第二轮字段对照")
    st.caption("同一 32 道既用开发题，每组 2 次重复。受限文本记忆检索与固定读者问答；"
               "不是官方完整基准或完整 Agent 执行成功率。")
    try:
        summary = _read_public(root, "summary.public.json")
        if summary is None:
            st.info("第二轮结果尚未汇总；不预填正确数或费用。")
        else:
            _render_summary(_validate_summary(summary))
    except _READ_ERRORS:
        st.error("第二轮汇总无法读取或格式不合规；结果不可用。")
    _render_records(root)
    _render_evidence(root)
