"""Everyday navigation and observations; no publication or model calls on load."""

from __future__ import annotations

import json
import hashlib
import re
import sqlite3
from collections import Counter
from pathlib import Path

import streamlit as st

_SMOKE_VERSION = "ki-v1-engineering-smoke"


def _contained_file(root, candidate):
    """Reject traversal and linked directories/files before reading public JSON."""
    root, candidate = Path(root).resolve(), Path(candidate)
    resolved = candidate.resolve()
    if not resolved.is_relative_to(root):
        raise ValueError("Public result escapes its directory")
    relative = candidate.relative_to(root)
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink() or (hasattr(current, "is_junction") and current.is_junction()):
            raise ValueError("Linked public result is not accepted")
    if not candidate.is_file() or candidate.stat().st_size > 32_000_000:
        raise ValueError("Public result missing or too large")
    return candidate


def list_smoke_batches(root, version="ki-v1"):
    """Return only local UTC batch names, newest first, without reading cases."""
    root = Path(root).resolve()
    if version not in {"ki-v1", "ki-v2"}:
        raise ValueError("Unknown integration version")
    base = root / "artifacts/kb_integration" / version / "live"
    if not base.exists():
        return []
    # Check directory ancestry even before opening the result manifest.
    probe = base
    while probe != root:
        if probe.is_symlink() or (hasattr(probe, "is_junction") and probe.is_junction()):
            raise ValueError("Linked live-results directory is not accepted")
        probe = probe.parent
    return sorted((item.name for item in base.iterdir()
                   if re.fullmatch(r"\d{8}T\d{12}Z", item.name) and item.is_dir()), reverse=True)


def load_smoke_batch(root, batch, version="ki-v1"):
    """Read an explicitly selected known batch with the same provenance guards."""
    if not isinstance(batch, str) or not re.fullmatch(r"\d{8}T\d{12}Z", batch):
        raise ValueError("Only a UTC smoke batch name is accepted")
    root = Path(root).resolve()
    if batch not in list_smoke_batches(root, version):
        raise ValueError("Unknown smoke batch")
    selected = root / "artifacts/kb_integration" / version / "live" / batch
    if selected.is_symlink() or (hasattr(selected, "is_junction") and selected.is_junction()):
        raise ValueError("Linked smoke directory is not accepted")
    manifest_path = selected / "summary.public.json"
    if not manifest_path.exists():
        return {"status": "incomplete", "directory": selected.name, "cases": []}
    summary = json.loads(_contained_file(root, manifest_path).read_text(encoding="utf-8"))
    if summary.get("protocol") != version + "-engineering-smoke" or not isinstance(summary.get("files"), list):
        raise ValueError("Unknown smoke summary protocol")
    cases, drafts, seen = [], None, set()
    for entry in summary["files"]:
        name = entry.get("path") if isinstance(entry, dict) else None
        if (not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+\.json", name)
                or name in seen or ".." in name):
            raise ValueError("Invalid or duplicate public result name")
        seen.add(name)
        path = _contained_file(root, selected / name)
        if path.parent != selected:
            raise ValueError("Smoke files must remain in their own run directory")
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != entry.get("sha256"):
            raise ValueError("Public result checksum mismatch")
        if re.fullmatch(r"[A-Za-z0-9_-]+-[VK]\.json", name):
            case = json.loads(raw)
            if not isinstance(case.get("result"), dict) or not isinstance(case.get("input"), dict):
                raise ValueError("Invalid smoke case")
            cases.append({"file": name, **case})
        elif name == "drafts-and-receipts.public.json":
            drafts = json.loads(raw)
    if len(cases) != len(summary.get("per_run", [])):
        raise ValueError("Smoke manifest and case count disagree")
    return {"status": "ready", "directory": selected.name, "summary": summary,
            "cases": cases, "drafts": drafts}


def load_latest_smoke(root):
    """Latest stays latest even if incomplete or invalid; never success fallback.

    Checksums prove file consistency only, not method or prediction correctness.
    The optional UI batch selection uses load_smoke_batch, not arbitrary paths.
    """
    batches = list_smoke_batches(root)
    if not batches:
        return {"status": "not_run", "cases": []}
    return load_smoke_batch(root, batches[0])


def display_smoke_replay(root):
    with st.expander("本轮真实接口工程核查与候选记录", expanded=False):
        st.caption("真实接口工程核查，非官方基准分数；隔离库中草稿待审核，未写入主知识库。记录是否为真实调用以原始 mode 为准。")
        version = st.selectbox("工程结果版本", ["ki-v1", "ki-v2"], key="integration_smoke_version")
        try:
            batches = list_smoke_batches(root, version)
        except (ValueError, OSError, TypeError, AttributeError):
            st.warning("工程批次目录未通过读取或范围检查。")
            return
        if not batches:
            st.info("本轮工程核查尚未运行。")
            return
        selected = st.selectbox("选择本轮工程批次", batches, index=0,
                                format_func=lambda value: ("最新批次 · " if value == batches[0] else "历史批次 · ") + value,
                                key="integration_smoke_batch")
        st.caption("默认展示最新批次；失败与未完成记录原样保留。查看早先批次需要明确选择，不会自动以旧成功结果替代。")
        try:
            replay = load_smoke_batch(root, selected, version)
        except (ValueError, OSError, TypeError, AttributeError):
            st.warning("所选工程记录未通过读取或完整性检查；没有回退到旧成功记录或生成成绩。")
            return
        if replay["status"] != "ready":
            st.info("本轮工程核查尚未运行。" if replay["status"] == "not_run"
                    else "所选运行尚未形成完整汇总，保留为未完成；不展示为通过。")
            return
        st.caption("保存批次：" + replay["directory"])
        summary, cases = replay["summary"], replay["cases"]
        real_count = sum(case["result"].get("mode") == "live_agent" for case in cases)
        completed = sum(case["result"].get("status") == "completed" for case in cases)
        columns = st.columns(3)
        columns[0].metric("实际记录 / 其中实时接口", f"{len(cases)} / {real_count}")
        columns[1].metric("执行 completed", completed)
        columns[2].metric("标准答案准确率", "未评分")
        st.caption("completed 只代表执行完成。下方核验状态来自实际报告，不把原文检查状态直接当作公开基准得分。")
        if real_count != len(cases):
            st.warning("这些记录含契约测试或工具演示，只作为界面与机制检查，不能当作真实接口成绩。")
        rows = []
        for case in cases:
            result = case["result"]
            report = result.get("report") or {}
            knowledge = result.get("knowledge") or {}
            delivery = knowledge.get("delivery_v3") or {}
            rows.append({"文件": case["file"], "任务": result.get("task_id"), "版本": result.get("variant"),
                         "模式": result.get("mode"), "执行状态": result.get("status"),
                         "逐条核验状态": ", ".join(str(item.get("status", "未记录")) for item in report.get("records", [])),
                         "经验观察": delivery.get("outcome", "未启用" if result.get("variant") == "V" else "未记录"),
                         "模型调用": result.get("model_calls"), "工具调用": result.get("tool_calls"),
                         "耗时秒": result.get("elapsed_seconds")})
        st.dataframe(rows, hide_index=True, width="stretch")
        st.write("模型调用：", summary.get("model_calls"), "；已报告 token：", summary.get("reported_tokens"),
                 "；用量未知请求：", summary.get("unknown_usage_calls"), "；金额成本：未核实")
        for case in cases:
            with st.expander("逐题原文与实际过程 · " + case["file"]):
                st.write("待核验输入：")
                st.json(case["input"])
                result = case["result"]
                st.write("实际报告（含证据片段与位置）：")
                st.json(result.get("report"))
                if result.get("knowledge"):
                    st.write("查询、实际提供、后续执行：")
                    st.json(result["knowledge"])
                if result.get("error"):
                    st.json(result["error"])
                st.download_button("下载该任务完整日志", json.dumps(case, ensure_ascii=False, indent=2),
                                   file_name=case["file"], mime="application/json",
                                   key="integration_smoke_download_" + case["file"])
        if replay.get("drafts") is not None:
            draft_result = replay["drafts"]
            st.write("程序导入候选数量：", len(draft_result.get("drafts") or []),
                     "；模型方法草稿数量：", len(draft_result.get("model_method_drafts") or []),
                     "；发布数量：", draft_result.get("published"), "；人审状态：", draft_result.get("human_review"))
            st.caption("从实际核验记录导入候选，不能冒充模型自主形成经验；来源完整性与实际任务待核分别记录。")
            st.caption("模型方法草稿来自明确提出的形成任务，不是自主触发；独立开发验证尚未运行，仍需审核，不能作为已证明有效的正式知识。")
            if draft_result.get("model_method_drafts"):
                st.dataframe([{"知识 ID": (item.get("card") or {}).get("knowledge_id"),
                               "发布状态": (item.get("card") or {}).get("status"),
                               "来源检查": (item.get("source_validation") or {}).get("outcome", "未记录"),
                               "独立开发验证": item.get("independent_development_validation", "未记录"),
                               "人工审核": item.get("human_review", "未记录")}
                              for item in draft_result["model_method_drafts"]], hide_index=True, width="stretch")
                st.caption("来源检查 fail 或待核不得视为通过；草稿存在不代表可发布、可正式复用或任务成功。")
            st.download_button("下载候选与验证记录", json.dumps(draft_result, ensure_ascii=False, indent=2),
                               file_name="drafts-and-receipts.public.json", mime="application/json",
                               key="integration_smoke_drafts_download")


def memory_caption(variant):
    """Describe the configured capability, not fabricated retrieval success."""
    if variant == "K":
        return "K：允许读取受管理知识；是否查询、提供和执行以本次记录为准"
    return f"{variant}：未启用跨会话长期知识"


def trusted_claim_context(claim, available_on=None):
    """Task-input scope only; never read labels or let model supply identity."""
    result = {"companies": [claim["company"]] if claim.get("company") else [],
              "report_periods": [claim["report_period"]] if claim.get("report_period") else [],
              "task_types": ["knowledge_verification"],
              "metrics": [claim["row_label"]] if claim.get("row_label") else []}
    if available_on:
        result["available_on"] = available_on
    return result


def workflow_snapshot(root, documents):
    """Read existing local artifacts without creating a database or schema.

    Counts are workflow inventory, not knowledge accuracy. Card details remain
    exclusively in the existing permission-checked knowledge workspace.
    """
    root = Path(root)
    counts = {"documents": len(documents),
              "real_documents": sum(not value.get("is_synthetic", False) for value in documents),
              "synthetic_documents": sum(bool(value.get("is_synthetic", False)) for value in documents)}
    runs = []
    path = root / "runtime/audit.sqlite3"
    if path.is_file():
        with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as database:
            database.row_factory = sqlite3.Row
            counts["runs"] = database.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
            for row in database.execute(
                    "SELECT task_id,session_id,mode,status,model_info,model_calls,tool_calls,created_at "
                    "FROM runs ORDER BY created_at DESC LIMIT 8"):
                item = dict(row)
                item["variant"] = (json.loads(item.pop("model_info") or "{}") or {}).get("variant")
                runs.append(item)
    else:
        counts["runs"] = 0
    path = root / "runtime/verification.sqlite3"
    if path.is_file():
        with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as database:
            counts["verification_candidates"] = database.execute(
                "SELECT COUNT(*) FROM verification_candidates").fetchone()[0]
    else:
        counts["verification_candidates"] = 0
    return {"counts": counts, "recent_runs": runs,
            "recent_execution_modes": dict(Counter(value["mode"] for value in runs)),
            "boundary": "Inventory only; completed, registered and checked are distinct."}


def display_delivery_observation(knowledge):
    st.caption("程序预取与模型自主查询分别记录；提供经验、执行步骤、答案正确和因果改善是不同判断。")
    if not knowledge:
        st.info("本次没有知识调用记录。")
        return
    with st.expander("知识查询、实际提供与后续执行", expanded=True):
        # Output is already an audited result from the trusted run, not UI-made
        # success labels. Keep versioned nested summaries intact.
        st.json(knowledge)


def render_integration_workspace(root, documents):
    root = Path(root)
    st.subheader("从当前资料到可追溯经验")
    st.write("登记来源 → 解析与索引 → 检索原文 → 完成任务并记录问题 → 候选经验 → 开发验证 → 人工审核 → 新任务按条件复用 → 来源变化后复核")
    st.caption("原资料、索引和历史结果继续保留。这里连接已有功能；不会在打开页面时调用模型、发布经验或重建索引。")
    display_smoke_replay(root)
    from enterprise_agent.workflow_memory_ui import render_workflow_memory_study
    render_workflow_memory_study(root)
    from enterprise_agent.workflow_memory_fields_ui import render_workflow_memory_fields_study
    render_workflow_memory_fields_study(root)
    from enterprise_agent.workflow_rule_ui import render_workflow_rule_formation
    render_workflow_rule_formation(root)
    from enterprise_agent.workflow_multirule_ui import render_workflow_multirule_formation
    render_workflow_multirule_formation(root)
    from enterprise_agent.workflow_reference_ui import render_workflow_reference_formation
    render_workflow_reference_formation(root)
    from enterprise_agent.workflow_reference_ui import SCHEMA_PUBLIC
    render_workflow_reference_formation(root, public=SCHEMA_PUBLIC)
    from enterprise_agent.workflow_revision_ui import render_workflow_source_revision
    render_workflow_source_revision(root)
    from enterprise_agent.workflow_unknown_ui import render_workflow_unknown_revision
    render_workflow_unknown_revision(root)
    from enterprise_agent.workflow_factored_ui import render_workflow_factored_check
    render_workflow_factored_check(root)
    from enterprise_agent.workflow_draft_intake_ui import render_workflow_draft_intake
    render_workflow_draft_intake(root)
    from enterprise_agent.workflow_scope_ui import render_workflow_scope_check
    render_workflow_scope_check(root)
    try:
        snapshot = workflow_snapshot(root, documents)
    except (OSError, ValueError, sqlite3.Error):
        snapshot = None
        st.warning("现有运行清单读取失败；没有生成默认成功记录。")
    if snapshot is not None:
        counts = snapshot["counts"]
        columns = st.columns(4)
        columns[0].metric("登记资料", counts["documents"])
        columns[1].metric("其中真实 / 模拟", f"{counts['real_documents']} / {counts['synthetic_documents']}")
        columns[2].metric("已有任务记录", counts["runs"])
        columns[3].metric("未自动发布的核验候选", counts["verification_candidates"])
        st.caption("资料登记数和任务完成数均不等于内容正确率。模拟、工具演示和真实调用按原记录区分。")
        if snapshot["recent_runs"]:
            with st.expander("最近保存的实际任务"):
                st.dataframe(snapshot["recent_runs"], hide_index=True, width="stretch")
        else:
            st.info("当前工作目录没有历史任务；未预置运行成绩。")
    st.dataframe([
        {"环节": "1. 来源与入库内容", "现有入口": "来源目录 / RAG质量验收", "检查与保存": "原文件、版本、页面、片段及上下文；登记不等于核实"},
        {"环节": "2. 当前任务", "现有入口": "知识核验", "检查与保存": "填写具体说法；V 不读长期经验，K 可选择自主查询或程序预取"},
        {"环节": "3. 候选与验证", "现有入口": "知识沉淀", "检查与保存": "导入问题，写明条件、例外和步骤；附版本对应的实际验证记录"},
        {"环节": "4. 审核与发布", "现有入口": "知识沉淀 → 人工审核", "检查与保存": "明确原文、验证范围及理由；模型不能审批自己"},
        {"环节": "5. 新任务复用", "现有入口": "知识核验 → K", "检查与保存": "先检查权限、来源和范围；回到当前原文；分别保存查询、提供与执行"},
        {"环节": "6. 来源更新", "现有入口": "知识沉淀 → 来源更新通知", "检查与保存": "仅相关知识待复核；旧版本保留；新年度不自动撤销历史事实"},
    ], hide_index=True, width="stretch")
    with st.expander("运行一次当前知识库检查（不调用模型）"):
        st.caption("只检查当前文件、登记字段与索引的对应情况；不是对全部原文的独立人工审核。")
        if st.button("检查当前知识库", key="integration_inspect_kb"):
            try:
                from enterprise_agent.kb_health import inspect_knowledge_base
                st.session_state.integration_kb_health = inspect_knowledge_base(root)
            except (ImportError, OSError, ValueError, RuntimeError) as error:
                st.session_state.integration_kb_health = {"status": "check_failed", "error_type": type(error).__name__}
        if "integration_kb_health" in st.session_state:
            st.json(st.session_state.integration_kb_health)
        else:
            st.info("本页检查尚未运行。")
        evidence_id = st.text_input("回查某个证据 ID", key="integration_evidence_id")
        selected = st.multiselect("本次检查允许读取的资料", [value["doc_id"] for value in documents],
                                  key="integration_evidence_documents")
        if st.button("对照证据与原始资料", key="integration_inspect_evidence", disabled=not evidence_id.strip() or not selected):
            try:
                from enterprise_agent.kb_health import inspect_knowledge_evidence
                result = inspect_knowledge_evidence(root, evidence_id.strip(), selected)
                st.session_state.integration_evidence_check = {"evidence_id": evidence_id.strip(), "doc_ids": selected, "result": result}
            except (ImportError, OSError, ValueError, RuntimeError, PermissionError) as error:
                st.session_state.integration_evidence_check = {"evidence_id": evidence_id.strip(), "doc_ids": selected,
                                                               "result": {"status": "check_failed", "error_type": type(error).__name__}}
        prior = st.session_state.get("integration_evidence_check")
        if prior:
            if prior["evidence_id"] == evidence_id.strip() and prior["doc_ids"] == selected:
                st.json(prior["result"])
            else:
                st.info("检查条件已改变；之前的证据内容不在当前选择下展示，请重新检查。")
    with st.expander("实验结果怎样影响本轮实现"):
        st.write("保留完整来源与审核记录，在模型输入中可选择精简表示。PR-v3 的精简经验降低了相对完整经验的输入成本，但尚未证明稳定提高正确率或速度。")
        st.write("按关键词猜测适用范围、额外纠错控制和反思重试没有统一稳定收益，因此不作为日常强制步骤。权限、来源版本、发布状态与明确任务条件始终检查。")
        st.caption("历史数字和失败案例见“论文方法与知识演化”。本轮工程验收与旧实验成绩分别记录，不把新页面视为效果证明。")
