"""Verification workspace: observable checks and unpublished candidate records."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import streamlit as st

from enterprise_agent.agent import run_agent
from enterprise_agent.verification import STATUS_CONDITIONS, VerificationClaim
from enterprise_agent.verification_examples import load_verification_examples
from enterprise_agent.verification_store import VerificationStore

STATUS_LABELS = {
    "supported": "证据支持", "contradicted": "证据矛盾",
    "insufficient_evidence": "证据不足", "needs_human_review": "待人工复核",
}
ISSUE_LABELS = {
    "missing_source_metadata": "来源信息缺失", "parse_error": "解析错误",
    "context_omission": "上下文遗漏", "company_or_period_mismatch": "公司或报告期不匹配",
    "unit_or_metric_mismatch": "单位或口径错误", "calculation_error": "计算错误",
    "unsupported_citation": "引用不支持结论",
}
METHOD_LABELS = {
    "read_evidence_and_source_scope": "读取证据并核对公司、报告期及版本",
    "source_file_sha256_and_layout_reextraction": "校验原文件哈希并重新抽取原文",
    "unambiguous_single_row_decimal_and_unit_comparison": "对照明确单行的数值与单位",
    "exact_fragment_and_required_context_comparison": "对照片段文本和必须保留的限定条件",
    "whitelisted_decimal_calculation": "执行允许的确定性计算",
    "nearest_explicit_source_period_heading": "核对数据行附近的明确年度表头",
}
FIELD_LABELS = {
    "company": "公司", "report_period": "报告期", "source_version": "来源版本",
    "row_label": "指标行名", "value": "数值", "unit": "单位", "required_context": "指定限定条件",
    "submitted_text": "候选片段文本", "calculation": "运算过程",
    "calculation.operation": "计算操作", "calculation.operands": "提交的操作数",
    "calculation.result": "工具算出的结果", "calculation.expected_value": "待核验计算结果",
    "calculation.expected_unit": "待核验结果单位",
    "calculation.unit": "操作数的共同单位", "calculation.decimal_places": "结果保留小数位",
}


def display_verification_record(record):
    label = STATUS_LABELS.get(record.get("status"), record.get("status", "未标明"))
    st.markdown(f"**{record.get('claim_id', '')} · {label}**")
    st.write("待核验说法：", record.get("statement", ""))
    st.caption("结果来自已执行的工具检查；尚未人工批准或发布为长期记忆。")
    st.write("检查方法：", "、".join(METHOD_LABELS.get(value, value) for value in record.get("check_methods", [])) or "未记录")
    if record.get("checked_fields"):
        st.write("已执行的检查范围：", "、".join(FIELD_LABELS.get(value, value) for value in record["checked_fields"]))
    if record.get("value_period"):
        covers = []
        for item in record.get("source_cover_periods") or []:
            if isinstance(item, dict):
                period = item.get("source_cover_period", item.get("report_period")) or "未确认"
                covers.append(f"{item.get('doc_id') or '资料未标明'}：{period}")
            elif isinstance(item, str):
                covers.append(item)
        st.caption(f"待核验数值所属期：{record['value_period']}；引用资料覆盖期：{'、'.join(covers) or '未确认'}")
    if record.get("unverified_scope"):
        st.warning("尚未自动证明：" + "；".join(record["unverified_scope"]))
    for check in record.get("checks", []):
        for finding in check.get("findings", []):
            st.write("检查发现：", finding)
        if check.get("calculation"):
            calculation = check["calculation"]
            st.write(f"工具计算：{calculation.get('result', '')} {calculation.get('unit', '')}")
            st.caption("该运算核验算术过程；操作数的来源和指标口径仍需分别核实。")
    issues = [ISSUE_LABELS.get(value, value) for value in record.get("issue_types", [])]
    st.write("问题类型：", "、".join(issues) or "当前检查未标出问题")
    st.write("候选建议：", record.get("suggestion") or "没有自动修订建议")
    st.write("待确认事项：", "；".join(record.get("pending_questions", [])) or "无新增事项")
    if record.get("record_id"):
        st.caption(f"候选记录：{record['record_id']}；审核状态：{record.get('review_status', 'pending')}")
    evidence = record.get("evidence", [])
    if not evidence:
        st.info("本条没有可支持判断的原文证据。检索未命中不等于说法错误。")
    for position, source in enumerate(evidence, 1):
        with st.expander(f"原文证据 {position} · {source.get('evidence_id', '未标明')}", expanded=True):
            st.caption(
                f"{source.get('company', '')} · 报告期 {source.get('report_period', '')}；"
                f"PDF／虚拟页 {source.get('pdf_page', '')}；印刷页 {source.get('printed_page') or '未确认'}；"
                f"行 {source.get('line_start', '')}–{source.get('line_end', '')}"
            )
            st.caption(f"来源版本：{source.get('source_version') or '未标明'}")
            if source.get("is_synthetic"):
                st.warning("原始证据为虚构资料，不代表真实企业公告。")
            st.code(source.get("raw_text", source.get("text", "")), language=None)
    with st.expander("完整核验记录（可观察结果）"):
        st.json(record)


def display_verification_report(report):
    st.markdown("**知识核验记录 · 候选建议**")
    for record in report.get("records", []):
        display_verification_record(record)
    if report.get("summary"):
        st.markdown("**模型解释（不能证明事实正确）**")
        st.write(report["summary"])
    with st.expander("四种结果的判断条件"):
        for status, condition in report.get("status_conditions", STATUS_CONDITIONS).items():
            st.write(f"{STATUS_LABELS.get(status, status)}：{condition}")


@st.cache_data(show_spinner=False)
def _cached_examples(root_path, manifest_stamp):
    return load_verification_examples(Path(root_path))


def _examples(root, configuration):
    directory = root / (configuration or {}).get("index_dir", "data/indexes/current")
    return _cached_examples(str(root), (directory / "manifest.json").stat().st_mtime_ns)


def verification_tool_demo(root, catalog, audit, doc_ids, claim, session_id, suggestion=""):
    """Execute a fixed, explicit tool sequence, without presenting it as an Agent."""
    from enterprise_agent.retrieval import EvidenceIndex
    from enterprise_agent.verification_tools import VerificationToolService

    run = audit.start_run(
        question=f"知识核验工具演示：{claim['statement']}", doc_ids=doc_ids,
        session_id=session_id, mode="tool_demo", model_info={"variant": "V"},
    )
    count = 0
    try:
        service = VerificationToolService(
            catalog, doc_ids, audit, run["task_id"], run["session_id"],
            EvidenceIndex(root), [claim],
        )
        for evidence_id in claim.get("evidence_ids", []):
            service.dispatch("read_evidence_context", {"evidence_id": evidence_id, "context_lines": 8})
            count += 1
        checked = service.dispatch("check_claim", {"claim_id": claim["claim_id"]})
        count += 1
        if not checked.get("ok") or not checked.get("check_id"):
            raise ValueError("Check did not complete")
        saved = service.dispatch("save_verification_record", {
            "claim_id": claim["claim_id"], "check_ids": [checked["check_id"]],
            "suggestion": suggestion,
        })
        count += 1
        if not saved.get("ok") or not service.saved_records:
            raise ValueError("Candidate was not saved")
        report = {"report_kind": "knowledge_verification", "records": list(service.saved_records.values()),
                  "publication_status": "candidate_only", "status_conditions": STATUS_CONDITIONS}
        audit.finish_run(run["task_id"], status="completed", report=report,
                         termination_reason="tool_demo_finished", model_calls=0, tool_calls=count)
        return {**run, "status": "completed", "mode": "tool_demo", "model_calls": 0,
                "tool_calls": count, "report": report}
    except (ImportError, OSError, ValueError, RuntimeError, AttributeError):
        error = {"code": "verification_demo_failed", "message": "核验工具未能完成。请核对索引、证据 ID 和来源范围。"}
        audit.finish_run(run["task_id"], status="tool_error", report=None,
                         termination_reason="tool_demo_error", model_calls=0, tool_calls=count, error=error)
        return {**run, "status": "tool_error", "mode": "tool_demo", "model_calls": 0,
                "tool_calls": count, "report": None, "error": error}


def _initialize_editor(example):
    claim = example["claim"] if example else {}
    for name in ("claim_id", "statement", "company", "report_period", "row_label", "value",
                 "unit", "source_version", "submitted_text"):
        st.session_state[f"verification_{name}"] = claim.get(name) or ("manual_claim" if name == "claim_id" else "")
    st.session_state.verification_claim_kind = claim.get("claim_kind", "numeric_fact")
    st.session_state.verification_evidence_ids = "\n".join(claim.get("evidence_ids", []))
    st.session_state.verification_required_context = "\n".join(claim.get("required_context", []))
    st.session_state.verification_calculation = json.dumps(claim.get("calculation"), ensure_ascii=False, indent=2) if claim.get("calculation") else ""
    st.session_state.verification_documents = list(example.get("doc_ids", [])) if example else []


def display_verification_workspace(root, documents, catalog, audit, config, missing,
                                   retrieval_config, retrieval_error, display_tool_result, display_events):
    root = Path(root)
    st.write("逐条核对已有知识与候选内容。企业资料用于验证核验方法；企业比较在旁边保留为测试场景。")
    st.caption("本阶段只追加问题和候选建议，不覆盖原文或索引，不发布长期记忆，不生成模型内部思考。")
    examples = []
    try:
        examples = _examples(root, retrieval_config)
    except (ImportError, OSError, ValueError, RuntimeError, AttributeError):
        st.warning("核验样例尚不可读取。请检查现有索引；仍可编辑待核验说法，页面不会生成预设结果。")
    choices = ["manual", *[example["id"] for example in examples]]
    labels = {"manual": "自行填写一条具体说法", **{item["id"]: item["label"] for item in examples}}
    chosen_id = st.selectbox("核验样例", choices, index=1 if examples else 0,
                             format_func=lambda value: labels[value], key="verification_example")
    chosen = next((item for item in examples if item["id"] == chosen_id), None)
    if st.session_state.get("verification_previous_example") != chosen_id:
        st.session_state.pop("last_verification_run", None)
        st.session_state.pop("last_verification_input_fingerprint", None)
        _initialize_editor(chosen)
        st.session_state.verification_previous_example = chosen_id
    if chosen:
        if chosen.get("is_simulated_error"):
            st.warning("人为模拟错误，仅用于测试核验方法；没有修改原始资料。")
        else:
            st.caption("此样例使用已登记虚构资料，不是实际企业披露。")
        st.caption(chosen.get("notice") or chosen.get("basis", ""))
    ids = [item["doc_id"] for item in documents]
    labels_by_id = {item["doc_id"]: f"{item.get('company', '')} · {item.get('report_period', '')} · {item['doc_id']}" for item in documents}
    selected = st.multiselect("允许核验的资料范围", ids, key="verification_documents",
                              format_func=lambda value: labels_by_id[value])
    st.text_input("说法编号（英文、数字或下划线）", key="verification_claim_id")
    st.text_area("待核验的具体说法", key="verification_statement", height=90)
    kind_labels = {"numeric_fact": "数值事实", "fragment_fidelity": "原文与候选片段一致性",
                   "contextual_statement": "需要理解上下文的说法", "calculation": "限定运算核验"}
    kind = st.selectbox("检查对象", list(kind_labels), format_func=lambda value: kind_labels[value],
                        key="verification_claim_kind")
    columns = st.columns(3)
    columns[0].text_input("说法中的公司", key="verification_company")
    columns[1].text_input("说法中的报告期", key="verification_report_period")
    columns[2].text_input("指标行名", key="verification_row_label")
    columns = st.columns(2)
    columns[0].text_input("待核验数值（可留空）", key="verification_value")
    columns[1].text_input("待核验单位（可留空）", key="verification_unit")
    with st.expander("证据、来源版本和片段输入", expanded=True):
        st.text_area("引用的证据 ID（每行一个）", key="verification_evidence_ids", height=80)
        st.text_input("待核验来源版本（文件 SHA-256，可留空但需补查）", key="verification_source_version")
        st.text_area("候选入库片段（与原文对照时填写）", key="verification_submitted_text", height=120)
        st.text_area("必须保留的限定条件（每行一项）", key="verification_required_context", height=80)
        if kind == "calculation":
            st.text_area("限定运算参数（JSON，operation/operands/unit/expected_value/expected_unit）",
                         key="verification_calculation", height=120)
    raw = {"claim_id": st.session_state.verification_claim_id.strip(),
           "statement": st.session_state.verification_statement.strip(), "claim_kind": kind,
           "evidence_ids": [value.strip() for value in st.session_state.verification_evidence_ids.splitlines() if value.strip()],
           "required_context": [value.strip() for value in st.session_state.verification_required_context.splitlines() if value.strip()]}
    for name in ("company", "report_period", "row_label", "value", "unit", "source_version", "submitted_text"):
        raw[name] = st.session_state[f"verification_{name}"].strip() or None
    valid = True
    try:
        if kind == "calculation":
            raw["calculation"] = json.loads(st.session_state.verification_calculation)
        claim = VerificationClaim.model_validate(raw).model_dump(exclude_none=True)
    except (ValueError, TypeError):
        valid = False
        claim = None
        st.info("请填写一条具体说法，检查编号、数值和运算参数格式。输入尚未执行核验。")
    ready = valid and bool(selected) and not retrieval_error
    if retrieval_error:
        st.warning(retrieval_error)
    st.text_input("追加的候选建议（工具演示使用，不能改变核验状态）", key="verification_suggestion")
    input_fingerprint = hashlib.sha256(json.dumps(
        {"claim": raw, "doc_ids": sorted(selected), "suggestion": st.session_state.verification_suggestion},
        ensure_ascii=False, sort_keys=True,
    ).encode("utf-8")).hexdigest()
    if st.button("执行确定性核验并保存候选记录", key="run_verification_tool_demo", disabled=not ready):
        with st.spinner("实际读取原文、执行检查并保存候选……"):
            st.session_state.last_verification_run = verification_tool_demo(
                root, catalog, audit, selected, claim, st.session_state.ui_session_id,
                st.session_state.verification_suggestion,
            )
            st.session_state.last_verification_input_fingerprint = input_fingerprint
    st.caption("上方按钮是固定工具演示：模型调用为零，结果不能作为真实 Agent 运行成绩。")
    if missing:
        st.warning("模型接口未就绪：真实知识核验 Agent 尚未验证，工具演示仍可使用。")
    else:
        st.caption(f"模型：{config.model_name}；是否可用以实际调用结果为准。")
    with st.expander("知识核验 Agent 的调用预算与终止条件"):
        st.caption("每条任务受模型调用、工具调用和总时间上限限制；无法自动确认的问题保留为不足或人工复核。")
        columns = st.columns(3)
        model_budget = columns[0].number_input("核验模型调用上限", min_value=1, max_value=config.max_model_calls,
                                              value=config.max_model_calls, key="verification_model_budget")
        tool_budget = columns[1].number_input("核验工具调用上限", min_value=1, max_value=config.max_tool_calls,
                                             value=config.max_tool_calls, key="verification_tool_budget")
        time_budget = columns[2].number_input("核验总时间上限（秒）", min_value=1.0,
                                             max_value=float(config.timeout_seconds), value=float(config.timeout_seconds),
                                             key="verification_time_budget")
    if st.button("运行真实知识核验 Agent", type="primary", key="run_verification_agent",
                 disabled=bool(missing) or not ready):
        configured = config.model_copy(update={"max_model_calls": int(model_budget),
                                                "max_tool_calls": int(tool_budget), "timeout_seconds": int(time_budget)})
        with st.spinner("模型正在根据实际工具结果继续查证……"):
            st.session_state.last_verification_run = run_agent(
                "逐条核验提交说法，定位证据，保存问题和候选建议；不得发布长期记忆。",
                selected, config=configured, root=root, session_id=st.session_state.ui_session_id,
                variant="V", claims=[claim],
            )
            st.session_state.last_verification_input_fingerprint = input_fingerprint
    result = st.session_state.get("last_verification_run")
    if result:
        if st.session_state.get("last_verification_input_fingerprint") != input_fingerprint:
            st.warning("这是上一次输入的结果。当前说法或资料范围已变化，请重新核验；历史记录仍保留。")
        st.write(f"任务编号：{result['task_id']}；状态：{result['status']}")
        st.caption(f"运行模式：{result.get('mode', 'live_agent')}；模型调用 {result.get('model_calls', 0)} 次；工具调用 {result.get('tool_calls', 0)} 次")
        if result.get("mode") == "tool_demo":
            st.info("实际确定性工具演示，未调用模型。")
        if result.get("report"):
            display_verification_report(result["report"])
        if result.get("error"):
            st.error(result["error"])
        display_events(audit.events(result["task_id"]))
    with st.expander("已保存的问题与候选建议（只读）"):
        records = VerificationStore(root / "runtime/verification.sqlite3").list_records(limit=30)
        if not records:
            st.info("尚无候选记录。没有自动发布或覆盖资料的操作。")
        else:
            st.dataframe([{"记录 ID": record["record_id"], "说法": record["statement"],
                           "结果": STATUS_LABELS[record["status"]], "审核": record["review_status"],
                           "任务 ID": record["task_id"]} for record in records], hide_index=True, width="stretch")
            record_id = st.selectbox("查看一条候选核验记录", [record["record_id"] for record in records],
                                     key="verification_history_record")
            display_verification_record(next(record for record in records if record["record_id"] == record_id))
