"""Read-only formation archive; quote binding is not semantic or task validation."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

import streamlit as st

_DIRECTORIES = {
    "v2": Path("artifacts/memory_research/mr-v11/20261118-formation-v2"),
    "v3": Path("artifacts/memory_research/mr-v11/20261118-formation-v3"),
    "20261119-WITH_EXAMPLE": Path("artifacts/memory_research/mr-v11/20261119-template-ablation-v1/groups/WITH_EXAMPLE"),
    "20261119-NO_EXAMPLE": Path("artifacts/memory_research/mr-v11/20261119-template-ablation-v1/groups/NO_EXAMPLE"),
}
_FILENAMES = ("formation-reviewed.public.json", "formation.public.json")
_MAX_BYTES = 256 * 1024
_TOP_FIELDS = {"schema_version", "status", "slots_planned", "records", "known_tokens",
               "actual_model_requests", "unknown_usage_requests", "estimated_known_cost_cny",
               "official_task_accuracy", "published_cards", "semantic_review"}
_RECORD_FIELDS = {"slot_id", "source_id", "status", "binding_status", "draft", "error_type",
                  "usage", "request_id"}
_DRAFT_FIELDS = {"schema_version", "formation_id", "status", "publication_authorized",
                 "source_integrity", "semantic_status", "applicability", "task_effect",
                 "object", "condition", "action", "exceptions", "not_established",
                 "method_steps", "draft_id"}
_EVIDENCE_FIELDS = {"trajectory_id", "state_index", "field", "char_start", "char_end",
                    "source_hash", "source_version", "quote"}
_REVIEW_FIELDS = {"slot_id", "reviewer_kind", "status", "findings", "scope"}


def _object(value, fields):
    if not isinstance(value, dict) or set(value) != fields:
        raise ValueError("Unexpected public fields")


def _text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected nonempty public text")


def _count(value):
    if type(value) is not int or value < 0:
        raise ValueError("Expected nonnegative integer")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate public field")
        result[key] = value
    return result


def _read_public(root, version="v2"):
    if version not in _DIRECTORIES:
        raise ValueError("Unregistered formation version")
    workspace = Path(root).absolute()
    for candidate in (workspace, *workspace.parents):
        if candidate.is_symlink() or getattr(candidate, "is_junction", lambda: False)():
            raise ValueError("Linked workspace")
    workspace = workspace.resolve()
    target = workspace
    for part in _DIRECTORIES[version].parts:
        target /= part
        if target.is_symlink() or getattr(target, "is_junction", lambda: False)():
            raise ValueError("Linked public artifact")
    if not target.resolve().is_relative_to(workspace):
        raise ValueError("Public artifact escapes workspace")
    for filename in _FILENAMES:
        candidate = target / filename
        if candidate.is_symlink() or getattr(candidate, "is_junction", lambda: False)():
            raise ValueError("Linked public artifact")
        if not candidate.resolve().is_relative_to(workspace):
            raise ValueError("Public artifact escapes workspace")
        if not candidate.exists():
            continue
        if not candidate.is_file() or candidate.stat().st_size > _MAX_BYTES:
            raise ValueError("Public artifact is not a bounded file")
        with candidate.open("rb") as source:
            raw = source.read(_MAX_BYTES + 1)
        if len(raw) > _MAX_BYTES:
            raise ValueError("Public artifact exceeds size limit")
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
        if value is None:
            raise ValueError("Null public archive")
        return value
    return None


def _clause(value, source_id):
    _object(value, {"text", "evidence", "semantic_status"})
    _text(value["text"])
    if value["semantic_status"] != "pending":
        raise ValueError("Draft clause must remain semantically pending")
    if not isinstance(value["evidence"], list) or not 1 <= len(value["evidence"]) <= 4:
        raise ValueError("Expected bounded quote list")
    for evidence in value["evidence"]:
        _object(evidence, _EVIDENCE_FIELDS)
        for key in ("trajectory_id", "field", "source_hash", "source_version", "quote"):
            _text(evidence[key])
        if evidence["field"] not in {"url", "accessibility_tree"} or evidence["trajectory_id"] != source_id:
            raise ValueError("Quote field or source does not belong to this formation slot")
        for key in ("state_index", "char_start", "char_end"):
            _count(evidence[key])
        if (not re.fullmatch(r"[0-9a-f]{64}", evidence["source_hash"])
                or evidence["char_end"] - evidence["char_start"] != len(evidence["quote"])):
            raise ValueError("Invalid quote locator")


def _draft(value, slot_id, source_id):
    _object(value, _DRAFT_FIELDS)
    expected = {"schema_version": "workflow-rule-draft-v1", "status": "draft",
                "source_integrity": "verified", "semantic_status": "pending",
                "applicability": "not_evaluated", "task_effect": "not_evaluated"}
    if any(value[key] != item for key, item in expected.items()) or value["publication_authorized"] is not False:
        raise ValueError("Unexpected draft authority or evaluation state")
    for key in ("draft_id", "formation_id"):
        _text(value[key])
    if value["formation_id"] != slot_id:
        raise ValueError("Draft does not belong to this formation slot")
    _clause(value["object"], source_id)
    _clause(value["action"], source_id)
    if value["condition"] is not None:
        _clause(value["condition"], source_id)
    if not isinstance(value["exceptions"], list) or len(value["exceptions"]) > 8:
        raise ValueError("Invalid exceptions")
    for clause in value["exceptions"]:
        _clause(clause, source_id)
    for key in ("not_established", "method_steps"):
        if not isinstance(value[key], list) or len(value[key]) > 8:
            raise ValueError("Invalid draft text list")
        for item in value[key]:
            _text(item)
    if not value["method_steps"]:
        raise ValueError("Missing proposed method")


def _validate_public(value):
    _object(value, _TOP_FIELDS)
    if (value["schema_version"] != "workflow-rule-formation-public-v1"
            or value["status"] not in {"completed", "partial"}
            or type(value["slots_planned"]) is not int or value["slots_planned"] != 4
            or value["official_task_accuracy"] is not None
            or type(value["published_cards"]) is not int or value["published_cards"] != 0):
        raise ValueError("Unexpected formation boundary")
    for key in ("known_tokens", "actual_model_requests", "unknown_usage_requests"):
        _count(value[key])
    if value["unknown_usage_requests"] > value["actual_model_requests"]:
        raise ValueError("Usage counts disagree")
    cost = value["estimated_known_cost_cny"]
    if cost is not None and (type(cost) not in (int, float) or not math.isfinite(cost) or cost < 0):
        raise ValueError("Invalid known cost")
    records = value["records"]
    if not isinstance(records, list) or len(records) > 4:
        raise ValueError("Invalid formation slots")
    seen = set()
    for row in records:
        _object(row, _RECORD_FIELDS)
        for key in ("slot_id", "source_id", "status", "binding_status"):
            _text(row[key])
        if row["slot_id"] in seen:
            raise ValueError("Duplicate formation slot")
        seen.add(row["slot_id"])
        for key in ("error_type", "request_id"):
            if row[key] is not None:
                _text(row[key])
        if row["usage"] is not None:
            _object(row["usage"], {"prompt_tokens", "completion_tokens", "total_tokens"})
            for count in row["usage"].values():
                _count(count)
        if row["draft"] is not None:
            _draft(row["draft"], row["slot_id"], row["source_id"])
    if not isinstance(value["semantic_review"], list):
        raise ValueError("Invalid semantic review")
    for review in value["semantic_review"]:
        _object(review, _REVIEW_FIELDS)
        if (review["slot_id"] not in seen or review["reviewer_kind"] != "development_assistant"
                or review["status"] not in {"supported_with_limits", "needs_revision", "not_assessed"}):
            raise ValueError("Unexpected semantic review state")
        for key in ("findings", "scope"):
            _text(review[key])
    return value


def _render_draft(draft):
    st.caption("草稿语义状态：pending（待审）；适用性与任务效果均未评估，未获发布授权。")
    clauses = [("对象", draft["object"]), ("动作", draft["action"])]
    if draft["condition"] is not None:
        clauses.append(("条件", draft["condition"]))
    else:
        st.info("未形成有引用支持的条件；不代表无条件适用。")
    clauses.extend((f"例外 {index}", clause) for index, clause in enumerate(draft["exceptions"], 1))
    st.dataframe([{"内容": label, "候选句子": clause["text"], "语义状态": "pending（待审）"}
                  for label, clause in clauses], hide_index=True, use_container_width=True)
    if not draft["exceptions"]:
        st.caption("未形成例外条目；不代表不存在例外。")
    st.markdown("**候选方法步骤**")
    st.text("\n".join(f"{index}. {text}" for index, text in enumerate(draft["method_steps"], 1)))
    st.markdown("**尚未建立的内容**")
    st.text("\n".join(draft["not_established"]) or "未记录；不代表其余内容均已建立。")
    with st.expander("来源原文与位置（仅已保存的引用片段）", expanded=False):
        seen = set()
        for label, clause in clauses:
            for evidence in clause["evidence"]:
                identity = json.dumps(evidence, ensure_ascii=False, sort_keys=True)
                if identity in seen:
                    continue
                seen.add(identity)
                st.caption(label + "的原文引用")
                st.text(evidence["quote"])
                st.json({key: item for key, item in evidence.items() if key != "quote"})
        st.caption("本页读取保存的绑定记录，不重新打开来源；字符串与位置匹配不证明语义正确。")


def render_workflow_rule_formation(root):
    """Display registered archive versions without models, databases, or runtime reads."""
    st.subheader("条件经验形成 · MR11")
    st.write("模型形成≠发布≠效果验证。这里只展示 4 个形成槽的保存记录与来源绑定。")
    st.caption("G0–G3：未运行。官方任务正确率：未评估；已发布卡片：0。")
    st.caption("20261119 两组是同日配对：保留示例 / 移除示例；v2、v3仅为历史记录。各组独立来源均为2份。")
    selected_version = st.selectbox("形成版本", list(_DIRECTORIES), key="mr11_formation_version")
    versions, failures = {}, set()
    for version in _DIRECTORIES:
        try:
            value = _read_public(root, version)
            versions[version] = None if value is None else _validate_public(value)
        except (OSError, UnicodeError, ValueError, TypeError, RecursionError, RuntimeError):
            versions[version] = None
            failures.add(version)
            st.error(version + " 形成记录无法读取或未通过路径、大小与字段检查；结果不可用。"
                     "已存在的核查导出不会回退为原文件。")
    if any(value is not None for value in versions.values()):
        comparison = []
        for version, archive in versions.items():
            unavailable = "不可用" if version in failures else "未运行"
            cost = archive["estimated_known_cost_cny"] if archive is not None else None
            comparison.append({
                "版本": version,
                "模型返回数": str(sum(row["status"] == "completed" for row in archive["records"]))
                if archive is not None else unavailable,
                "来源绑定数": str(sum(row["binding_status"] == "source_bound_semantics_pending"
                                     and row["draft"] is not None for row in archive["records"]))
                if archive is not None else unavailable,
                "已知 token": str(archive["known_tokens"]) if archive is not None else unavailable,
                "仅已知部分费用估算（元）": f"{cost:.6f}" if cost is not None else
                ("未知" if archive is not None else unavailable),
            })
        st.dataframe(comparison, hide_index=True, use_container_width=True)
    st.caption("形成对比不是任务正确率：模型返回只计 completed，来源绑定只计带绑定草稿的"
               " source_bound_semantics_pending。每版 4 个形成槽；未知用量未计入已知部分费用。")
    st.caption("各版本优先读取 formation-reviewed.public.json；仅当该文件不存在时，"
               "读取 formation.public.json。助手检查与草稿状态分开保留。")
    value = versions[selected_version]
    if selected_version in failures:
        return
    if value is None:
        st.info("尚未运行：所选版本未找到已保存的条件经验形成记录。")
        return
    st.caption("归档状态：" + value["status"] + "；记录状态按保存值展示，未知或错误状态不视为成功。")
    columns = st.columns(4)
    for column, label, number in zip(columns, ("计划形成槽", "实际模型请求", "已知 token", "用量未知请求"),
                                     (4, value["actual_model_requests"], value["known_tokens"],
                                      value["unknown_usage_requests"])):
        column.metric(label, number)
    cost = value["estimated_known_cost_cny"]
    st.metric("仅已知部分费用估算（元）", "未知" if cost is None else f"{cost:.6f}")
    st.caption("已知部分费用不是完整账单；未知用量未计为 0。请求、quote 绑定均不等于任务正确率。")
    rows = value["records"]
    if rows:
        st.dataframe([{"槽位": row["slot_id"], "来源": row["source_id"], "请求状态（原值）": row["status"],
                       "quote 绑定状态（原值）": row["binding_status"], "草稿": "有" if row["draft"] else "无",
                       "错误类型": row["error_type"] or "未记录", "请求标识": row["request_id"] or "未记录",
                       "本槽 token": row["usage"]["total_tokens"] if row["usage"] else None}
                      for row in rows], hide_index=True, use_container_width=True)
        selected = st.selectbox("查看形成槽", [row["slot_id"] for row in rows], key="mr11_formation_slot")
        row = next(row for row in rows if row["slot_id"] == selected)
        if row["draft"] is None:
            st.info("此槽没有可展示的绑定草稿；请查看原始请求及绑定状态。")
        else:
            _render_draft(row["draft"])
    else:
        st.info("尚无槽位记录；未保存的形成槽不计为成功。")
    st.markdown("**助手语义检查（独立记录）**")
    st.caption("development_assistant 为开发助手检查，不是独立人工验证；不改变草稿 pending 状态。")
    if value["semantic_review"]:
        st.dataframe(value["semantic_review"], hide_index=True, use_container_width=True)
    else:
        st.info("尚无已保存的助手语义检查。")
