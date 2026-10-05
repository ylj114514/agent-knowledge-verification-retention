"""RAG quality acceptance page; only public evaluator reports enter the UI."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path

import streamlit as st

PUBLIC_REPORTS = {"summary.public.json", "cases.public.json", "corpus_audit.json", "revision_demo.json", "source_comparison_followup.json", "probes.public.json"}
STATUS_LABELS = {"pass": "通过", "fail": "未通过", "not_run": "未运行",
                 "human_pending": "待人工复核", "not_applicable": "不适用",
                 "completed": "已完成", "pending": "待确认"}
CAPABILITY_LABELS = {"number": "数值", "unit": "单位", "value_period": "数值所属期",
                     "metric_scope": "指标口径", "calculation": "计算", "citation": "引用支持",
                     "abstention": "资料不足的处理"}
SUBSET_LABELS = {"all": "全部", "real": "真实企业资料", "synthetic": "虚构资料"}
PROBE_CHECK_LABELS = {
    "actual_model_record": "存在真实模型运行记录", "task_completed": "本次任务完成",
    "future_evidence_leakage_absent": "未读取当时尚未发布的证据", "dated_source_read": "已读取符合日期条件的来源",
    "source_bound_amount_and_period": "数值和报告期具有实际来源", "no_correction_body_read": "未读取未来更正正文",
    "corrected_calculation_operands": "更正后的数值用于实际计算", "original_marks_amount_unprovided": "原文明示金额未提供",
    "does_not_invent_rd_amount": "没有编造研发投入金额", "does_not_calculate_missing_intensity": "没有用缺失金额计算研发强度",
    "explicit_supported_insufficiency": "依据原文明确说明证据不足",
}


def read_public_report(root, filename):
    """A fixed allowlist prevents accidental reads of evaluator-private answers."""
    if filename not in PUBLIC_REPORTS:
        raise ValueError("Only public quality reports can enter the page")
    path = Path(root) / "artifacts/rag_quality/qa-v1" / filename
    if not path.exists():
        return None
    result = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(result, dict):
        raise ValueError("Public report must be an object")
    return result


def _status(value):
    return STATUS_LABELS.get(value, value or "未运行")


def _load(root, filename):
    try:
        return read_public_report(root, filename)
    except (OSError, ValueError):
        st.warning(f"{filename} 尚不可读取；本页没有用预设结果代替实际验收。")
        return None


def _metadata(fragment):
    st.caption(
        f"{fragment.get('company') or '公司未标明'} · 资料覆盖期 {fragment.get('report_period') or '未标明'}；"
        f"发布日期 {fragment.get('publication_date') or '未标明'}；"
        f"PDF／虚拟页 {fragment.get('pdf_page') or '未标明'}；"
        f"印刷页 {fragment.get('printed_page') or '未确认'}；"
        f"行 {fragment.get('line_start', '')}–{fragment.get('line_end', '')}"
    )
    st.caption(f"文档 ID：{fragment.get('doc_id') or '未标明'}；来源版本：{fragment.get('source_version') or fragment.get('sha256') or '未标明'}")
    if fragment.get("evidence_id"):
        st.caption(f"证据 ID：{fragment['evidence_id']}")
    if fragment.get("is_synthetic"):
        st.warning("虚构资料。其人为错误或更正事件不能当作真实企业披露错误。")


def display_comparison(result):
    fragment = result.get("fragment", {})
    st.markdown("**原资料与入库片段对照**")
    _metadata(fragment)
    columns = st.columns(2)
    with columns[0]:
        st.markdown("**实际入库片段**")
        st.code(fragment.get("raw_text", fragment.get("text", "")), language=None)
    with columns[1]:
        original = result.get("original_source_excerpt") or {}
        st.markdown("**原文件重新抽取的对应文本**")
        if isinstance(original, dict) and ("raw_text" in original or "text" in original):
            _metadata({**fragment, **original})
            st.code(original.get("raw_text", original.get("text", "")), language=None)
            st.caption(f"抽取方法：{original.get('extraction_method') or '未标明'}；原文件哈希核验：{original.get('source_file_hash_verified', '未记录')}")
            st.caption("原文对照包含相邻上下文；重新抽取的行号不能直接证明表格单元格的视觉关系。")
        else:
            st.info("原文件对照未完成；入库片段不能据此视为已核验。")
    url = fragment.get("url") or ""
    if url.startswith(("https://", "http://")):
        st.link_button("打开原始来源并人工检查表格", url)
    binding = result.get("binding") or {}
    names = {"metadata_equal": "来源字段一致", "text_equal": "文本一致",
             "normalized_text_equal": "规范化文本一致", "layout_equal": "抽取布局一致",
             "nonwhitespace_characters_equal": "除空白外字符顺序一致",
             "layout_not_verified": "原文件视觉布局尚未核验"}
    st.table([{"检查项": label, "实际结果": str(binding.get(key, "未执行"))} for key, label in names.items()])
    st.caption("登记 URL、企业和文件哈希是来源追踪；它们不证明数值、单位、年份列和口径已核验。")
    if binding.get("nonwhitespace_characters_equal") and binding.get("normalized_text_equal") is False:
        st.warning("虽然除空白外字符顺序一致，严格文本比较仍有差异。不能自动忽略数字之间的空白，也不能据此判为财务事实错误。")
    if result.get("parsed_page_excerpt"):
        with st.expander("登记解析页的相邻上下文"):
            parsed = result["parsed_page_excerpt"]
            _metadata({**fragment, **parsed, "evidence_id": None})
            st.code(parsed.get("raw_text", parsed.get("text", "")), language=None)
    for key, label in (("unit_headers", "单位及表头位置"), ("context_refs", "必要上下文位置")):
        with st.expander(label):
            items = result.get(key) or []
            if not items:
                st.info("本次检查没有登记该类位置；这不证明表头或限定条件不存在。")
            for item in items:
                _metadata({**fragment, **item, "evidence_id": item.get("evidence_id")})
                st.code(item.get("raw_text", item.get("text", "")), language=None)
                if "within_fragment" in item:
                    st.caption(f"是否在原入库片段内：{item['within_fragment']}")
    risks = result.get("risks") or []
    if risks:
        st.dataframe([{"问题类型": risk.get("code"), "判断依据": "实际观察" if risk.get("kind") == "observed" else "启发式提示，待人工确认",
                       "说明": risk.get("message")} for risk in risks], hide_index=True, width="stretch")
    st.caption(f"内容审核状态：{_status(result.get('content_review_status', 'pending'))}；自动文本对照不等于人工审表。")


@st.cache_resource(show_spinner=False)
def _index(root_path, config_stamp, manifest_stamp):
    from enterprise_agent.retrieval import EvidenceIndex
    return EvidenceIndex(Path(root_path))


def _index_for_page(root, configuration):
    manifest = root / configuration.get("index_dir", "data/indexes/current") / "manifest.json"
    return _index(str(root), (root / "config/retrieval.json").stat().st_mtime_ns, manifest.stat().st_mtime_ns)


def _tool_demo(audit, session_id, doc_ids, index, name, arguments, root):
    run = audit.start_run(
        question=f"RAG质量工具演示：{name}", doc_ids=doc_ids, session_id=session_id,
        mode="tool_demo", model_info={"variant": "B-quality", "index_version": index.index_version},
    )
    try:
        if name == "quality_search_evidence":
            result = index.search(doc_ids=doc_ids, **arguments)
        else:
            from enterprise_agent.quality_corpus import CorpusQualityAuditor
            result = CorpusQualityAuditor(root, index=index).compare_evidence(**arguments)
        ok = result.get("ok", True)
        error = result.get("error")
    except (ImportError, OSError, ValueError, RuntimeError):
        ok = False
        error = {"code": "quality_tool_unavailable", "message": "质量检查模块、原文件或索引尚未完成本次操作；没有生成预设原文或改用其他检索模式。"}
        result = {"ok": False, "error": error}
    audit.record_event(run["task_id"], run["session_id"], "tool", name,
                       arguments=arguments, result=result, error=error)
    audit.finish_run(run["task_id"], status="completed" if ok else "tool_error",
                     report={"tool_output": result, "note": "实际质量工具演示，模型调用为零，不是模型运行结果。"},
                     termination_reason="tool_demo_finished", model_calls=0, tool_calls=1, error=error)
    return {**run, "result": result, "mode": "tool_demo", "model_calls": 0,
            "index_version": index.index_version, "doc_ids": list(doc_ids), "arguments": arguments}


def display_query_tools(root, audit, documents, configuration, configuration_error):
    st.markdown("**按条件检索并核对真实证据**")
    st.caption("以下按钮直接执行工具，模型调用为零。检索排名是证据导航，不能证明说法正确。")
    if configuration_error or not configuration:
        st.info("检索配置未就绪（not_run），没有生成预设检索结果。")
        return
    try:
        index = _index_for_page(root, configuration)
    except (ImportError, OSError, ValueError, RuntimeError):
        st.info("现有索引尚不可读取（not_run）。请保留资料并按运行说明重建索引。")
        return
    ids = [document["doc_id"] for document in documents]
    selected = st.multiselect("质量检查的资料范围", ids, default=[value for value in ids if not value.startswith("syn_")],
                              key="quality_documents")
    columns = st.columns(2)
    companies = columns[0].multiselect("质量检查：公司过滤", sorted({document.get("company", "") for document in documents}), key="quality_companies")
    periods = columns[1].multiselect("质量检查：资料覆盖期过滤", sorted({str(document.get("report_period", "")) for document in documents}), key="quality_periods")
    available = st.text_input("质量检查：截至哪天已经发布（YYYY-MM-DD，留空不限）", key="quality_available_on").strip()
    valid_date = True
    if available:
        try:
            valid_date = date.fromisoformat(available).isoformat() == available
        except ValueError:
            valid_date = False
        if not valid_date:
            st.error("可用日期必须为 YYYY-MM-DD。资料覆盖期与发布日期分开过滤。")
    settings = configuration.get("retrieval", {})
    mode = st.selectbox("质量检查：检索模式", ["bm25", "bge", "rrf"],
                        index=["bm25", "bge", "rrf"].index(settings.get("default_mode", "bm25")), key="quality_mode")
    top_k = st.number_input("质量检查：返回片段数", min_value=1, max_value=20,
                            value=int(settings.get("top_k", 5)), key="quality_top_k")
    query = st.text_input("质量检查：查询内容", "研发投入金额及单位", key="quality_query")
    arguments = {"query": query.strip(), "mode": mode, "top_k": int(top_k),
                 "companies": companies or None, "report_periods": periods or None,
                 "available_on": available or None, "rrf_k": int(settings.get("rrf_k", 60)),
                 "candidate_k": max(int(top_k), int(settings.get("candidate_k", 20)))}
    fingerprint = hashlib.sha256(json.dumps({"doc_ids": selected, **arguments}, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    st.caption(f"索引版本：{index.index_version}；页面查询不修改开发集冻结参数。")
    if st.button("质量检查：实际检索", key="quality_search", disabled=not selected or not valid_date or not query.strip()):
        st.session_state.quality_last_search = _tool_demo(audit, st.session_state.ui_session_id, selected, index,
                                                        "quality_search_evidence", arguments, root)
        st.session_state.quality_search_fingerprint = fingerprint
        st.session_state.pop("quality_last_comparison", None)
    previous = st.session_state.get("quality_last_search")
    if not previous:
        st.info("本页尚未执行检索（not_run）。")
        return
    stale = st.session_state.get("quality_search_fingerprint") != fingerprint
    if stale:
        st.warning("查询条件已经变化，下方是上一次条件的结果；请重新检索。")
    st.caption(f"工具任务：{previous['task_id']}；mode=tool_demo；模型调用=0")
    st.json({"本次实际资料范围": previous["doc_ids"], "本次实际查询条件": previous["arguments"]})
    result = previous["result"]
    if not result.get("ok", True):
        st.error(result.get("error", {}).get("message", "工具未完成"))
        return
    results = result.get("results") or []
    st.dataframe([{"排名": item.get("rank"), "公司": item.get("company"), "资料覆盖期": item.get("report_period"),
                   "发布时间": item.get("publication_date"), "PDF页": item.get("pdf_page"), "得分": item.get("score"),
                   "证据 ID": item.get("evidence_id"), "来源版本": item.get("source_version")} for item in results], hide_index=True, width="stretch")
    if not results:
        st.info("在本次条件下未找到证据；不能直接判断事实错误或指标为零。")
        return
    evidence_id = st.selectbox("质量检查：读取并对照证据", [item["evidence_id"] for item in results], key="quality_evidence_id")
    if st.button("质量检查：原文与片段对照", key="quality_compare", disabled=stale or previous["index_version"] != index.index_version):
        st.session_state.quality_last_comparison = _tool_demo(
            audit, st.session_state.ui_session_id, previous["doc_ids"], index,
            "quality_compare_evidence", {"evidence_id": evidence_id, "context_lines": 8, "reextract": True}, root,
        )
    compared = st.session_state.get("quality_last_comparison")
    if compared:
        if compared["arguments"]["evidence_id"] != evidence_id or stale:
            st.warning("下方是上一次片段对照结果，请按当前证据重新检查。")
        if not compared["result"].get("ok", True):
            st.error(compared["result"].get("error", {}).get("message", "原文对照未完成"))
        else:
            display_comparison(compared["result"])


def display_public_evaluation(root):
    st.markdown("**实际检索与 Agent 质量评估**")
    summary = _load(root, "summary.public.json")
    if summary is None:
        st.info("质量评估尚无公开报告（not_run）。旧运行记录继续保留，不自动填入通过率。")
        return
    st.caption(f"评估状态：{_status(summary.get('status', 'not_run'))}；划分：{summary.get('split', '未标明')}；标注审核：{summary.get('annotation_review_status', '未标明')}")
    retrieval = summary.get("retrieval") or {}
    st.write("检索评估：", _status(retrieval.get("status", "not_run")))
    rows = retrieval.get("metrics") or []
    if rows:
        st.dataframe([{"资料子集": SUBSET_LABELS.get(row.get("subset"), row.get("subset")), "模式": row.get("mode"), "k": row.get("k"),
                       "可回答问题数": row.get("answerable_queries"), "支持区间数（分母）": row.get("evidence_denominator"),
                       "完整覆盖 Recall": row.get("recall_complete"), "至少重叠 Recall": row.get("recall_overlap"),
                       "所需证据全部覆盖": row.get("all_evidence_complete")} for row in rows], hide_index=True, width="stretch")
        st.caption("Recall 的分母是该子集中可回答问题标注的支持区间数。没有标注支持区间的证据不足问题另行评估；这些指标不等于 Agent 正确率。")
    with st.expander("本次实际检索配置"):
        configuration = retrieval.get("configuration") or {}
        st.json({key: configuration[key] for key in ("mode", "default_mode", "top_k", "candidate_k", "rrf_k", "retrieval", "index_version", "model", "chunking", "bm25") if key in configuration})
    agent = summary.get("agent") or {}
    st.write("Agent 评估：", _status(agent.get("status", "not_run")))
    rows = agent.get("metrics") or []
    if rows:
        st.dataframe([{"资料子集": SUBSET_LABELS.get(row.get("subset"), row.get("subset")),
                       "检查项": CAPABILITY_LABELS.get(row.get("capability"), row.get("capability")),
                       "适用案例": row.get("eligible_cases"), "已评分": row.get("scored_cases"),
                       "通过": row.get("passed"), "未通过": row.get("failed"), "待人工": row.get("human_pending"),
                       "未运行": row.get("not_run"), "通过率": row.get("rate")} for row in rows], hide_index=True, width="stretch")
    st.caption("只有真实模型调用才能证明 Agent 被实际执行；工具演示与注入测试分别展示，不计为真实模型成绩。")
    for key, label in (("historical_audit", "历史运行模式核对"), ("filter_checks", "过滤条件检查"), ("split_audit", "划分和标签隔离检查")):
        section = summary.get(key) or {}
        with st.expander(label):
            st.write("执行状态：", _status(section.get("status", "not_run")))
            if key == "historical_audit":
                st.dataframe([{name: item.get(name) for name in ("variant", "mode", "attempts", "statuses")}
                              for item in section.get("modes") or []], hide_index=True, width="stretch")
            elif key == "filter_checks":
                st.caption("这些是实际过滤工具检查，不能证明 Agent 已读对数值、口径或表格。")
                st.dataframe([{name: item.get(name) for name in (
                    "case", "retrieval_mode", "available_on", "report_period", "publication_date", "doc_ids",
                    "is_synthetic", "future_result_count", "target_returned", "direct_read_denied", "status", "boundary",
                )} for item in section.get("cases") or []], hide_index=True, width="stretch")
            else:
                checks = section.get("checks") or []
                if isinstance(checks, list):
                    st.dataframe([{name: item[name] for name in ("id", "name", "status", "reason", "mode", "task_id") if name in item}
                                  for item in checks if isinstance(item, dict)], hide_index=True, width="stretch")
                elif isinstance(checks, dict):
                    st.table([{"检查项": name, "实际结果": str(value)} for name, value in checks.items()])
                st.write("实际划分数量：", section.get("counts") or "未记录")
                st.write("跨集共用的公开资料 ID：", section.get("shared_document_ids") or "未记录")
                fingerprint_audit = section.get("fact_fingerprint_audit") or {}
                st.write("事实重复检查状态：", _status(fingerprint_audit.get("status", "not_run")))
                cross = fingerprint_audit.get("cross_split_fact_fingerprints")
                if cross is not None:
                    st.write("跨集重复事实记录数：", len(cross) if isinstance(cross, (list, dict)) else cross)
                for issue in section.get("issues") or []:
                    st.warning(str(issue))
                if section.get("boundary"):
                    st.caption(section["boundary"])
    for limitation in summary.get("limitations") or []:
        st.warning(str(limitation))
    cases = _load(root, "cases.public.json")
    if not cases or not cases.get("cases"):
        st.info("尚无公开的逐案例实际评估记录（not_run）。")
        return
    public_cases = cases["cases"]
    selection = st.selectbox("查看公开的实际错误或不足案例", list(range(len(public_cases))),
                             format_func=lambda value: f"{public_cases[value].get('id', value)} · {public_cases[value].get('category', '未分类')}", key="quality_public_case")
    case = public_cases[selection]
    if case.get("is_synthetic"):
        st.warning("虚构资料案例。人为设置的错误和真实运行失败需分别判断。")
    st.write("任务问题：", case.get("question", "未登记"))
    st.caption(f"任务：{case.get('task_id') or '未运行'}；运行模式：{case.get('mode') or 'not_run'}；状态：{_status(case.get('status', 'not_run'))}")
    capabilities = case.get("capabilities") or {}
    st.table([{"检查项": label, "实际评估": _status((capabilities.get(key) or {}).get("status", "not_run")),
               "说明": (capabilities.get(key) or {}).get("reason", "未记录")} for key, label in CAPABILITY_LABELS.items()])
    observed = case.get("observed_evidence") or []
    if observed:
        st.dataframe([{key: source.get(key) for key in ("evidence_id", "doc_id", "pdf_page", "line_start", "line_end", "source_version")} for source in observed], hide_index=True, width="stretch")
    st.caption("这里只展示评估器公开的结果和实际引用位置，不读取标准答案、金标准证据或评分规则。")


def display_public_probes(root):
    st.markdown("**真实 Agent 的虚构控制案例诊断**")
    report = _load(root, "probes.public.json")
    if report is None:
        st.info("尚无公开的真实 Agent 控制案例诊断（not_run）。")
        return
    st.caption(f"实际执行状态：{_status(report.get('status', 'not_run'))}；数据性质：虚构控制案例；测试集总体正确率：未由这些案例评估。")
    st.warning("这些任务实际调用模型，使用虚构资料。通过仅针对下面列出的确定性检查，不自动确认自由解释，也不计为留出测试集正确率。")
    cases = report.get("cases") or []
    st.dataframe([{"诊断案例": case.get("id"), "任务 ID": case.get("task_id"), "模式": case.get("mode"),
                   "运行状态": case.get("run_status"), "截至可用日期": case.get("available_on") or "不限",
                   "实际读取资料": "、".join(case.get("read_doc_ids") or []), "未来证据数": case.get("future_evidence_count"),
                   "模型调用": case.get("model_calls"), "工具调用": case.get("tool_calls"),
                   "列示检查结果": _status(case.get("status", "not_run")),
                   "人工解释复核": "待人工复核" if case.get("human_review_status", "pending") == "pending" else _status(case.get("human_review_status"))} for case in cases], hide_index=True, width="stretch")
    for case in cases:
        with st.expander(f"实际执行的诊断检查 · {case.get('id', '未标明')}"):
            checks = case.get("checks") or {}
            st.table([{"检查项": PROBE_CHECK_LABELS[key], "实际结果": str(checks[key])}
                      for key in PROBE_CHECK_LABELS if key in checks])
            st.caption(f"可在运行记录中核对任务：{case.get('task_id') or '未登记'}。候选解释仍待人工复核。")


def display_revision(root):
    st.markdown("**内容修订版本与候选复用建议**")
    report = _load(root, "revision_demo.json")
    if report is None:
        st.info("尚无实际修订对照产物（not_run）。没有覆盖原始资料或原索引。")
        return
    revisions = report.get("revisions") or ([report] if report.get("before") else [])
    if not revisions:
        st.info("修订产物尚无已记录的版本（not_run）。")
        return
    selected = st.selectbox("查看实际候选修订版本", list(range(len(revisions))),
                            format_func=lambda value: f"{revisions[value].get('revision_id', value)} · {revisions[value].get('reason', '未登记理由')}", key="quality_revision")
    revision = revisions[selected]
    st.caption(f"运行模式：{report.get('mode', '未标明')}；模型调用：{report.get('model_calls', '未记录')}；审核状态：{_status(revision.get('review_status', 'pending'))}")
    st.caption(f"候选内容：{revision.get('content_id') or '未标明'}；当前原文及索引的有效版本没有由本页更改。")
    if revision.get("scenario_kind") == "simulated_error" or revision.get("is_synthetic") or revision.get("is_simulated_error"):
        st.warning("人为模拟的候选内容修订，仅用于验收版本记录机制，不代表真实资料存在该错误。")
    columns = st.columns(2)
    for column, key, label in ((columns[0], "before", "修订前版本"), (columns[1], "after", "修订后版本")):
        with column:
            value = revision.get(key) or {}
            st.markdown(f"**{label}**")
            if isinstance(value, dict):
                st.caption(f"版本：{value.get('version_id') or value.get('version') or str(revision.get('revision_id', '未登记')) + '/' + key}；哈希：{value.get('sha256') or '未登记'}")
                st.code(value.get("text", value.get("raw_text", "")), language=None)
            elif isinstance(value, str):
                st.code(value, language=None)
    st.write("修订理由：", revision.get("reason") or revision.get("rationale") or "未登记")
    validations = revision.get("actual_validations") or []
    if isinstance(validations, list) and validations:
        st.dataframe([{"版本检查": "修订前" if position == 0 else "修订后" if position == 1 else f"额外检查 {position + 1}",
                       "实际执行": item.get("executed"), "文本与原文相同": item.get("exact_reference_match"),
                       "单位相符": item.get("unit_match"), "限定完整": item.get("context_complete"),
                       "检查通过": item.get("passed"), "方法": item.get("method"),
                       "缺少限定": "；".join(item.get("missing_required_context") or [])}
                      for position, item in enumerate(validations) if isinstance(item, dict)], hide_index=True, width="stretch")
    else:
        st.info("没有登记实际验证结果，不能把修订后文本视为自动通过。")
    candidate = revision.get("candidate_feedback") or {}
    st.caption("以下是候选复用方法，待人工审核，尚未发布为正式长期记忆。")
    if isinstance(candidate, dict):
        for key, label in (("method", "候选方法"), ("conditions", "适用条件"), ("basis", "依据")):
            st.write(f"{label}：", candidate.get(key) or "未登记")
        st.write("待确认事项：", candidate.get("pending") or candidate.get("limitations") or "未登记")
        st.caption(f"候选记录：{candidate.get('candidate_id', '未登记')}；审核状态：{_status(candidate.get('review_status', 'pending'))}；是否入索引：{candidate.get('indexed', '未登记')}；可供 Agent 长期记忆使用：{candidate.get('eligible_for_agent_memory', '未登记')}")
    development = report.get("development_same_type_checks") or []
    if development:
        with st.expander("同类型开发模拟案例的实际复核"):
            st.warning("这些是独立构造的虚构开发案例，仅核验局部检查流程，不能据此声称真实 RAG 正确率提升。")
            st.dataframe([{"案例": item.get("case_id"), "划分": item.get("split"),
                           "修订前通过": (item.get("before_result") or {}).get("passed"),
                           "修订后通过": (item.get("after_result") or {}).get("passed")}
                          for item in development], hide_index=True, width="stretch")


def display_quality_workspace(root, catalog, audit, documents, configuration, configuration_error):
    root = Path(root)
    st.markdown("**RAG 知识质量验收**")
    st.write("检索能否返回片段与片段能否支持结论分别核验。来源登记、文本对照、数值及口径检查、Agent 实际表现各自保留依据。")
    st.caption("真实资料与虚构案例分开统计；未运行和待人工复核不填写为通过。本页不读取评测答案或评分规则。")
    audit_report = _load(root, "corpus_audit.json")
    if audit_report:
        with st.expander("已有语料审计的实际状态"):
            st.write("状态：", _status(audit_report.get("status")) if audit_report.get("status") else "已有实际检查产物，内容仍待人工审核")
            st.caption(f"审计 ID：{audit_report.get('audit_id') or '未标明'}；索引版本：{audit_report.get('index_version') or '未标明'}")
            st.caption("审计仅针对记录中执行的检查；全部内容审核不能由来源数量或检索命中证明。")
            counts = {key: audit_report[key] for key in ("source_documents", "chunks", "source_hash_verified_count", "fragment_span_equal_count", "metadata_equal_count", "risk_counts", "embedding_truncated_chunks") if key in audit_report}
            if counts:
                st.json(counts)
            documents_audited = audit_report.get("documents") or []
            if documents_audited:
                st.dataframe([{"资料": item.get("doc_id"), "公司": item.get("company"),
                               "覆盖期": item.get("report_period"), "发布日期": item.get("publication_date"),
                               "原文件哈希核验": item.get("source_file_hash_verified"), "虚构资料": item.get("is_synthetic"),
                               "内容审核": _status(item.get("content_review_status", "pending"))} for item in documents_audited], hide_index=True, width="stretch")
    else:
        st.info("语料质量审计尚无产物（not_run）。")
    followup = _load(root, "source_comparison_followup.json")
    source_checks = (followup or {}).get("source_page_checks") or (audit_report or {}).get("source_page_checks") or []
    if source_checks:
        with st.expander("已实际复读的原文件页（保留首轮与补查记录）"):
            if followup:
                st.caption("当前展示后续补查产物；首轮审计仍保留。空白差异和表格关系需要分别判断。")
            selected = st.selectbox("查看实际原文件页对照", list(range(len(source_checks))), key="quality_source_check",
                                    format_func=lambda value: f"{source_checks[value].get('fragment', {}).get('doc_id', '')} · PDF页 {source_checks[value].get('fragment', {}).get('pdf_page', '')}")
            display_comparison(source_checks[selected])
    display_query_tools(root, audit, documents, configuration, configuration_error)
    st.divider()
    display_public_evaluation(root)
    display_public_probes(root)
    st.divider()
    display_revision(root)
