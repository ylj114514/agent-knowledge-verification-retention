"""Read-only public replay of bounded unknown-field revision; never publishes."""
from __future__ import annotations

import copy
import json
import math
from pathlib import Path

import streamlit as st

from enterprise_agent import workflow_reference_ui as reference
from enterprise_agent import workflow_rule_ui as old

PUBLIC = Path("artifacts/memory_research/mr-v11/20261129-bounded-unknown-v1/formation.public.json")
TOP = {"schema_version", "status", "slots_planned", "seeds_planned", "shared_checks_planned", "primary_requests_planned",
       "actual_model_requests", "known_tokens", "unknown_usage_requests", "estimated_known_cost_cny",
       "official_task_accuracy", "complete_agent_runs", "published_cards", "records", "shared_checks", "semantic_review"}
ROW = {"slot_id", "seed_id", "source_id", "group", "repeat", "status", "check", "revision",
       "final_request_id", "request_id", "draft", "binding_status", "error_type", "usage", "protected_fields"}
STAGE = {"request_id", "status", "validation_status", "error_type"}


def _validate(value):
    old._object(value, TOP)
    if (value["schema_version"] != "workflow-bounded-unknown-public-v1"
            or value["slots_planned"] != 76 or value["seeds_planned"] != 19
            or value["shared_checks_planned"] != 19 or value["primary_requests_planned"] != 95 or value["status"] not in {"completed", "partial"}
            or value["official_task_accuracy"] is not None
            or value["complete_agent_runs"] != 0 or value["published_cards"] != 0):
        raise ValueError("Incorrect study boundary")
    for key in ("actual_model_requests", "known_tokens", "unknown_usage_requests", "slots_planned", "seeds_planned", "shared_checks_planned", "complete_agent_runs", "published_cards"):
        old._count(value[key])
    cost = value["estimated_known_cost_cny"]
    if cost is not None and (type(cost) not in (int, float) or not math.isfinite(cost) or cost < 0):
        raise ValueError("Invalid cost")
    rows, seen = value["records"], set()
    if not isinstance(rows, list) or len(rows) > 76:
        raise ValueError("Unexpected slots")
    for row in rows:
        old._object(row, ROW)
        if (row["group"] not in {"FULL", "PATCH"} or row["source_id"] not in reference.SOURCES
                or type(row["repeat"]) is not int or row["repeat"] not in (1, 2)
                or row["slot_id"] != f"{row['seed_id']}-r{row['repeat']}-{row['group']}"
                or row["slot_id"] in seen):
            raise ValueError("Invalid slot identity")
        seen.add(row["slot_id"])
        for key in ("check", "revision"):
            old._object(row[key], STAGE)
        if row["request_id"] != row["final_request_id"] or row["request_id"] != row["revision"]["request_id"]:
            raise ValueError("Incorrect final request")
        if row["draft"] is not None:
            if row["check"]["validation_status"] != "source_bound_semantics_pending" or row["revision"]["status"] != "completed":
                raise ValueError("Draft requires completed source-bound chain")
            draft = copy.deepcopy(row["draft"])
            extra = draft.pop("protected_fields", None)
            protection = row["protected_fields"]
            old._object(protection, {"before_sha256", "after_sha256", "unchanged"})
            if type(protection["unchanged"]) is not bool or protection["unchanged"] != (protection["before_sha256"] == protection["after_sha256"]):
                raise ValueError("Invalid preservation record")
            if row["group"] == "PATCH" and (not protection["unchanged"] or extra != protection):
                raise ValueError("Patch changed protected fields")
            reference._draft(draft, row)
    if not isinstance(value["shared_checks"], list) or len(value["shared_checks"]) > 19:
        raise ValueError("Invalid shared checks")
    check_seeds = set()
    for shared in value["shared_checks"]:
        old._object(shared, {"seed_id", "source_id", "check", "candidate"})
        old._object(shared["check"], STAGE)
        if shared["seed_id"] in check_seeds or shared["source_id"] not in reference.SOURCES:
            raise ValueError("Invalid shared source or duplicate seed")
        check_seeds.add(shared["seed_id"])
        candidate = shared["candidate"]
        if candidate is None:
            continue
        old._object(candidate, {"schema_version", "formation_id", "items", "source_integrity", "semantic_status", "publication_authorized", "assessment_origin"})
        if (candidate["semantic_status"] != "pending" or candidate["publication_authorized"] is not False
                or candidate["assessment_origin"] != "model_proposal"
                or candidate["formation_id"] != "check-" + shared["seed_id"]):
            raise ValueError("A model proposal is not approval")
        if not isinstance(candidate["items"], list) or len(candidate["items"]) > 8:
            raise ValueError("Invalid check items")
        indexes = set()
        for item in candidate["items"]:
            old._object(item, {"index", "original_text", "assessment", "reason", "evidence", "semantic_status"})
            old._count(item["index"])
            if item["index"] in indexes or item["semantic_status"] != "pending":
                raise ValueError("Invalid check index or authority")
            indexes.add(item["index"])
            old._text(item["original_text"])
            old._text(item["reason"])
            if item["assessment"] not in {"supported_gap", "contradicted", "uncertain"}:
                raise ValueError("Invalid proposal status")
            if not isinstance(item["evidence"], list) or len(item["evidence"]) > 4:
                raise ValueError("Invalid check evidence")
            if item["evidence"]:
                old._clause({"text": item["reason"], "evidence": item["evidence"], "semantic_status": "pending"}, shared["source_id"])
    if not isinstance(value["semantic_review"], list):
        raise ValueError("Invalid separate review")
    for review in value["semantic_review"]:
        old._object(review, old._REVIEW_FIELDS)
        if review["slot_id"] not in seen or review["reviewer_kind"] != "development_assistant":
            raise ValueError("Review does not belong to this study")
    return value


def _read_public(root):
    root = Path(root).absolute()
    folder = root
    for candidate in (root, *root.parents):
        if candidate.is_symlink() or getattr(candidate, "is_junction", lambda: False)():
            raise ValueError("Linked workspace")
    for part in PUBLIC.parent.parts:
        folder /= part
        if folder.is_symlink() or getattr(folder, "is_junction", lambda: False)():
            raise ValueError("Linked public folder")
    for filename in ("formation-reviewed.public.json", PUBLIC.name):
        path = folder / filename
        if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
            raise ValueError("Linked public file")
        if not path.resolve().is_relative_to(root.resolve()):
            raise ValueError("Escaped public path")
        if not path.exists():
            continue
        if not path.is_file() or path.stat().st_size > 4 * 1024 * 1024:
            raise ValueError("Unbounded public file")
        with path.open("rb") as stream:
            raw = stream.read(4 * 1024 * 1024 + 1)
        if len(raw) > 4 * 1024 * 1024:
            raise ValueError("Unbounded public file")
        return _validate(json.loads(raw.decode("utf-8"), object_pairs_hook=old._unique_object))
    return None


def render_workflow_unknown_revision(root):
    st.subheader("只修改有问题的未知说明 · 范围受限修订")
    st.write("同一原文与共同检查意见 → FULL整份重新生成 / PATCH仅替换未知说明 → 检查修复、保留与费用。")
    st.caption("真实归档回放：5份公开指南、19份历史草稿、2组各重复2次，共76个最终槽。不是76道独立任务，也不是Agent任务准确率。")
    try:
        value = _read_public(root)
    except (OSError, ValueError, TypeError, KeyError, UnicodeError, RecursionError):
        st.error("本轮公开归档检查失败；不展示默认成功，不回退旧成绩。")
        return
    if value is None:
        st.info("尚无本轮实际结果；不生成预设成绩。")
        return
    columns = st.columns(3)
    columns[0].metric("实际模型请求", value["actual_model_requests"])
    columns[1].metric("已知token", value["known_tokens"])
    cost = value["estimated_known_cost_cny"]
    columns[2].metric("用量费用估算（元）", "未知" if cost is None else f"{cost:.6f}")
    st.caption(f"含共享检查和实际重试；未知用量请求{value['unknown_usage_requests']}次。估算不是账户账单；草稿未发布，未测跨任务采用。")
    rows = value["records"]
    st.dataframe([{"修订范围": group, "固定最终槽": 38,
        "返回且原文绑定": sum(r["draft"] is not None for r in rows if r["group"] == group),
        "其他字段原样保留": sum(bool(r["protected_fields"] and r["protected_fields"]["unchanged"]) for r in rows if r["group"] == group)}
        for group in ("FULL", "PATCH")], hide_index=True, width="stretch")
    st.caption("原样保留是程序观察，原稿本来存在的问题也会保留；不能代替语义正确性。")
    if not rows:
        return
    group = st.selectbox("修订范围", ("FULL", "PATCH"), key="unknown_group")
    selected = [r for r in rows if r["group"] == group]
    if not selected:
        st.info("该组尚未运行。")
        return
    slot = st.selectbox("真实修订记录", [r["slot_id"] for r in selected], key="unknown_slot")
    row = next(r for r in selected if r["slot_id"] == slot)
    st.dataframe([{"阶段": k, **row[k]} for k in ("check", "revision")], hide_index=True, width="stretch")
    shared = next((r for r in value["shared_checks"] if r["seed_id"] == row["seed_id"]), None)
    if shared and shared["candidate"]:
        items = shared["candidate"]["items"]
        with st.expander("修改前未知说明与共同核查建议", expanded=True):
            st.caption("以下为真实模型检查建议，可能出错，不是评分标签或审核结论。两组收到同一份检查文本。")
            st.dataframe([{"原索引": i["index"], "修改前": i["original_text"], "模型建议": i["assessment"], "建议理由": i["reason"]}
                          for i in items], hide_index=True, width="stretch")
            for item in items:
                for evidence in item["evidence"]:
                    st.caption(f"原索引{item['index']} · {evidence['trajectory_id']} · state {evidence['state_index']} · 字符{evidence['char_start']}—{evidence['char_end']}")
                    st.code(evidence["quote"], language=None)
    if row["draft"] is not None:
        reference._render_draft(row["draft"])
    else:
        st.info("未形成有效最终草稿；失败仍计入固定分母。")
    reviews = [r for r in value["semantic_review"] if r["slot_id"] == slot]
    st.caption("助手依据原文的语义检查，与模型共检建议、工程绑定和独立人审分别记录。")
    if reviews:
        st.dataframe(reviews, hide_index=True, width="stretch")
    else:
        st.info("此槽尚未完成助手语义核查。")
