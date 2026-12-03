"""Read-only engineering receipts for workflow import, never a publish surface."""
from __future__ import annotations

import re
from pathlib import Path

import streamlit as st

from enterprise_agent.workflow_factored_ui import _read_json

PUBLIC = Path("artifacts/memory_research/mr-v11/20261202-draft-intake-v1/intake.public.json")
TOP = {"schema_version", "status", "kind", "model_requests", "published_cards",
       "official_task_accuracy", "database_scope", "records"}
ROW = {"slot_id", "knowledge_id", "version", "status", "import_status",
       "restarted_read_status", "formal_search_status", "publish_status", "reason_codes"}
IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,180}\Z")
REASON = re.compile(r"[a-z][a-z0-9_.-]{0,99}\Z")
STAGES = {
    "import_status": {"imported", "deduplicated", "rejected", "not_run"},
    "restarted_read_status": {"same_draft", "not_run", "failed"},
    "formal_search_status": {"excluded", "not_run", "failed"},
    "publish_status": {"blocked", "not_run", "failed"},
}
LABELS = {"imported": "首次保存草稿", "deduplicated": "幂等返回原草稿",
          "rejected": "导入拒绝", "not_run": "未执行", "same_draft": "重启后读到同版草稿",
          "excluded": "正式检索已排除", "blocked": "程序阻止发布", "failed": "检查失败"}


def _validate(value):
    if not isinstance(value, dict) or set(value) != TOP:
        raise ValueError("Unexpected intake receipt fields")
    fixed = {"schema_version": "workflow-draft-intake-public-v1", "kind": "engineering_demo",
             "model_requests": 0, "published_cards": 0, "database_scope": "isolated_snapshot"}
    if any(type(value[k]) is not type(v) or value[k] != v for k, v in fixed.items()):
        raise ValueError("Invalid engineering boundary")
    if value["status"] not in {"partial", "completed"} or value["official_task_accuracy"] is not None:
        raise ValueError("No task accuracy established by intake")
    records = value["records"]
    if not isinstance(records, list) or len(records) > 40:
        raise ValueError("Invalid receipt count")
    for row in records:
        if not isinstance(row, dict) or set(row) != ROW:
            raise ValueError("Unexpected row fields")
        if not isinstance(row["slot_id"], str) or not IDENTIFIER.fullmatch(row["slot_id"]):
            raise ValueError("Invalid slot identifier")
        if any(row[k] not in allowed for k, allowed in STAGES.items()):
            raise ValueError("Unknown check result")
        reasons = row["reason_codes"]
        if (not isinstance(reasons, list) or len(reasons) > 16
                or any(not isinstance(code, str) or not REASON.fullmatch(code) for code in reasons)):
            raise ValueError("Invalid non-content reason code")
        saved = row["import_status"] in {"imported", "deduplicated"}
        if saved:
            if (not isinstance(row["knowledge_id"], str)
                    or not IDENTIFIER.fullmatch(row["knowledge_id"])
                    or type(row["version"]) is not int or row["version"] < 1 or row["status"] != "draft"):
                raise ValueError("Imported content must remain an unpublished draft")
        elif any(row[k] is not None for k in ("knowledge_id", "version", "status")):
            raise ValueError("Rejected or unrun import cannot have a stored card")
        elif any(row[k] != "not_run" for k in ("restarted_read_status", "formal_search_status", "publish_status")):
            raise ValueError("Cannot report checks on an absent draft")
        if value["status"] == "completed" and "not_run" in (row[k] for k in STAGES):
            if saved or row["import_status"] == "not_run":
                raise ValueError("Completed receipt contains unfinished stages")
    if value["status"] == "completed" and not records:
        raise ValueError("No completed demonstration without records")
    return value


def _read_public(root):
    value = _read_json(root, PUBLIC, missing=True)
    return None if value is None else _validate(value)


def _commands():
    return '''# 在项目根目录显式运行；页面不会自动执行。
.\\.venv\\Scripts\\python.exe scripts\\demo_workflow_draft_intake.py --root . --run-engineering-demo

# 脚本固定使用本轮独立SQLite快照，不写生产知识库。
# 已有结果受覆盖保护；不要删除旧结果强行重跑。
# 查看真实操作回执（不是完整草稿正文）：
Get-Content -LiteralPath 'artifacts\\memory_research\\mr-v11\\20261202-draft-intake-v1\\intake.public.json'
'''


def render_workflow_draft_intake(root):
    st.subheader("候选经验进入持久草稿 · 隔离工程演示")
    st.write("已有真实候选 → 校验来源与权限 → 写入现有KnowledgeStore草稿 → 新进程读取 → 检查正式检索是否排除")
    st.caption("这是持久化与状态边界检查。页面只回放公开操作回执，不连接数据库、不调用模型、不保存或发布卡片。")
    try:
        value = _read_public(root)
    except (OSError, UnicodeError, ValueError, TypeError):
        st.warning("工程回执读取或格式核验失败；未生成成功记录，原草稿和数据库未修改。")
        return
    if value is None:
        st.info("本轮工程演示尚未运行，暂没有草稿导入、重启读取或检索排除结果。")
    else:
        rows = value["records"]
        saved = [r for r in rows if r["import_status"] in {"imported", "deduplicated"}]
        cards = {(r["knowledge_id"], r["version"]) for r in saved}
        verified = sum(all(r[k] == desired for k, desired in (
            ("restarted_read_status", "same_draft"), ("formal_search_status", "excluded"),
            ("publish_status", "blocked"))) for r in saved)
        columns = st.columns(4)
        columns[0].metric("不同草稿版本", len(cards))
        columns[1].metric("读回、隔离与阻断均通过", f"{verified} / {len(rows)}")
        columns[2].metric("本轮模型请求", value["model_requests"])
        columns[3].metric("本轮发布卡片", value["published_cards"])
        st.caption("重复导入不增加不同草稿数；未执行和失败不计通过。工程检查通过不等于经验正确或Agent准确率提高。")
        st.write("归档状态：" + ("已完成记录" if value["status"] == "completed" else "部分完成，未执行项保留"))
        if rows:
            st.dataframe([{"候选槽": r["slot_id"], "知识ID": r["knowledge_id"] or "—",
                "版本": str(r["version"]) if r["version"] is not None else "—",
                "卡片状态": "草稿" if r["status"] == "draft" else "未保存",
                "导入": LABELS[r["import_status"]], "新进程读取": LABELS[r["restarted_read_status"]],
                "正式检索": LABELS[r["formal_search_status"]], "发布保护": LABELS[r["publish_status"]],
                "程序原因码": "；".join(r["reason_codes"]) or "—"} for r in rows],
                hide_index=True, width="stretch")
        st.info("目前只演示候选持久化；内容仍待核，导入不是审批。正式检索应排除草稿，实际结果以上表为准。")
    with st.expander("显式CLI操作示例 · 页面不会执行", expanded=False):
        st.write("工程演示复用已有真实候选、现有用户与来源权限，显式创建独立快照并用新进程读回。实际导入API仍需actor_id、readable_ids与db_path；不能省略后者误写生产库。")
        st.code(_commands(), language="powershell")
