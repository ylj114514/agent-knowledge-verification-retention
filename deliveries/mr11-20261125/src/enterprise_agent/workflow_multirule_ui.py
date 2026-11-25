"""Read-only MR11 multi-rule formation replay; no publication or model calls."""

from __future__ import annotations

import json
import math
from pathlib import Path

import streamlit as st

from enterprise_agent import workflow_rule_ui as old

PUBLIC = Path("artifacts/memory_research/mr-v11/20261125-multirule-v2/formation.public.json")
MAX_BYTES = 2 * 1024 * 1024
SOURCES = ("t000018", "t000024", "t000061", "t000062", "t000091")
GROUPS = ("SINGLE", "MULTI")


def _read_public(root):
    workspace = Path(root).absolute()
    candidates = [workspace, *workspace.parents]
    folder = workspace
    for part in PUBLIC.parent.parts:
        folder /= part
        candidates.append(folder)
    target = folder / "formation-reviewed.public.json"
    candidates.append(target)
    for path in candidates:
        if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
            raise ValueError("Linked public artifact")
    if not target.exists():
        target = folder / PUBLIC.name
    candidates.append(target)
    for path in candidates:
        if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
            raise ValueError("Linked public artifact")
    if not target.resolve().is_relative_to(workspace.resolve()):
        raise ValueError("Public artifact escapes workspace")
    if not target.exists():
        return None
    if not target.is_file() or target.stat().st_size > MAX_BYTES:
        raise ValueError("Unbounded public artifact")
    with target.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Unbounded public artifact")
    return _validate_public(json.loads(raw.decode("utf-8"), object_pairs_hook=old._unique_object))


def _draft(draft, row):
    if row["group"] == "SINGLE":
        old._draft(draft, row["slot_id"], row["source_id"])
        return
    fields = old._DRAFT_FIELDS - {"condition", "action", "exceptions"} | {"rules"}
    old._object(draft, fields)
    if draft["schema_version"] != "workflow-rule-draft-v2":
        raise ValueError("Unexpected multi-rule version")
    rules = draft["rules"]
    if not isinstance(rules, list) or not 1 <= len(rules) <= 8:
        raise ValueError("Invalid rule count")
    exceptions = 0
    for rule in rules:
        old._object(rule, {"condition", "action", "exceptions", "semantic_status"})
        if rule["semantic_status"] != "pending":
            raise ValueError("Rule cannot claim approval")
        projected = {k: v for k, v in draft.items() if k != "rules"}
        projected.update({k: v for k, v in rule.items() if k != "semantic_status"})
        projected["schema_version"] = "workflow-rule-draft-v1"
        old._draft(projected, row["slot_id"], row["source_id"])
        exceptions += len(rule["exceptions"])
    if exceptions > 8:
        raise ValueError("Too many shared exceptions")


def _validate_public(value):
    old._object(value, old._TOP_FIELDS)
    if (value["schema_version"] != "workflow-rule-formation-public-v1"
            or value["status"] not in {"completed", "partial"}
            or type(value["slots_planned"]) is not int or value["slots_planned"] != 20
            or value["official_task_accuracy"] is not None
            or type(value["published_cards"]) is not int or value["published_cards"] != 0):
        raise ValueError("Unexpected experiment boundary")
    for key in ("known_tokens", "actual_model_requests", "unknown_usage_requests"):
        old._count(value[key])
    if value["unknown_usage_requests"] > value["actual_model_requests"]:
        raise ValueError("Invalid usage coverage")
    cost = value["estimated_known_cost_cny"]
    if cost is not None and (type(cost) not in (int, float) or not math.isfinite(cost) or cost < 0):
        raise ValueError("Invalid known cost")
    records = value["records"]
    if not isinstance(records, list) or len(records) > 20:
        raise ValueError("Invalid formation slots")
    seen = set()
    for row in records:
        old._object(row, old._RECORD_FIELDS | {"group", "repeat"})
        if (row["group"] not in GROUPS or row["source_id"] not in SOURCES
                or type(row["repeat"]) is not int or row["repeat"] not in (1, 2)
                or row["slot_id"] != f"r{row['repeat']}-{row['source_id']}-{row['group']}"
                or row["slot_id"] in seen):
            raise ValueError("Unexpected or duplicate slot")
        seen.add(row["slot_id"])
        for key in ("status", "binding_status"):
            old._text(row[key])
        for key in ("error_type", "request_id"):
            if row[key] is not None:
                old._text(row[key])
        if row["usage"] is not None:
            old._object(row["usage"], {"prompt_tokens", "completion_tokens", "total_tokens"})
            for count in row["usage"].values():
                old._count(count)
        if row["draft"] is not None:
            _draft(row["draft"], row)
    if not isinstance(value["semantic_review"], list):
        raise ValueError("Invalid review list")
    reviewed = set()
    for review in value["semantic_review"]:
        old._object(review, old._REVIEW_FIELDS)
        if (review["slot_id"] not in seen or review["slot_id"] in reviewed
                or review["reviewer_kind"] != "development_assistant"
                or review["status"] not in {"supported_with_limits", "needs_revision", "not_assessed"}):
            raise ValueError("Unexpected review state")
        reviewed.add(review["slot_id"])
        old._text(review["findings"])
        old._text(review["scope"])
    return value


def _render_draft(draft):
    rules = draft.get("rules", [draft])
    st.text("对象：" + draft["object"]["text"])
    st.dataframe([{
        "规则": i,
        "条件": rule["condition"]["text"] if rule["condition"] else "未形成条件，不代表无条件适用",
        "对应操作": rule["action"]["text"],
        "例外": "\n".join(c["text"] for c in rule["exceptions"]) or "未形成条目，不代表不存在例外",
    } for i, rule in enumerate(rules, 1)], hide_index=True, use_container_width=True)
    st.caption("所有草稿保持 pending、未发布；对应操作是拟提炼内容，不是已经执行的任务。")
    st.markdown("**拟定检查步骤与尚未建立的情况**")
    st.text("\n".join(f"{i}. {step}" for i, step in enumerate(draft["method_steps"], 1)))
    st.text("\n".join(draft["not_established"]) or "没有记录未建立项；不代表已覆盖所有情况。")
    with st.expander("原文片段、位置与来源版本", expanded=False):
        clauses = [("对象", draft["object"])]
        for i, rule in enumerate(rules, 1):
            clauses.append((f"规则{i}操作", rule["action"]))
            if rule["condition"]:
                clauses.append((f"规则{i}条件", rule["condition"]))
            clauses.extend((f"规则{i}例外", c) for c in rule["exceptions"])
        for label, clause in clauses:
            st.caption(label)
            for quote in clause["evidence"]:
                st.text(quote["quote"])
                st.json({k: v for k, v in quote.items() if k != "quote"})
        st.caption("只读已保存引用；本页不重新打开源文件。引用一致不代表语义正确。")


def render_workflow_multirule_formation(root):
    st.subheader("条件与操作分开保存 · MR11 多规则形成")
    st.write("固定公开流程指南形成实验：SINGLE 汇总表示，对照 MULTI 分条表示。")
    st.caption("5 份独立指南（3 新来源、2 回归）× 2 组 × 2 次重复，共20个形成槽；不是20道独立题。")
    st.caption("历史回放；不是 Agent 任务准确率或采用实验。正式知识发布数：0。")
    st.caption("优先读取核查导出 formation-reviewed.public.json；仅不存在时读取原始形成记录。损坏的核查导出不会回退。")
    try:
        value = _read_public(root)
    except (OSError, ValueError, TypeError, RecursionError, RuntimeError):
        st.error("形成记录未通过路径、大小或字段检查，结果不可用；未读取旧版本作为替代。")
        return
    if value is None:
        st.info("尚未运行或尚未保存本轮结果；不显示预设成功。")
        return
    st.caption("归档状态：" + value["status"])
    columns = st.columns(3)
    for column, label, number in zip(columns, ("实际模型请求", "已知 token", "用量未知请求"),
                                     (value["actual_model_requests"], value["known_tokens"], value["unknown_usage_requests"])):
        column.metric(label, number)
    cost = value["estimated_known_cost_cny"]
    st.metric("整体已知部分费用估算（元）", "未知" if cost is None else f"{cost:.6f}")
    st.caption("汇总用量含实际重试，费用是估算而非账户账单；未知费用不记零。下表按各槽首次请求统计。")
    comparison = []
    for group in GROUPS:
        rows = [r for r in value["records"] if r["group"] == group]
        comparison.append({
            "组别": group, "固定分母": 10, "已存槽位": len(rows),
            "模型完成": sum(r["status"] == "completed" for r in rows),
            "引用绑定通过": sum(r["draft"] is not None and r["binding_status"] == "source_bound_semantics_pending" for r in rows),
            "首请求已知token": sum(r["usage"]["total_tokens"] for r in rows if r["usage"]),
            "未运行或缺失": 10 - sum(r["status"] != "not_run" for r in rows),
        })
    st.dataframe(comparison, hide_index=True, use_container_width=True)
    st.caption("模型完成与引用绑定均不是内容正确率；缺失、失败、未核不会计为语义通过。")
    group = st.selectbox("查看对照组", GROUPS, key="mr11_multirule_group")
    rows = [r for r in value["records"] if r["group"] == group]
    if not rows:
        st.info("该组暂无保存的槽位。")
        return
    st.dataframe([{"槽位": r["slot_id"], "请求状态": r["status"], "绑定状态": r["binding_status"],
                   "来源": r["source_id"], "错误类型": r["error_type"] or "未记录"} for r in rows],
                 hide_index=True, use_container_width=True)
    slot = st.selectbox("查看本组草稿", [r["slot_id"] for r in rows], key="mr11_multirule_slot")
    row = next(r for r in rows if r["slot_id"] == slot)
    if row["draft"] is None:
        st.info("本槽没有可展示的绑定草稿，保留实际失败或未运行状态。")
    else:
        _render_draft(row["draft"])
    st.caption("助手语义核查与草稿状态分开记录；助手检查不是独立人工审核，不自动发布。")
    reviews = [r for r in value["semantic_review"] if r["slot_id"] == slot]
    if reviews:
        st.dataframe(reviews, hide_index=True, use_container_width=True)
    else:
        st.info("此槽尚无保存在本文件内的语义核查；仍为待核。")
