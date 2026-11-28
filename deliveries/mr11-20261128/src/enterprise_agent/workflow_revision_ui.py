"""Bounded, read-only replay of source-grounded revision; never publishes drafts."""

from __future__ import annotations

import json
import math
from pathlib import Path

import streamlit as st

from enterprise_agent import workflow_reference_ui as reference
from enterprise_agent import workflow_rule_ui as old

PUBLIC = Path("artifacts/memory_research/mr-v11/20261128-source-revision-v1/formation.public.json")
GROUPS = ("DIRECT", "CRITIQUE")
MAX_BYTES = 2 * 1024 * 1024
_STAGE_FIELDS = {"request_id", "status", "validation_status", "error_type"}
_RECORD_FIELDS = old._RECORD_FIELDS | {"group", "repeat", "stage1", "stage2", "final_request_id"}


def _read_public(root):
    workspace = Path(root).absolute()
    folder = workspace
    paths = [workspace, *workspace.parents]
    for part in PUBLIC.parent.parts:
        folder /= part
        paths.append(folder)
    for path in paths:
        if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
            raise ValueError("Linked public artifact")
    for name in ("formation-reviewed.public.json", PUBLIC.name):
        target = folder / name
        if target.is_symlink() or getattr(target, "is_junction", lambda: False)():
            raise ValueError("Linked public artifact")
        if not target.resolve().is_relative_to(workspace.resolve()):
            raise ValueError("Public artifact escapes workspace")
        if not target.exists():
            continue
        if not target.is_file() or target.stat().st_size > MAX_BYTES:
            raise ValueError("Unbounded public artifact")
        with target.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("Unbounded public artifact")
        return _validate_public(json.loads(raw.decode("utf-8"), object_pairs_hook=old._unique_object))
    return None


def _stage(value):
    old._object(value, _STAGE_FIELDS)
    for key in ("status", "validation_status"):
        old._text(value[key])
    for key in ("request_id", "error_type"):
        if value[key] is not None:
            old._text(value[key])
    if value["status"] == "completed" and value["request_id"] is None:
        raise ValueError("Completed stage requires a request")


def _validate_public(value):
    old._object(value, old._TOP_FIELDS | {"complete_agent_runs"})
    if (value["schema_version"] != "workflow-source-revision-public-v1"
            or value["status"] not in {"completed", "partial"}
            or type(value["slots_planned"]) is not int or value["slots_planned"] != 20
            or value["official_task_accuracy"] is not None
            or type(value["complete_agent_runs"]) is not int or value["complete_agent_runs"] != 0
            or type(value["published_cards"]) is not int or value["published_cards"] != 0):
        raise ValueError("Unexpected revision experiment boundary")
    for key in ("known_tokens", "actual_model_requests", "unknown_usage_requests"):
        old._count(value[key])
    if value["unknown_usage_requests"] > value["actual_model_requests"]:
        raise ValueError("Usage coverage exceeds requests")
    cost = value["estimated_known_cost_cny"]
    if cost is not None and (type(cost) not in (int, float) or not math.isfinite(cost) or cost < 0):
        raise ValueError("Invalid known cost")
    records = value["records"]
    if not isinstance(records, list) or len(records) > 20:
        raise ValueError("Invalid revision slots")
    seen = set()
    for row in records:
        old._object(row, _RECORD_FIELDS)
        if (row["group"] not in GROUPS or row["source_id"] not in reference.SOURCES
                or type(row["repeat"]) is not int or row["repeat"] not in (1, 2)
                or row["slot_id"] != f"r{row['repeat']}-{row['source_id']}-{row['group']}"
                or row["slot_id"] in seen):
            raise ValueError("Unexpected or duplicate revision slot")
        seen.add(row["slot_id"])
        for key in ("status", "binding_status"):
            old._text(row[key])
        for key in ("error_type", "request_id", "final_request_id"):
            if row[key] is not None:
                old._text(row[key])
        for number, key in ((1, "stage1"), (2, "stage2")):
            _stage(row[key])
            if row[key]["request_id"] not in (None, row["slot_id"] + f"-s{number}"):
                raise ValueError("Stage request does not belong to slot")
        if (row["stage2"]["request_id"] is not None
                and (row["stage1"]["status"] != "completed"
                     or row["stage1"]["validation_status"] != "source_bound_semantics_pending")):
            raise ValueError("Stage two requires a bound primary intermediate")
        if row["request_id"] != row["final_request_id"] or row["final_request_id"] != row["stage2"]["request_id"]:
            raise ValueError("Final request does not match stage two")
        if row["status"] == "completed" and row["stage2"]["status"] != "completed":
            raise ValueError("Final completion has no completed stage two")
        if row["usage"] is not None:
            old._object(row["usage"], {"prompt_tokens", "completion_tokens", "total_tokens"})
            for count in row["usage"].values():
                old._count(count)
        if row["draft"] is not None:
            if row["final_request_id"] is None:
                raise ValueError("Draft requires a final request")
            reference._draft(row["draft"], {**row, "slot_id": row["final_request_id"]})
    if not isinstance(value["semantic_review"], list):
        raise ValueError("Invalid semantic review list")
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


def render_workflow_source_revision(root):
    st.subheader("依据原文修订经验 · MR11 双步骤对照")
    st.write("DIRECT：直接修订两次；CRITIQUE：先依据原文批评，再修订。两组从昨天同一份固定 REF 草稿开始。")
    st.caption("2026-11-28：5份公开指南 × 2组 × 2次重复＝20个最终槽，每槽计划2次请求；仍是5个独立来源。")
    st.caption("这是候选形成的开发回归，不是官方任务正确率或完整 Agent 实验；草稿未获发布授权。")
    st.caption("只读本轮公开归档；优先核查导出，损坏时不回退。打开页面不调用模型、不读取运行库、不发布知识。")
    try:
        value = _read_public(root)
    except (OSError, UnicodeError, ValueError, TypeError, RecursionError, RuntimeError):
        st.error("本轮记录未通过路径、大小或字段检查，结果不可用；没有以旧轮次替代。")
        return
    if value is None:
        st.info("尚未运行或尚未保存本轮结果；不展示预设成功。")
        return
    st.caption("归档状态：" + value["status"])
    columns = st.columns(3)
    for column, label, key in zip(columns, ("实际模型请求（含两步与重试）", "已知 token", "用量未知请求"),
                                  ("actual_model_requests", "known_tokens", "unknown_usage_requests")):
        column.metric(label, value[key])
    cost = value["estimated_known_cost_cny"]
    st.metric("全部已知部分费用估算（元）", "未知" if cost is None else f"{cost:.6f}")
    st.caption("费用含两步及实际重试；未知不计零，估算不是账户账单。主链固定分母不因失败或诊断重试改变。")
    comparison = []
    for group in GROUPS:
        rows = [r for r in value["records"] if r["group"] == group]
        comparison.append({
            "组别": group, "最终槽固定分母": 10, "已存槽": len(rows),
            "第一步模型完成": sum(r["stage1"]["status"] == "completed" for r in rows),
            "第二步模型完成": sum(r["stage2"]["status"] == "completed" for r in rows),
            "最终原文绑定": sum(r["draft"] is not None and r["binding_status"] == "source_bound_semantics_pending" for r in rows),
            "第二步未执行或缺失": 10 - sum(r["stage2"]["request_id"] is not None for r in rows),
            "仅第二步主请求已知token": sum(r["usage"]["total_tokens"] for r in rows if r["usage"]),
        })
    st.dataframe(comparison, hide_index=True, width="stretch")
    st.caption("返回、批评格式有效、引用绑定均不证明语义正确。下表 token 仅第二步；不能用它替代完整修订成本。")
    group = st.selectbox("查看修订组", GROUPS, key="mr11_revision_group")
    rows = [r for r in value["records"] if r["group"] == group]
    if not rows:
        st.info("该组尚无记录；缺失槽保留在固定分母内。")
        return
    st.dataframe([{"槽位": r["slot_id"], "主链状态": r["status"], "绑定状态": r["binding_status"],
                   "错误类型": r["error_type"] or "未记录"} for r in rows], hide_index=True, width="stretch")
    slot = st.selectbox("查看修订槽", [r["slot_id"] for r in rows], key="mr11_revision_slot")
    row = next(r for r in rows if r["slot_id"] == slot)
    st.dataframe([{"步骤": name, **row[key]} for name, key in (("第一步", "stage1"), ("第二步", "stage2"))],
                 hide_index=True, width="stretch")
    st.caption("展示实际主请求状态；失败后的诊断重试不替换主链，也不自动继续第二步。")
    if row["draft"] is None:
        st.info("没有可展示的最终绑定草稿；保留失败、拒绝或未运行状态。")
    else:
        reference._render_draft(row["draft"])
    reviews = [r for r in value["semantic_review"] if r["slot_id"] == slot]
    st.caption("开发助手语义核查单独记录，不是模型批评、独立人工审核或发布许可。")
    if reviews:
        st.dataframe(reviews, hide_index=True, width="stretch")
    else:
        st.info("此槽尚无已保存语义核查，不能作为正确内容或正式知识。")
