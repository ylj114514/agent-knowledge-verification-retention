"""Read-only, content-free receipts for the FREE/FIELDS development comparison."""
from __future__ import annotations

import math
import re
from datetime import datetime
from pathlib import Path

import streamlit as st

from enterprise_agent.workflow_factored_ui import _read_json

PUBLIC = Path("artifacts/memory_research/mr-v11/20261203-scope-fields-v1/ui-summary.public.json")
GROUPS = ("FREE", "FIELDS")
SOURCES = {"t000018", "t000024", "t000061", "t000062", "t000091"}
TOP = {"schema_version", "status", "kind", "source_count", "repeats",
       "official_task_accuracy", "complete_agent_runs", "published_cards", "groups", "records"}
GROUP_FIELDS = {"group", "qa_planned", "qa_completed", "qa_bound", "final_planned",
                "final_completed", "final_bound", "actual_requests", "known_tokens",
                "unknown_usage_requests", "estimated_known_cost_cny", "elapsed_seconds"}
ROW_FIELDS = {"slot_id", "source_id", "group", "repeat", "qa_planned", "qa_completed",
              "qa_bound", "final_status", "final_bound", "semantic_status"}
FINAL_LABELS = {"completed": "模型已返回", "request_failed": "请求失败", "not_run": "未运行",
                "blocked": "前置条件未满足", "rejected": "结构或引用拒绝"}


def _object(value, keys):
    if not isinstance(value, dict) or set(value) != keys:
        raise ValueError("Unexpected scope receipt fields")


def _integer(value, maximum):
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValueError("Invalid bounded count")


def _number(value):
    if type(value) not in (float, int) or not math.isfinite(value) or not 0 <= value <= 10000000:
        raise ValueError("Invalid known cost or duration")


def _validate(value):
    _object(value, TOP)
    fixed = {"schema_version": "workflow-scope-ui-v1", "kind": "historical_development_replay",
             "source_count": 5, "repeats": 2, "complete_agent_runs": 0, "published_cards": 0}
    if any(type(value[key]) is not type(expected) or value[key] != expected
           for key, expected in fixed.items()):
        raise ValueError("Invalid experiment scope")
    if value["status"] not in {"partial", "completed"} or value["official_task_accuracy"] is not None:
        raise ValueError("No official task accuracy is established by this replay")
    groups, records = value["groups"], value["records"]
    if not isinstance(groups, list) or len(groups) != 2 or not isinstance(records, list) or len(records) != 20:
        raise ValueError("Fixed groups and all original slots are required")
    seen_groups, seen_slots, seen_cells = set(), set(), set()
    for group in groups:
        _object(group, GROUP_FIELDS)
        name = group["group"]
        if name not in GROUPS or name in seen_groups:
            raise ValueError("Invalid comparison group")
        seen_groups.add(name)
        if group["qa_planned"] != 70 or group["final_planned"] != 10:
            raise ValueError("Fixed denominators cannot change")
        for key, maximum in (("qa_planned", 70), ("qa_completed", 70), ("qa_bound", 70),
                             ("final_planned", 10), ("final_completed", 10), ("final_bound", 10),
                             ("actual_requests", 320), ("known_tokens", 6000000),
                             ("unknown_usage_requests", 320)):
            _integer(group[key], maximum)
        if (group["qa_bound"] > group["qa_completed"]
                or group["final_bound"] > group["final_completed"]
                or group["unknown_usage_requests"] > group["actual_requests"]
                or group["actual_requests"] < group["qa_completed"] + group["final_completed"]):
            raise ValueError("Inconsistent observed coverage")
        _number(group["estimated_known_cost_cny"])
        _number(group["elapsed_seconds"])
    for row in records:
        _object(row, ROW_FIELDS)
        if row["source_id"] not in SOURCES or row["group"] not in GROUPS or type(row["repeat"]) is not int or row["repeat"] not in (1, 2):
            raise ValueError("Unexpected source or repeat")
        identifier = row["slot_id"]
        pattern = rf"r1-{row['source_id']}-(?:CRITIQUE|DIRECT)-s2-r{row['repeat']}-{row['group']}"
        if not isinstance(identifier, str) or not re.fullmatch(pattern, identifier) or identifier in seen_slots:
            raise ValueError("Invalid or duplicate slot")
        cell = (row["source_id"], row["repeat"], row["group"])
        if cell in seen_cells:
            raise ValueError("Duplicate comparison cell")
        seen_slots.add(identifier)
        seen_cells.add(cell)
        for key in ("qa_planned", "qa_completed", "qa_bound"):
            _integer(row[key], 8)
        if not 1 <= row["qa_planned"] <= 8 or not row["qa_bound"] <= row["qa_completed"] <= row["qa_planned"]:
            raise ValueError("Invalid per-slot QA coverage")
        if (row["final_status"] not in FINAL_LABELS or type(row["final_bound"]) is not bool
                or row["semantic_status"] != "pending"):
            raise ValueError("Unknown execution result or unearned semantic decision")
        if row["final_bound"] and row["final_status"] != "completed":
            raise ValueError("Cannot bind absent or rejected final output")
        if row["final_status"] in {"completed", "rejected"} and row["qa_bound"] != row["qa_planned"]:
            raise ValueError("Final output lacks complete prerequisites")
        if value["status"] == "completed" and row["final_status"] == "not_run":
            raise ValueError("Completed receipt contains an unrun final slot")
    for group in groups:
        rows = [row for row in records if row["group"] == group["group"]]
        for key in ("qa_planned", "qa_completed", "qa_bound"):
            if sum(row[key] for row in rows) != group[key]:
                raise ValueError("Group QA summary differs from slots")
        if (sum(row["final_bound"] for row in rows) != group["final_bound"]
                or sum(row["final_status"] in {"completed", "rejected"} for row in rows) != group["final_completed"]):
            raise ValueError("Group final summary differs from slots")
    return value


def _read_public(root):
    # Validate the fixed parent path before enumerating only this version's
    # checkpoint names. Never silently fall back when a latest receipt is bad.
    value = _read_json(root, PUBLIC, missing=True)
    parent = Path(root).absolute() / PUBLIC.parent
    checkpoints = sorted(parent.glob("ui-summary-checkpoint-*.public.json"))
    if len(checkpoints) > 100:
        raise ValueError("Too many scope checkpoints")
    if checkpoints:
        for path in checkpoints:
            match = re.fullmatch(r"ui-summary-checkpoint-(\d{8}T\d{12})\.public\.json", path.name)
            if match is None:
                raise ValueError("Invalid scope checkpoint filename")
            datetime.strptime(match[1], "%Y%m%dT%H%M%S%f")
        relative = PUBLIC.parent / checkpoints[-1].name
        value = _read_json(root, relative)
    return None if value is None else _validate(value)


def render_workflow_scope_check(root):
    st.subheader("已知信息与未给出细节 · 表示方式对照")
    st.write("同一完整来源与问题 → FREE自由答复 / FIELDS分栏答复 → 同一受限PATCH → 分开检查内容与费用")
    st.caption("基于5份历史公开开发指南的归档回放，每个来源重复2次。不是新官方测试成绩，也不是完整Agent任务；本页面不调用模型、数据库或发布接口。")
    try:
        value = _read_public(root)
    except (OSError, UnicodeError, ValueError, TypeError):
        st.warning("本轮公开回执读取或格式校验失败；没有生成默认成功记录，原归档未修改。")
        return
    if value is None:
        st.info("本轮真实对照尚无公开回执，当前不能报告覆盖、成本或语义效果。")
        return
    groups = sorted(value["groups"], key=lambda row: GROUPS.index(row["group"]))
    st.write("记录状态：" + ("归档已完成，语义尚待逐条核查" if value["status"] == "completed" else "部分完成；失败与未运行槽位均保留"))
    st.dataframe([{
        "比较组": g["group"], "QA模型返回 / 固定计划": f"{g['qa_completed']} / {g['qa_planned']}",
        "QA引用定位通过 / 固定计划": f"{g['qa_bound']} / {g['qa_planned']}",
        "最终来源绑定 / 固定计划": f"{g['final_bound']} / {g['final_planned']}",
        "实际请求（含诊断）": g["actual_requests"], "已知token": g["known_tokens"],
        "用量未知请求": g["unknown_usage_requests"],
        "已知部分估费/元": ("≥" if g["unknown_usage_requests"] else "") + f"{g['estimated_known_cost_cny']:.8f}",
        "累计请求耗时/秒": round(g["elapsed_seconds"], 2), "语义正确性": "待原文核查",
    } for g in groups], hide_index=True, width="stretch")
    st.caption("70个QA/组与10个最终槽/组是固定执行分母，只有5份来源。引用定位和模型返回不等于回答正确；未知费用不按0处理，估费不是账户账单。历史问题规划费用另列，不算本轮新发生。")
    with st.expander("逐槽实际记录 · 无原文或评分标签", expanded=False):
        st.dataframe([{
            "槽位": row["slot_id"], "来源": row["source_id"], "组": row["group"],
            "重复": row["repeat"], "QA返回": f"{row['qa_completed']} / {row['qa_planned']}",
            "QA定位": f"{row['qa_bound']} / {row['qa_planned']}",
            "最终输出": FINAL_LABELS[row["final_status"]],
            "最终引用绑定": "已定位，语义待核" if row["final_bound"] else "未通过或未执行",
        } for row in value["records"]], hide_index=True, width="stretch")
    st.info("字段存在、草稿保存或运行completed都不证明经验有效。本轮新增发布0、完整Agent任务0；准确率和跨任务采用效果没有由这张工程/执行表证明。")
