"""Local knowledge retention UI: draft, explicit review, versions and observed use."""

from __future__ import annotations

import difflib
import hashlib
import inspect
import json
from datetime import date
from pathlib import Path

import streamlit as st

KIND_LABELS = {"fact": "事实知识", "method": "可复用方法", "correction": "纠错经验"}
STATE_LABELS = {"draft": "草稿", "published": "已发布", "pending_review": "待复核",
                "superseded": "旧版本", "revoked": "已撤回"}


def _json(value):
    return json.dumps(value, ensure_ascii=False, indent=2)


def _error(error):
    st.error(f"操作未完成：{error}")


def _optional_date(value):
    if not value:
        return None
    if date.fromisoformat(value).isoformat() != value:
        raise ValueError("日期必须为 YYYY-MM-DD")
    return value


def display_card(card):
    st.markdown(f"**{KIND_LABELS.get(card.get('kind'), card.get('kind', '未标明'))} · {card.get('title', '')}**")
    status = card.get("effective_status", card.get("status", "draft"))
    st.caption(f"知识 ID：{card.get('knowledge_id', '未登记')}；版本：{card.get('version', '未登记')}；状态：{STATE_LABELS.get(status, status)}")
    st.write(card.get("body", ""))
    st.write("为什么值得保留：", card.get("why_save") or "未说明")
    st.caption(f"责任人：{card.get('owner_id') or '未登记'}；审核人：{card.get('reviewer') or '尚未审核'}；时间：{card.get('reviewed_at') or card.get('updated_at') or card.get('created_at') or '未登记'}")
    st.write("本次版本理由：", card.get("review_reason") or card.get("reason") or "未登记")
    st.write("指标口径：", card.get("metric_scope") or "尚待补充")
    st.write("来源任务：", card.get("origin_tasks") or "未登记")
    st.write("核验记录：", card.get("origin_records") or "未登记")
    with st.expander("已执行核验依据与审核边界"):
        if card.get("validation"):
            st.json(card["validation"])
            if card["validation"].get("review_mode") == "program_demo":
                st.warning("此为虚构资料的程序机制演示，独立人工复核仍待完成，不等于企业人员真实审核。")
        else:
            st.info("尚无审核验证记录，草稿不是已核验知识。")
    with st.expander("程序用于筛选的适用条件与人工判断的例外", expanded=True):
        st.json(card.get("conditions") or {})
        st.write("例外：", card.get("exceptions") or "尚待明确")
        if card.get("steps"):
            st.write("执行方法：", card["steps"])
        if card.get("verification_plan"):
            st.write("复核方法：", card["verification_plan"])
    with st.expander("真实证据与来源依赖", expanded=True):
        evidence = card.get("supporting_evidence") or []
        if not evidence:
            st.info("还没有登记实际证据。草稿不能因模型认为正确而发布。")
        for source in evidence:
            st.caption(f"证据：{source.get('evidence_id', '')}；资料：{source.get('doc_id', '')}；来源版本：{source.get('source_version', '')}")
            if source.get("quote"):
                st.code(source["quote"], language=None)
        st.json(card.get("dependencies") or [])
    if card.get("is_synthetic"):
        st.warning("该知识使用虚构资料，仅作为课程机制演示。")


def _candidate_import(root, store, actor_id, can_submit):
    st.markdown("**从既有核验结果和反馈导入草稿**")
    st.caption("只读取原候选，导入产生新的知识草稿。原核验记录、原反馈和原资料不改动。")
    candidates = []
    verification_path = root / "runtime/verification.sqlite3"
    feedback_path = root / "runtime/quality_feedback.sqlite3"
    if verification_path.exists():
        from enterprise_agent.verification_store import VerificationStore
        for value in VerificationStore(verification_path).list_records(limit=100):
            candidates.append({"type": "verification", "id": value["record_id"], "record": value,
                               "label": f"核验 · {value.get('claim_id')} · {value.get('status')} · {value['record_id']}"})
    if feedback_path.exists():
        from enterprise_agent.quality_feedback import CandidateFeedbackStore
        for value in CandidateFeedbackStore(feedback_path).list_candidates(limit=100):
            candidates.append({"type": "feedback", "id": value["candidate_id"], "record": value,
                               "label": f"方法候选 · {value['candidate_id']}"})
    if not candidates:
        st.info("尚无可读取的原候选。没有生成预设知识。")
        return
    selected = st.selectbox("选择原候选记录", list(range(len(candidates))),
                            format_func=lambda value: candidates[value]["label"], key="knowledge_import_candidate")
    candidate = candidates[selected]
    value = candidate["record"]
    st.write("原待核内容：", value.get("statement") or value.get("method") or "未登记")
    st.write("原问题或待确认事项：", value.get("pending_questions") or value.get("limitations") or "未登记")
    st.text_input("导入后为什么值得保留（可选补充）", key="knowledge_import_why")
    if st.button("导入为知识草稿", key="knowledge_import", disabled=not can_submit):
        overrides = {"why_save": st.session_state.knowledge_import_why.strip()} if st.session_state.knowledge_import_why.strip() else None
        try:
            if candidate["type"] == "verification":
                result = store.import_verification(candidate["id"], actor_id, overrides=overrides)
            else:
                result = store.import_feedback(candidate["id"], actor_id, overrides=overrides)
            st.session_state.knowledge_last_action = result
            st.success("已导入独立草稿，尚未发布。")
        except (PermissionError, ValueError, OSError) as error:
            _error(error)


def _draft_editor(store, actor_id, documents, can_submit):
    with st.expander("手动提出一张知识草稿"):
        kind = st.selectbox("草稿类型", list(KIND_LABELS), format_func=lambda value: KIND_LABELS[value], key="knowledge_draft_kind")
        title = st.text_input("草稿标题", key="knowledge_draft_title")
        body = st.text_area("待保留的具体内容", key="knowledge_draft_body", height=100)
        why = st.text_input("为何保留这条内容", key="knowledge_draft_why")
        metric_scope = st.text_input("涉及的指标口径", key="knowledge_draft_scope")
        fact = st.text_area("结构化事实 JSON（事实类型可填 company/report_period/metric/value/unit）", "{}", key="knowledge_draft_fact") if kind == "fact" else "{}"
        columns = st.columns(2)
        companies = columns[0].multiselect("草稿适用公司（空表示不约束）", sorted({item.get("company", "") for item in documents}), key="knowledge_draft_companies")
        periods = columns[1].multiselect("草稿适用报告期（空表示不约束）", sorted({str(item.get("report_period", "")) for item in documents}), key="knowledge_draft_periods")
        tasks = st.multiselect("草稿适用任务", ["knowledge_verification", "fact_query", "comparison", "calculation", "workflow_draft_revision"], default=["knowledge_verification"], key="knowledge_draft_tasks")
        metrics = st.text_input("草稿适用指标（英文逗号分隔）", key="knowledge_draft_metrics")
        columns = st.columns(2)
        valid_from = columns[0].text_input("有效起日（可空）", key="knowledge_draft_valid_from")
        valid_to = columns[1].text_input("有效止日（可空）", key="knowledge_draft_valid_to")
        exceptions = st.text_area("不适用的情况或尚需人工判断的例外（每行一项）", key="knowledge_draft_exceptions")
        steps = st.text_area("可复用步骤（方法类型必须填写，每行一步）", key="knowledge_draft_steps")
        verification = st.text_area("今后如何复核这条知识", key="knowledge_draft_verification")
        evidence = st.text_area("来源证据 JSON 列表（evidence_id/doc_id/source_version/quote）", "[]", key="knowledge_draft_evidence")
        dependencies = st.text_area("来源依赖 JSON 列表（doc_id/source_version/evidence_ids）", "[]", key="knowledge_draft_dependencies")
        tasks_origin = st.text_input("产生知识的任务编号（英文逗号分隔，可空）", key="knowledge_draft_origins")
        synthetic = st.checkbox("该草稿仅使用虚构资料", key="knowledge_draft_synthetic")
        if st.button("保存未审核草稿", key="knowledge_submit_draft", disabled=not can_submit or not title.strip() or not body.strip() or not why.strip()):
            try:
                payload = {"kind": kind, "title": title.strip(), "body": body.strip(), "why_save": why.strip(),
                           "metric_scope": metric_scope.strip(), "conditions": {"companies": companies, "report_periods": periods,
                               "task_types": tasks, "metrics": [value.strip() for value in metrics.split(",") if value.strip()],
                               "valid_from": _optional_date(valid_from.strip()), "valid_to": _optional_date(valid_to.strip())},
                           "exceptions": [value.strip() for value in exceptions.splitlines() if value.strip()],
                           "steps": [value.strip() for value in steps.splitlines() if value.strip()],
                           "verification_plan": verification.strip(), "supporting_evidence": json.loads(evidence),
                           "dependencies": json.loads(dependencies), "origin_tasks": [value.strip() for value in tasks_origin.split(",") if value.strip()],
                           "fact": json.loads(fact),
                           "is_synthetic": synthetic}
                st.session_state.knowledge_last_action = store.submit_draft(payload, actor_id)
                st.success("草稿已保存，模型和提交者没有因此获得发布权限。")
            except (PermissionError, ValueError, TypeError, OSError) as error:
                _error(error)


def _source_check(root, card, store):
    from enterprise_agent.quality_corpus import CorpusQualityAuditor
    from enterprise_agent.quality_ui import display_comparison
    evidence = card.get("supporting_evidence") or []
    if not evidence:
        st.info("该知识尚无证据 ID，不能执行原文检查。")
        return
    selected = st.selectbox("审批前重读一条证据", list(range(len(evidence))),
                            format_func=lambda value: evidence[value].get("evidence_id", "未登记"), key="knowledge_review_evidence")
    if st.button("实际检查原文件和引用片段", key="knowledge_check_source"):
        try:
            item = evidence[selected]
            if item["doc_id"].startswith("workflow:"):
                result = store.validator.evidence(item)
            else:
                result = CorpusQualityAuditor(root).compare_evidence(item["evidence_id"], reextract=True)
            st.session_state.knowledge_source_check = {"knowledge_id": card["knowledge_id"], "version": card["version"], "result": result}
        except (ValueError, OSError, RuntimeError) as error:
            _error(error)
    previous = st.session_state.get("knowledge_source_check")
    if previous and previous["knowledge_id"] == card["knowledge_id"] and previous["version"] == card["version"]:
        result = previous["result"]
        if "original_position" in result:
            st.write(result["raw_text"])
            st.json(result["original_position"])
        else:
            display_comparison(result)


def _delta_editor(store, card, actor_id, can_submit):
    from enterprise_agent.knowledge_delta import DELTA_FIELDS, propose_delta
    from enterprise_agent.knowledge_receipts import KnowledgeValidationReceipts, content_digest
    with st.expander("局部修改提案：保留原卡，另存待审草稿"):
        st.caption("借鉴 ACE 的局部增量修改思想，只替换明确列出的内容字段。不是完整论文复现；保存成功不等于方法有效或审核通过。")
        st.caption("允许修改：" + "、".join(sorted(DELTA_FIELDS)) + "。权限、适用条件、来源、类型和发布状态不能在这里修改。")
        suffix = card["knowledge_id"] + "_" + str(card["version"])
        patch = st.text_area("需要替换的字段 JSON（未填写的字段保持原样）", "{}", key="knowledge_delta_changes_" + suffix)
        reason = st.text_area("为什么需要这次局部修改", key="knowledge_delta_reason_" + suffix)
        try:
            changes = json.loads(patch)
            if not isinstance(changes, dict) or set(changes) - DELTA_FIELDS:
                raise ValueError("只能提交上方允许字段组成的 JSON 对象。")
            # Access to supporting sources includes references not redundantly
            # listed in dependencies; do not preview their values without it.
            KnowledgeValidationReceipts(store)._check_snapshot_access(card, actor_id)
            if changes:
                columns = st.columns(2)
                columns[0].write("修改前（仅显示变更字段）")
                columns[0].json({key: card[key] for key in changes})
                columns[1].write("拟修改后（尚未保存）")
                columns[1].json(changes)
            valid = bool(changes)
        except (ValueError, PermissionError) as error:
            changes, valid = {}, False
            _error(error)
        if st.button("另存为未审核的局部修订草稿", key="knowledge_propose_delta", disabled=not can_submit or not valid or not reason.strip()):
            try:
                result = propose_delta(store, card["knowledge_id"], card["version"], changes,
                                       reason.strip(), actor_id, expected_content_sha256=content_digest(card))
                st.session_state.knowledge_last_action = result
                st.success("已保存新的待审草稿；原卡及其状态不变，语义与效果仍待验证。")
            except (PermissionError, ValueError, OSError) as error:
                _error(error)


def _review_editor(root, store, card, actor_id, can_review):
    with st.expander("人工审核、修订或撤回（写入版本，保留历史）"):
        st.caption("审核人必须给出实际证据 ID、原文引句、检查说明和语义判断理由。单选‘都正确’不能完成审核。")
        _validation_receipts(store, card, actor_id)
        _source_check(root, card, store)
        action = st.selectbox("人工动作", ["approve", "modify", "reject", "maintain", "revoke"],
                              format_func=lambda value: {"approve": "批准发布", "modify": "修改并形成新待审版本", "reject": "拒绝候选", "maintain": "复核后维持", "revoke": "撤回知识"}[value], key="knowledge_review_action")
        reason = st.text_area("本次人工决定的理由（必须填写）", key="knowledge_review_reason")
        source_checks = st.text_area("实际来源检查 JSON（evidence_id/quote/assessment；quote须对应原文）", "[]", key="knowledge_review_checks", height=100)
        rationale = st.text_area("为什么这些原文支持知识及其适用范围（必须具体说明）", key="knowledge_review_rationale")
        changes = st.text_area("修改内容 JSON（仅修改动作使用；如 body/conditions/metric_scope）", "{}", key="knowledge_review_changes")
        if not can_review:
            st.info("当前配置角色可以提交草稿，不能批准、修改审核结果或撤回知识。")
        if st.button("执行本次人工决定", key="knowledge_review", disabled=not can_review or not reason.strip()):
            try:
                validation = None
                parsed_changes = None
                if action in {"approve", "maintain"}:
                    validation = {"source_checks": json.loads(source_checks),
                                  "semantic_review": {"decision": "supports", "rationale": rationale.strip()}}
                if action == "modify":
                    parsed_changes = json.loads(changes)
                result = store.review(card["knowledge_id"], action, actor_id, reason.strip(),
                                      expected_version=card["version"], changes=parsed_changes, validation=validation)
                st.session_state.knowledge_last_action = result
                st.rerun()
            except (PermissionError, ValueError, TypeError, OSError) as error:
                _error(error)


def _validation_receipts(store, card, actor_id):
    """Evidence for a reviewer, never an automatic publication decision."""
    with st.expander("这条经验的开发验证记录与版本对应关系"):
        try:
            from enterprise_agent.knowledge_receipts import KnowledgeValidationReceipts
            receipts = KnowledgeValidationReceipts(store)
            result = receipts.summary_for_card(card, actor_id)
        except ImportError:
            st.info("开发验证记录模块尚未就绪；不将缺失记录视为通过。")
            return
        except (ValueError, PermissionError, OSError) as error:
            _error(error)
            return
        counts = result.get("counts", {})
        st.write(f"当前版本 {result.get('current_version', card['version'])}："
                 f"通过 {counts.get('pass', 0)}；失败 {counts.get('fail', 0)}；待核 {counts.get('pending', 0)}。")
        st.caption("记录仅对应明确版本及实际任务；通过不是因果改善证明，待核不计通过。旧版本记录不能替代当前修改后的验证。")
        st.caption("请逐项查看检查类型：来源完整性通过，不等于方法语义或任务答案通过。")
        if result.get("counts_by_kind"):
            labels = {"program_source_integrity": "程序来源完整性", "program_observation": "程序执行观察",
                      "developer_check": "开发检查意见", "human_review": "明确人工审核意见"}
            st.dataframe([{"验证类型": labels.get(kind, kind), "通过": value.get("pass", 0),
                           "失败": value.get("fail", 0), "待核": value.get("pending", 0)}
                          for kind, value in result["counts_by_kind"].items()],
                         hide_index=True, width="stretch")
        current = result.get("current_receipts") or []
        if current:
            st.json([{key: value for key, value in row.items() if key != "audit_snapshot"} for row in current])
            st.download_button("下载当前版本完整验证记录", _json(current),
                               file_name=f"{card['knowledge_id']}-v{card['version']}-validation.json",
                               mime="application/json", key="knowledge_validation_download")
        else:
            st.info("当前版本没有已登记的开发验证记录。审核时应明确未验证的范围。")
        historical = result.get("historical_receipts") or []
        if historical:
            st.write("保留的历史版本验证：")
            st.json([{key: value for key, value in row.items() if key != "audit_snapshot"} for row in historical])
        if store is not None and "submitter" in store.roles(actor_id):
            if st.button("实际检查本卡来源并保存记录", key="knowledge_validation_sources"):
                try:
                    receipts.check_sources(card["knowledge_id"], actor_id, card["version"])
                    st.rerun()
                except (PermissionError, ValueError, OSError, KeyError) as error:
                    _error(error)
            task_id = st.text_input("附加本地已完成任务 ID", key="knowledge_validation_task")
            st.caption("只读取实际任务和工具日志，记录为待核；任务完成本身不会变成方法验证通过。")
            if st.button("关联实际任务为待核验证记录", key="knowledge_validation_attach", disabled=not task_id.strip()):
                try:
                    receipts.record_task(card["knowledge_id"], actor_id, card["version"], task_id.strip())
                    st.rerun()
                except (PermissionError, ValueError, OSError, KeyError) as error:
                    _error(error)


def _history(store, card, actor_id):
    with st.expander("版本历史、差异、依赖、实际读取与实际使用", expanded=True):
        history = store.history(card["knowledge_id"], actor_id)
        revisions = history.get("revisions") or []
        if revisions:
            st.dataframe([{"版本": value.get("version"), "状态": STATE_LABELS.get(value.get("effective_status", value.get("status")), value.get("status")),
                           "审核人": value.get("reviewer"), "理由": value.get("review_reason") or value.get("reason"), "时间": value.get("reviewed_at") or value.get("updated_at") or value.get("created_at")}
                          for value in revisions], hide_index=True, width="stretch")
        if len(revisions) >= 2:
            left = st.selectbox("差异：旧版本", list(range(len(revisions))), key="knowledge_diff_before",
                                format_func=lambda value: str(revisions[value].get("version", value)))
            right = st.selectbox("差异：新版本", list(range(len(revisions))), index=len(revisions) - 1, key="knowledge_diff_after",
                                 format_func=lambda value: str(revisions[value].get("version", value)))
            fields = ("title", "body", "why_save", "metric_scope", "conditions", "exceptions", "steps", "verification_plan", "supporting_evidence", "dependencies", "status", "reviewer", "review_reason")
            old = _json({key: revisions[left].get(key) for key in fields})
            new = _json({key: revisions[right].get(key) for key in fields})
            difference = "\n".join(difflib.unified_diff(old.splitlines(), new.splitlines(), fromfile=f"version-{revisions[left].get('version')}", tofile=f"version-{revisions[right].get('version')}", lineterm=""))
            st.code(difference or "所选字段没有差异。", language="diff")
        st.write("来源依赖：")
        st.json(history.get("dependencies") or [])
        st.write("状态事件与针对性来源更新通知：")
        st.json(history.get("events") or [])
        st.markdown("**读取记录**")
        st.caption("读取说明知识曾返回给程序或 Agent；不表示随后实际应用。")
        st.json(history.get("reads") or [])
        st.markdown("**使用记录**")
        st.caption("使用证据来自实际检查或计算行为；自由文字声称‘采用了方法’仍需审核，不能直接证明使用。")
        st.json(history.get("usage") or [])


def _source_notifications(store, documents, actor_id, can_review):
    with st.expander("登记资料更新对依赖知识的影响"):
        st.caption("只向选定已登记资料的依赖知识发出通知，不替换原文件。新年度资料与同年度事实更正分别判断。")
        ids = [item["doc_id"] for item in documents]
        if not ids:
            st.info("尚无已登记资料。")
            return
        old_id = st.selectbox("原来源资料", ids, key="knowledge_old_source")
        old = next(item for item in documents if item["doc_id"] == old_id)
        old_version = st.text_input("被影响的原来源版本", value=old.get("sha256", ""), key=f"knowledge_old_version_{old_id}")
        new_id = st.selectbox("新增或更正资料", ids, key="knowledge_new_source")
        kind = st.selectbox("资料变化类型", ["fact_correction", "parse_correction", "method_update", "new_annual_report"],
                            format_func=lambda value: {"fact_correction": "同报告期事实更正", "parse_correction": "解析修订", "method_update": "方法依据更新", "new_annual_report": "新增年度资料（不使旧年度事实失效）"}[value], key="knowledge_change_kind")
        reason = st.text_input("资料更新通知理由", key="knowledge_source_reason")
        if st.button("保存针对来源依赖的更新通知", key="knowledge_notify", disabled=not can_review or not reason.strip()):
            try:
                st.session_state.knowledge_last_source_notice = store.notify_source_change(
                    old_id, old_version.strip(), new_id, actor_id, reason.strip(), change_kind=kind,
                )
                st.rerun()
            except (PermissionError, ValueError, OSError) as error:
                _error(error)
        if st.session_state.get("knowledge_last_source_notice"):
            st.json(st.session_state.knowledge_last_source_notice)


def _knowledge_lookup(store, actor_id, documents):
    with st.expander("按实际任务条件读取已发布知识"):
        query = st.text_input("知识查询词", "研发 单位", key="knowledge_query")
        columns = st.columns(2)
        companies = columns[0].multiselect("本次任务公司", sorted({item.get("company", "") for item in documents}), key="knowledge_lookup_companies")
        periods = columns[1].multiselect("本次任务报告期", sorted({str(item.get("report_period", "")) for item in documents}), key="knowledge_lookup_periods")
        metrics = st.text_input("本次任务指标（英文逗号分隔）", key="knowledge_lookup_metrics")
        available = st.text_input("本次任务可用日期（可空）", key="knowledge_lookup_available")
        task_types = st.multiselect("本次任务类型", ["knowledge_verification", "fact_query", "comparison", "calculation", "workflow_draft_revision"], default=["knowledge_verification"], key="knowledge_lookup_tasks")
        task_documents = st.multiselect("知识查询对应的当前任务资料", [item["doc_id"] for item in documents],
                                       key="knowledge_lookup_documents")
        if not task_documents:
            st.info("先选择当前任务资料；方法的示例来源可以属于其他任务，但仍须满足实际读取权限和来源检查。")
        lookup_inputs = {"query": query.strip(), "companies": companies, "report_periods": periods,
                         "task_types": task_types, "metrics": metrics, "available_on": available,
                         "doc_ids": task_documents}
        fingerprint = hashlib.sha256(_json(lookup_inputs).encode("utf-8")).hexdigest()
        if st.button("实际检索适用知识", key="knowledge_lookup", disabled=not query.strip() or not task_documents):
            try:
                context = {"companies": companies, "report_periods": periods, "task_types": task_types,
                           "metrics": [value.strip() for value in metrics.split(",") if value.strip()],
                           "available_on": _optional_date(available.strip()), "doc_ids": task_documents}
                st.session_state.knowledge_last_lookup = store.search(query.strip(), context, actor_id, limit=5)
                st.session_state.knowledge_last_lookup_fingerprint = fingerprint
            except (PermissionError, ValueError, OSError) as error:
                _error(error)
        if "knowledge_last_lookup" in st.session_state:
            st.caption("这次为程序查询，不能当作真实 Agent 使用成绩。状态、权限、条件或来源版本不满足时不会强行采用。")
            if st.session_state.get("knowledge_last_lookup_fingerprint") == fingerprint:
                st.json(st.session_state.knowledge_last_lookup)
            else:
                st.info("查询条件或资料范围已变化，请重新检索；之前结果不会显示为本次结果。")


def _k_agent(root, actor_id, documents, config, missing, audit, display_events):
    from enterprise_agent.agent import run_agent
    from enterprise_agent.verification_examples import load_verification_examples
    from enterprise_agent.verification_ui import display_verification_report
    with st.expander("K：使用已审核知识的真实核验 Agent"):
        st.caption("K 保留原资料核验，长期知识只能补充已审核的适用事实、方法或纠错经验。模型没有审核或发布工具。")
        st.info("此处保留历史样例入口。要核验自己编辑的说法并选择程序预取，请在“知识核验”页选择 K。")
        try:
            examples = load_verification_examples(root)
        except (ImportError, ValueError, OSError, RuntimeError, AttributeError):
            st.info("原核验样例尚未就绪（not_run），没有生成预设 K 回答。")
            return
        if not examples:
            st.info("没有可用核验样例（not_run），请先登记实际资料。")
            return
        example_id = st.selectbox("K 核验任务样例", list(range(len(examples))),
                                  format_func=lambda value: examples[value]["label"], key="knowledge_k_example")
        example = examples[example_id]
        if example.get("is_simulated_error"):
            st.warning("待核说法包含人为模拟错误，不是真实企业公告。")
        st.write("待核验说法：", example["claim"]["statement"])
        ids = [item["doc_id"] for item in documents]
        if st.session_state.get("knowledge_k_previous") != example["id"]:
            st.session_state.knowledge_k_documents = example["doc_ids"]
            st.session_state.knowledge_k_previous = example["id"]
            st.session_state.pop("knowledge_last_agent_run", None)
        selected = st.multiselect("K 允许读取的原资料", ids, key="knowledge_k_documents")
        claim = example["claim"]
        metrics = st.text_input("K 任务指标条件（英文逗号分隔，由程序传入，不由模型设置）", value=claim.get("row_label") or "", key=f"knowledge_k_metrics_{example['id']}")
        available = st.text_input("K 可用资料截止日（可空）", key="knowledge_k_available")
        context = {"companies": [claim["company"]] if claim.get("company") else [],
                   "report_periods": [claim["report_period"]] if claim.get("report_period") else [],
                   "task_types": ["knowledge_verification"], "metrics": [value.strip() for value in metrics.split(",") if value.strip()]}
        try:
            context["available_on"] = _optional_date(available.strip())
            valid = True
        except ValueError:
            valid = False
            st.error("K 截止日必须为 YYYY-MM-DD。")
        st.json({"可信程序传入的身份": actor_id, "可信程序传入的适用条件": context})
        input_fingerprint = hashlib.sha256(json.dumps(
            {"claim": claim, "doc_ids": selected, "actor_id": actor_id, "context": context},
            ensure_ascii=False, sort_keys=True,
        ).encode("utf-8")).hexdigest()
        st.caption(f"固定预算：模型 {config.max_model_calls} 次；工具 {config.max_tool_calls} 次；总时间 {config.timeout_seconds} 秒。")
        if missing:
            st.info("模型接口未就绪，真实 K Agent 尚未执行；可以先做草稿、权限与版本测试。")
        k_ready = "knowledge_context" in inspect.signature(run_agent).parameters
        if not k_ready:
            st.info("K 工具接入尚未就绪（not_run），页面没有预设模型回答。")
        if st.button("运行真实 K 核验 Agent", key="knowledge_run_k", type="primary", disabled=bool(missing) or not valid or not selected or not k_ready):
            with st.spinner("按实际来源与适用知识核验……"):
                st.session_state.knowledge_last_agent_run = run_agent(
                    "核验提交说法。适用已发布知识只能作为受管理的辅助依据；读取原资料并执行实际检查。",
                    selected, config=config, root=root, session_id=st.session_state.ui_session_id,
                    variant="K", claims=[claim], knowledge_context=context, knowledge_options={"actor_id": actor_id},
                    retrieval_options={"available_on": context.get("available_on")},
                )
                st.session_state.knowledge_last_agent_fingerprint = input_fingerprint
        run = st.session_state.get("knowledge_last_agent_run")
        if run:
            if st.session_state.get("knowledge_last_agent_fingerprint") != input_fingerprint:
                st.warning("任务条件已变化，下方是上一次输入的实际 K 运行结果，请重新执行。")
            st.caption(f"实际任务：{run['task_id']}；状态：{run['status']}；模型调用 {run.get('model_calls', 0)}；工具调用 {run.get('tool_calls', 0)}")
            if run.get("report"):
                display_verification_report(run["report"])
            if run.get("error"):
                st.error(run["error"])
            knowledge = run.get("knowledge") or {}
            with st.expander("本次 K 的实际知识读取与使用"):
                st.caption("读到知识卡不等于执行了方法；这里只展示真实调用中保存的记录，自由语义使用仍需复核。")
                st.write("实际读取：")
                st.json(knowledge.get("reads") or knowledge.get("read") or [])
                st.write("实际使用观察：")
                _display_usage(knowledge.get("usage") or [])
                for key in ("context", "cause", "candidate_submission_only", "review_and_publication_not_available_to_agent"):
                    if key in knowledge:
                        st.write(f"{key}：", knowledge[key])
            display_events(audit.events(run["task_id"]))


def _public_demo(root):
    path = root / "artifacts/knowledge_retention/demo.public.json"
    if not path.exists():
        st.info("尚无知识沉淀的公开实际演示（not_run）。没有预设发布记录或使用效果。")
        return
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        st.warning("公开演示产物尚不可读取。")
        return
    with st.expander("实际演示记录与执行边界"):
        st.caption("公开产物中的工具演示、合约测试和真实模型运行必须分开理解；这些记录不预设长期知识必然有效。")
        for key in ("status", "mode", "model_calls", "is_synthetic", "is_simulated_error", "boundary", "review_boundary", "limitations"):
            if key in report:
                st.write(f"{key}：", report[key])
        if report.get("mode") == "tool_demo":
            st.warning("以下为实际执行的虚构资料程序机制演示，独立人工审核仍待完成；不是模型成绩或真实企业知识。")
        lifecycle = []
        for section in ("publication_path", "source_update_path"):
            path = report.get(section) or {}
            for stage in ("draft", "published", "fact_card", "correction_card", "before", "pending", "revised_draft", "after"):
                value = path.get(stage)
                if isinstance(value, dict):
                    lifecycle.append({"流程": section, "步骤": stage, "知识 ID": value.get("knowledge_id"),
                                      "类型": KIND_LABELS.get(value.get("kind"), value.get("kind")),
                                      "版本": value.get("version"), "状态": STATE_LABELS.get(value.get("status"), value.get("status")),
                                      "审核方式": (value.get("validation") or {}).get("review_mode"),
                                      "人工复核": (value.get("validation") or {}).get("human_review_status", "未记录")})
        if lifecycle:
            st.dataframe(lifecycle, hide_index=True, width="stretch")
        update = (report.get("source_update_path") or {}).get("change")
        if isinstance(update, dict):
            st.write("实际定向来源更新：")
            st.json({key: update.get(key) for key in ("change_id", "doc_id", "old_version", "new_doc_id", "new_version", "change_kind", "reason", "affected", "unaffected")})
        if isinstance(report.get("checks"), dict):
            st.write("实际程序边界检查（不代表 Agent 任务正确率）：")
            st.dataframe([{"检查": key, "实际通过": value} for key, value in report["checks"].items() if isinstance(value, bool)],
                         hide_index=True, width="stretch")
        restart = report.get("restart")
        if isinstance(restart, dict):
            st.write("跨进程读取检查：")
            st.json({key: restart.get(key) for key in ("actual_new_process", "published_knowledge_ids")})
        if report.get("cases"):
            st.json([{key: value.get(key) for key in ("id", "task_id", "mode", "status", "knowledge_id", "version", "description", "observed") if key in value}
                     for value in report["cases"] if isinstance(value, dict)])


def _display_usage(rows):
    rows = [value for value in rows if isinstance(value, dict)]
    if not rows:
        st.info("本次没有保存知识使用观察；不据此编造使用效果。")
        return
    st.dataframe([{"知识 ID": value.get("knowledge_id"), "版本": value.get("version"),
                   "使用结果": value.get("outcome"), "读取 ID": value.get("read_id"),
                   "后续工具事件 ID": ", ".join(str(item) for item in value.get("tool_event_ids", [])),
                   "实际检查 ID": ", ".join(str(item) for item in (value.get("checks") or {}).get("matched_check_ids", [])),
                   "因果归因": (value.get("checks") or {}).get("causal_attribution", "not_established")}
                  for value in rows], hide_index=True, width="stretch")
    with st.expander("使用观察全文与实际工具依据"):
        keys = ("usage_id", "read_id", "knowledge_id", "version", "actor_id", "task_id", "session_id", "created_at",
                "outcome", "checks", "tool_event_ids", "actual_tool_observations")
        st.json([{key: value[key] for key in keys if key in value} for value in rows])


def _public_live_runs(root):
    path = root / "artifacts/knowledge_retention/live-agent.public.json"
    if not path.exists():
        st.info("尚无公开实际 K 模型运行（not_run）。程序机制演示不能替代真实 Agent 验证。")
        return
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        st.warning("实际 K 公开运行产物尚不可读取。")
        return
    cases = [value for value in report.get("cases", []) if isinstance(value, dict)]
    with st.expander("实际 K 模型运行：会话、核验、知识读取与使用", expanded=True):
        st.warning("这里是真实模型调用，任务资料均为明确标记的虚构资料。方法与纠错经验的语义采用仍可能 needs_review；不能由这些样例宣称知识沉淀提高了正确率。")
        st.caption("模型：" + str((report.get("model") or {}).get("model_name", "未登记")))
        if report.get("boundary"):
            st.write("运行边界：", report["boundary"])
        if not cases:
            st.info("公开文件没有实际运行案例（not_run）。")
            return
        st.dataframe([{"案例": value.get("id"), "任务 ID": value.get("task_id"), "会话 ID": value.get("session_id"),
                       "执行模式": value.get("mode"), "运行状态": value.get("run_status"),
                       "模型调用": value.get("model_calls"), "工具调用": value.get("tool_calls"),
                       "核验状态": ", ".join(value.get("verification_statuses") or []),
                       "原文读取事件 ID": ", ".join(str(item) for item in value.get("actual_source_event_ids", [])),
                       "实际核验事件 ID": ", ".join(str(item) for item in value.get("actual_check_event_ids", []))}
                      for value in cases], hide_index=True, width="stretch")
        for case in cases:
            with st.expander("实际任务 · " + str(case.get("id", "未登记"))):
                st.write("资料条件：", case.get("context") or {})
                knowledge = case.get("knowledge") or {}
                st.write("实际读到的知识 ID 与版本：")
                st.json(case.get("knowledge_ids_and_versions") or [])
                st.caption("读取记录仅证明知识返回给了 Agent；used_verified 指后续实际检查符合规定字段，不证明该知识导致结果更好。needs_review 保留人工判断。")
                st.json(knowledge.get("reads") or knowledge.get("read") or [])
                _display_usage(knowledge.get("usage") or [])
                if case.get("error"):
                    st.error(str(case["error"]))


def display_knowledge_workspace(root, catalog, audit, documents, config, missing, display_events):
    root = Path(root)
    st.markdown("**知识沉淀：先提出候选，再审核，按条件复用并复核旧知识**")
    st.caption("核验记录不会自动变为长期知识。已审核卡片、版本、来源依赖和实际使用分别记录，原资料与原候选保持不变。")
    try:
        from enterprise_agent.knowledge_store import KnowledgeStore
        store = KnowledgeStore(root)
        available_actors = [value for value in ("local_student", "local_reviewer") if value in store.policy.get("actors", {})]
    except (ImportError, PermissionError, ValueError, OSError) as error:
        st.info("知识沉淀模块或本地策略尚未就绪（not_run）；原核验、RAG 和历史页面仍可使用。")
        st.caption(type(error).__name__)
        return
    if not available_actors:
        st.warning("当前策略没有可用于课程演示的本地身份。")
        return
    actor_id = st.selectbox("本地课程演示身份", available_actors,
                            format_func=lambda value: "学生：读取与提交草稿" if value == "local_student" else "审核者：按配置人工审核", key="knowledge_actor")
    if st.session_state.get("knowledge_previous_actor") != actor_id:
        for key in list(st.session_state):
            if key.startswith("knowledge_") and key not in {"knowledge_actor", "knowledge_previous_actor"}:
                st.session_state.pop(key, None)
        st.session_state.knowledge_previous_actor = actor_id
    roles = store.roles(actor_id)
    from enterprise_agent.workflow_factored_ui import REGISTRATION
    from enterprise_agent.workflow_knowledge_sources import WorkflowKnowledgeSources
    from enterprise_agent.workflow_reference_ui import SOURCES
    if (root / REGISTRATION).is_file():
        acl = store.policy["actors"][actor_id].get("doc_ids")
        readable = [source for source in SOURCES if acl is None or "workflow:" + source in acl]
        try:
            store.validator.workflow_sources = WorkflowKnowledgeSources.from_project(root, readable)
        except (OSError, ValueError, KeyError):
            st.caption("本地登记的流程来源未通过读取检查，当前无法核验流程引用。")
    st.warning("这里是本地课程权限演示。身份选择器不是企业登录系统；权限由程序配置读取，模型不能修改角色或自动批准。")
    st.caption("当前配置角色：" + "、".join(sorted(roles)))
    can_submit, can_review = "submitter" in roles, "reviewer" in roles
    with st.expander("形成候选 · 从核验记录导入", expanded=False):
        _candidate_import(root, store, actor_id, can_submit)
    _draft_editor(store, actor_id, documents, can_submit)
    guides = store.validator.workflow_sources
    guide_docs = [{"doc_id": doc, "title": "流程指南 " + doc.split(":")[-1]}
                  for doc in (guides.current if guides else {})]
    if guide_docs:
        with st.expander("流程原文与版本依赖"):
            doc = st.selectbox("登记的流程指南", list(guides.current), key="workflow_registry_doc")
            version = guides.current[doc]
            st.write("当前来源版本", version)
            st.code(guides.source(doc, version)["sha256"])
            old_versions = [old for source, old in guides.releases if source == doc and old != version]
            if old_versions:
                old = st.selectbox("已登记的历史版本", old_versions, key="workflow_registry_old")
                reason = st.text_input("流程依据更新理由", key="workflow_registry_reason")
                if st.button("登记流程更新并复核依赖卡", disabled=not can_review or not reason.strip()):
                    try:
                        st.json(store.notify_source_change(doc, old, doc, actor_id, reason, "method_update",
                                                           workflow_new_version=version))
                    except (ValueError, PermissionError, OSError) as error:
                        _error(error)
            else:
                st.caption("目前只登记了这一版。后续登记同一指南的新版本后，审核者可在这里通知依赖此指南的知识卡。")
    _knowledge_lookup(store, actor_id, [*documents, *guide_docs])
    st.divider()
    st.subheader("知识卡片库")
    st.caption("按当前身份展示可读取的版本。发布状态表示完成审核流程，不等于已证明提升任务正确率。")
    statuses = st.multiselect("浏览这些知识状态（空表示当前身份全部可见状态）", list(STATE_LABELS),
                              format_func=lambda value: STATE_LABELS[value], key="knowledge_states")
    try:
        cards = store.list_cards(actor_id, statuses=statuses or None, limit=100)
        if cards:
            summary = st.columns(4)
            summary[0].metric("当前可见", len(cards))
            summary[1].metric("已发布", sum(value.get("effective_status", value["status"]) == "published" for value in cards))
            summary[2].metric("草稿 / 待复核", sum(value.get("effective_status", value["status"]) in {"draft", "pending_review"} for value in cards))
            summary[3].metric("模拟资料卡片", sum(bool(value.get("is_synthetic")) for value in cards))
            st.caption("以上只统计当前筛选返回的最多 100 张可见卡片，不是全库质量或正确率。")
            st.dataframe([{"知识 ID": value["knowledge_id"], "类型": KIND_LABELS.get(value["kind"], value["kind"]),
                           "标题": value["title"], "版本": value["version"], "状态": STATE_LABELS.get(value["status"], value["status"]),
                           "责任人": value.get("owner_id")} for value in cards], hide_index=True, width="stretch")
            selected = st.selectbox("查看一张可见知识卡片", [value["knowledge_id"] for value in cards], key="knowledge_card")
            card = store.get_card(selected, actor_id)
            with st.container(border=True):
                display_card(card)
            from enterprise_agent.knowledge_maintenance_ui import display_maintenance_editor
            display_maintenance_editor(store, card, actor_id, can_submit=can_submit)
            _delta_editor(store, card, actor_id, can_submit)
            _review_editor(root, store, card, actor_id, can_review)
            _history(store, card, actor_id)
        else:
            st.info("当前身份与状态条件下没有可见知识卡片。没有默认生成已发布知识。")
    except (PermissionError, ValueError, OSError) as error:
        _error(error)
    _source_notifications(store, documents, actor_id, can_review)
    _k_agent(root, actor_id, documents, config, missing, audit, display_events)
    _public_demo(root)
    _public_live_runs(root)
    if st.session_state.get("knowledge_last_action"):
        with st.expander("最近一次实际知识变更返回"):
            st.json(st.session_state.knowledge_last_action)
