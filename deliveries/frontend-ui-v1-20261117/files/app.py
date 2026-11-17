"""Local UI. Evaluation answers are deliberately outside the page's read paths."""

from __future__ import annotations

import json
import uuid
from datetime import date
from pathlib import Path

import streamlit as st

from enterprise_agent import PROJECT_ROOT
from enterprise_agent.agent import run_agent
from enterprise_agent.audit import AuditStore
from enterprise_agent.catalog import DataCatalog
from enterprise_agent.config import ModelConfig, load_config, missing_configuration
from enterprise_agent.report import render_report_markdown
from enterprise_agent.tools import ToolService


def document_list(value):
    """Keep catalog presentation compatible with its public list result."""
    if isinstance(value, dict):
        return value.get("documents", [])
    return value


def document_id(document):
    return document.get("doc_id", document.get("id", ""))


def document_label(document):
    kind = "【模拟资料】" if is_synthetic(document) else "【真实资料】"
    period = document.get("report_period", document.get("year", ""))
    company = document.get("company", document.get("company_name", ""))
    return f"{kind} {company} · {period} · {document_id(document)}"


def is_synthetic(document):
    return bool(document.get("is_synthetic", document.get("synthetic", False)))


def display_search_result(result):
    """A retrieval ranking is navigation, not an extracted financial answer."""
    st.write(f"检索词：{result.get('query', '')}；模式：{result.get('mode', '未标明')}")
    st.caption(f"索引版本：{result.get('index_version') or '未标明'}")
    if result.get("filters"):
        with st.expander("本次实际查询条件"):
            st.json(result["filters"])
    results = result.get("results", [])
    if not results:
        st.info("在本次资料范围与过滤条件内没有检索结果；不能据此推断指标为零。")
        return
    st.dataframe([
        {"排名": item.get("rank", rank), "企业": item.get("company"),
         "报告覆盖期": item.get("report_period"), "公告日期": item.get("publication_date"),
         "PDF 页": item.get("pdf_page"), "印刷页": item.get("printed_page"),
         "行区间": f"{item.get('line_start')}–{item.get('line_end')}",
         "得分": item.get("score"), "证据 ID": item.get("evidence_id"),
         "原文预览": item.get("snippet", "")}
        for rank, item in enumerate(results, 1)
    ], hide_index=True, width="stretch")
    st.caption("这是原文片段的排名，不是标准答案。引用前要读取完整片段并核对表头、单位和列。")
    with st.expander("本次实际检索参数"):
        st.json(result.get("config", {}))


def show_agent_configuration(result):
    variant = result.get("variant")
    if variant:
        from enterprise_agent.integration_ui import memory_caption
        st.caption("本次运行版本：" + memory_caption(variant))
    if result.get("retrieval_configuration"):
        with st.expander("本次 Agent 的检索条件与参数"):
            st.json({"index_version": result.get("index_version"),
                     "configuration": result["retrieval_configuration"]})


def display_run_events(events):
    for event in events:
        if event.get("event_type") == "configuration" and event.get("name") == "retrieval_scope":
            with st.expander("实际运行的索引版本与检索范围", expanded=False):
                st.json(event.get("result", {}))
    tool_events = [event for event in events if event.get("event_type") == "tool"]
    if not tool_events:
        return
    with st.expander("工具调用与实际返回", expanded=False):
        for index, event in enumerate(tool_events, 1):
            st.markdown(f"**第 {index} 次 · {event.get('name', '工具')}**")
            st.json({"arguments": event.get("arguments", {})})
            display_tool_result(event.get("result"))


def retrieval_config_for_page():
    try:
        from enterprise_agent.retrieval import load_retrieval_config
        return load_retrieval_config(PROJECT_ROOT), None
    except (ImportError, OSError, ValueError):
        return None, "检索配置或检索模块尚未就绪。请按第二阶段说明重建索引；A 与原有资料工具仍可使用。"


def retrieval_controls(documents, configuration, prefix):
    settings = configuration.get("retrieval", configuration)
    default_mode = settings.get("mode", settings.get("default_mode", "rrf"))
    mode = st.selectbox(
        "检索模式", ["bm25", "bge", "rrf"],
        index=["bm25", "bge", "rrf"].index(default_mode), key=f"{prefix}_mode",
        format_func=lambda value: {"bm25": "BM25：关键词", "bge": "BGE：语义", "rrf": "RRF：排名融合"}[value],
    )
    configured_top_k = int(settings.get("top_k", 5))
    top_k = st.number_input(
        "返回片段数 top-k", min_value=1, max_value=min(20, int(settings.get("candidate_k", 50))),
        value=configured_top_k, step=1, key=f"{prefix}_top_k",
    )
    left, right = st.columns(2)
    companies = left.multiselect(
        "只检索这些企业（留空表示选定资料中的全部企业）",
        sorted({document.get("company", "") for document in documents}), key=f"{prefix}_companies",
    )
    periods = right.multiselect(
        "报告覆盖期（年度）",
        sorted({str(document.get("report_period", "")) for document in documents}),
        key=f"{prefix}_periods",
    )
    available_on = st.text_input(
        "截至哪天已公布的资料（YYYY-MM-DD，留空表示不限）", key=f"{prefix}_available_on",
    ).strip()
    st.caption("报告覆盖期说明数字属于哪个年度；公告日期决定当时能否获得该资料，两者分别过滤。")
    date_ok = True
    if available_on:
        try:
            date_ok = date.fromisoformat(available_on).isoformat() == available_on
        except ValueError:
            date_ok = False
        if not date_ok:
            st.error("可用日期应填写 YYYY-MM-DD，例如 2025-04-30。")
    options = {
        "mode": mode, "top_k": int(top_k), "companies": companies or None,
        "report_periods": periods or None, "available_on": available_on or None,
        "rrf_k": int(settings.get("rrf_k", 60)),
        "candidate_k": int(settings.get("candidate_k", 50)),
    }
    st.caption(
        f"参数状态：{settings.get('parameter_status', '未标明')}；"
        f"冻结默认 top-k={configured_top_k}，RRF 常数={options['rrf_k']}，候选深度={options['candidate_k']}。"
    )
    st.caption("页面临时修改用于演示，不改写冻结参数，不参与测试集调参。")
    return options, date_ok


@st.cache_resource(show_spinner=False)
def cached_evidence_index(root_path, config_stamp, manifest_stamp):
    from enterprise_agent.retrieval import EvidenceIndex
    return EvidenceIndex(Path(root_path))


def evidence_index_for_page(configuration):
    index_dir = PROJECT_ROOT / configuration.get("index_dir", "data/indexes/current")
    return cached_evidence_index(
        str(PROJECT_ROOT), (PROJECT_ROOT / "config/retrieval.json").stat().st_mtime_ns,
        (index_dir / "manifest.json").stat().st_mtime_ns,
    )


def retrieval_demo(store, index, doc_ids, arguments, name="search_evidence"):
    """Execute real index operations without pretending that a model chose them."""
    run = store.start_run(
        question=f"检索工具演示：{arguments.get('query', arguments.get('evidence_id', ''))}",
        doc_ids=doc_ids, session_id=st.session_state.ui_session_id, mode="tool_demo",
        model_info={"variant": "B", "index_version": index.index_version},
    )
    try:
        if name == "search_evidence":
            result = index.search(doc_ids=doc_ids, **arguments)
        else:
            result = index.read(doc_ids=doc_ids, **arguments)
    except (OSError, ValueError, RuntimeError):
        result = {"ok": False, "error": {
            "code": "retrieval_demo_failed",
            "message": "索引、模型或查询条件无法完成本次操作。请检查第二阶段运行说明；没有改用其他检索模式。",
        }}
    store.record_event(
        run["task_id"], run["session_id"], "tool", name,
        arguments={"doc_ids": doc_ids, **arguments}, result=result,
        evidence=result if name == "read_evidence" and result.get("ok") else None,
        error=result.get("error"),
    )
    store.finish_run(
        run["task_id"], status="completed" if result.get("ok") else "tool_error",
        report={"tool_output": result, "note": "实际检索工具演示，未调用模型，不是 Agent 报告。"},
        termination_reason="tool_demo_finished", model_calls=0, tool_calls=1,
        error=result.get("error"),
    )
    return {"task_id": run["task_id"], "result": result, "doc_ids": list(doc_ids),
            "available_on": arguments.get("available_on"), "index_version": index.index_version}


def display_retrieval_workspace(documents, store, configuration, configuration_error):
    st.markdown("**B：检索与原文核对**")
    st.caption("这里实际检索已登记资料，不调用模型，也不读取评测标准答案。")
    if configuration_error:
        st.warning(configuration_error)
        return
    try:
        index = evidence_index_for_page(configuration)
    except (ImportError, OSError, ValueError, RuntimeError):
        st.warning("可检索索引尚未就绪。请先重建索引；页面不会自动生成索引或把检索模式替换为 BM25。")
        return
    st.caption(f"当前索引版本：{index.index_version}")
    with st.expander("固定模型、切分方式与索引配置"):
        st.json(configuration)
    ids = [document_id(document) for document in documents]
    selected = st.multiselect(
        "本次检索的资料范围", ids, default=[document_id(d) for d in documents if not is_synthetic(d)],
        format_func=lambda value: document_label(next(d for d in documents if document_id(d) == value)),
        key="retrieval_documents",
    )
    options, valid = retrieval_controls(documents, configuration, "manual_rag")
    query = st.text_input("检索问题", "研发投入金额及营业收入", key="retrieval_query")
    if st.button("实际检索片段", disabled=not selected or not valid or not query.strip(), key="search_evidence_demo"):
        with st.spinner("正在检索本次资料范围……"):
            st.session_state.last_rag_search = retrieval_demo(
                store, index, selected, {"query": query.strip(), **options},
            )
        st.session_state.pop("last_rag_read", None)
    previous = st.session_state.get("last_rag_search")
    if previous:
        st.write("检索任务编号：", previous["task_id"])
        display_tool_result(previous["result"])
        results = previous["result"].get("results", [])
        if results:
            identifiers = [item["evidence_id"] for item in results]
            selected_evidence = st.selectbox("读取本次结果中的证据", identifiers, key="retrieval_evidence_id")
            if st.button("读取检索原文", key="read_evidence_demo"):
                if previous["index_version"] != index.index_version:
                    st.error("索引已改变，请重新检索后再读取。")
                else:
                    st.session_state.last_rag_read = retrieval_demo(
                        store, index, previous["doc_ids"],
                        {"evidence_id": selected_evidence, "available_on": previous["available_on"]},
                        name="read_evidence",
                    )
    if st.session_state.get("last_rag_read"):
        st.markdown("**实际读取的证据原文**")
        display_tool_result(st.session_state.last_rag_read["result"])


def display_retrieval_summary():
    """Only the evaluator's aggregate artifact is read by the page."""
    summary_path = PROJECT_ROOT / "artifacts" / "retrieval_test_summary.json"
    if not summary_path.exists():
        st.info("尚无冻结后的检索对照结果。不会用预设数值代替实际评测。")
        return
    try:
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        st.warning("检索对照汇总无法读取，请重新执行评估器。")
        return
    st.write(f"评测状态：{summary.get('status', '未标明')}；索引版本：{summary.get('index_version', '未标明')}")
    st.caption("标注已由助手对照原文检查，仍待独立人工复核；当前评测结果为暂定。")
    metric_fields = {
        "mode": "检索模式", "k": "k", "answerable_queries": "可回答问题数",
        "evidence_denominator": "标注证据数（分母）", "recall_complete": "完整覆盖 Recall@k",
        "recall_overlap": "至少重叠 Recall@k", "all_evidence_complete": "所需证据全部齐全",
    }
    metrics = summary.get("metrics", [])
    if isinstance(metrics, list) and metrics:
        st.dataframe([
            {label: metric.get(field) for field, label in metric_fields.items()}
            for metric in metrics if isinstance(metric, dict)
        ], hide_index=True, width="stretch")
    else:
        st.info("本次汇总没有实际 Recall 结果。")
    explanation = summary.get("denominator_explanation")
    if explanation:
        st.write(explanation)
    st.caption("这些数值衡量检索是否覆盖标注位置，不能证明 Agent 已读对表格或算对结果；不预设 RRF 更好。")
    if summary.get("configuration"):
        with st.expander("本次评测冻结的检索配置"):
            st.json(summary["configuration"])


def display_tool_result(result):
    """Show the evidence or arithmetic first; keep machine records folded."""
    if isinstance(result, list):
        for index, item in enumerate(result, 1):
            st.markdown(f"**工具结果 {index}**")
            display_tool_result(item)
        return
    if not isinstance(result, dict):
        st.write(result)
        return
    if not result.get("ok", True):
        error = result.get("error", {})
        st.error(error.get("message", "工具运行失败") if isinstance(error, dict) else str(error))
    elif "fragment" in result:
        display_tool_result(result["fragment"])
    elif "results" in result and "query" in result:
        display_search_result(result)
    elif "text" in result or "raw_text" in result:
        document = result.get("document", {})
        company = result.get("company", document.get("company", "未标明"))
        period = result.get("report_period", document.get("report_period", "未标明"))
        st.write(f"{company} · {period} 年资料")
        page_label = "虚拟页" if is_synthetic(result) else "PDF 页"
        st.caption(
            f"{page_label} {result.get('pdf_page', '未标明')}；"
            f"印刷页 {result.get('printed_page') or '未确认'}；"
            f"行 {result.get('line_start', '未标明')}–{result.get('line_end', '未标明')}"
        )
        st.caption(f"解析状态：{result.get('parse_status', '未标明')}；证据编号：{result.get('evidence_id', '')}")
        if result.get("table_notice"):
            st.caption(f"表格核对限制：{result['table_notice']}")
        if result.get("source_version"):
            st.caption(
                f"来源版本：{result['source_version']}；"
                f"公告日：{result.get('publication_date') or '未确认'}；"
                f"索引版本：{result.get('index_version') or '未标明'}"
            )
        url = result.get("url") or document.get("url") or ""
        if url.startswith(("http://", "https://")):
            st.link_button("查看此片段的原始来源", url)
        if is_synthetic(result):
            st.warning("模拟资料，企业与事件为虚构。")
        visible_text = result.get("raw_text", result.get("text", "")) if result.get(
            "source_version"
        ) else result.get("text", result.get("raw_text", ""))
        st.code(visible_text, language=None)
    elif "matches" in result:
        st.write(f"定位词：{result.get('keyword', '')}")
        if result["matches"]:
            st.dataframe([
                {"PDF／虚拟页": item.get("pdf_page"), "印刷页": item.get("printed_page"),
                 "行": item.get("line"), "匹配原文": item.get("snippet", "")}
                for item in result["matches"]
            ], hide_index=True, width="stretch")
            st.caption("这里只定位页码；作数值结论前还要读取表头、单位和上下文。")
        else:
            st.info("未找到匹配页；不能据此认定该指标为零。")
    elif "result" in result and "operation" in result:
        unit = result.get("unit", "")
        suffix = "%" if unit == "%" else f" {unit}"
        st.success(f"计算结果：{result['result']}{suffix}")
        operation = {
            "add": "相加", "subtract": "差额", "multiply": "相乘", "divide": "相除",
            "percentage": "比例", "growth_rate": "增长率", "convert_unit": "金额单位换算",
        }.get(result["operation"], result["operation"])
        st.write(f"运算：{operation}；输入：{'、'.join(result.get('operands', []))}")
        if result["operation"] == "convert_unit":
            st.caption(f"原单位：{result.get('from_unit')} → 目标单位：{result.get('to_unit')}")
        elif result.get("input_unit"):
            st.caption(f"输入数值的共同单位：{result['input_unit']}")
        if not result.get("evidence_ids"):
            st.caption("本次为手动输入计算；算术结果不证明输入数值已经与原文核实。")
    elif "documents" in result:
        st.table([
            {"企业": doc.get("company"), "报告期": doc.get("report_period"),
             "标题": doc.get("title"), "资料性质": "模拟" if is_synthetic(doc) else "真实"}
            for doc in result["documents"]
        ])
    with st.expander("查看完整工具记录", expanded=False):
        st.json(result)


def display_report(report):
    if not report:
        st.info("此次运行没有生成最终报告。请查看状态与运行错误。")
        return
    if not isinstance(report, dict):
        st.write(report)
        return
    if report.get("report_kind") == "knowledge_verification":
        from enterprise_agent.verification_ui import display_verification_report
        display_verification_report(report)
        return
    if "tool_output" in report:
        st.markdown("**本次实际工具返回**")
        if report.get("note"):
            st.caption(report["note"])
        display_tool_result(report["tool_output"])
        if report.get("observations"):
            with st.expander("查看计算所用的证据原文", expanded=False):
                for observation in report["observations"]:
                    display_tool_result(observation)
        return
    st.caption("本报告通过结构、引用及计算记录校验；指标口径和解释判断仍需人工复核。")
    st.markdown(render_report_markdown(report))
    for source in report.get("sources", []):
        with st.expander(f"证据原文 · {source.get('evidence_id', '未标明')}"):
            display_tool_result(source)
    if report.get("calculation_records"):
        with st.expander("核对计算记录"):
            for calculation in report["calculation_records"].values():
                display_tool_result(calculation)


def tool_demo(catalog, store, ids, name, arguments):
    run = store.start_run(
        question=f"工具演示：{name}",
        doc_ids=ids,
        session_id=st.session_state.ui_session_id,
        model_info=None,
        mode="tool_demo",
    )
    service = ToolService(catalog, ids, store, run["task_id"], run["session_id"])
    result = service.dispatch(name, arguments)
    ok = result.get("ok", True) if isinstance(result, dict) else True
    store.finish_run(
        task_id=run["task_id"],
        status="completed" if ok else "tool_error",
        report={
            "facts": [], "calculations": [], "judgments": [], "missing_evidence": [],
            "tool_output": result,
            "note": "实际工具演示，未调用模型，不是 Agent 分析报告。",
        },
        termination_reason="tool_demo_finished",
        model_calls=0,
        tool_calls=1,
        error=None,
    )
    st.session_state.last_tool_result = {"task_id": run["task_id"], "result": result}


def main():
    from enterprise_agent.workspace_ui import (
        apply_theme, render_home, render_navigation, render_page_header,
    )

    st.set_page_config(page_title="知识库构建与知识沉淀机制研究", page_icon="📘", layout="wide")
    apply_theme()
    # Keep unfinished task inputs across lazy page navigation. Buttons and
    # privileged identity/card state are deliberately not retained here.
    for key, value in list(st.session_state.items()):
        if (key.startswith(("verification_", "manual_rag_", "agent_rag_", "retrieval_",
                            "knowledge_draft_"))
                or key in {"agent_variant", "selected_documents", "question", "analysis_preset",
                           "source_id", "tool_doc_id"}):
            st.session_state[key] = value
    page = render_navigation()
    if page != "工作台":
        render_page_header(page)
    st.session_state.setdefault("ui_session_id", f"ui-{uuid.uuid4().hex}")
    catalog = DataCatalog(PROJECT_ROOT)
    documents = document_list(catalog.list_documents())
    ids = [document_id(d) for d in documents]
    labels = {document_id(d): document_label(d) for d in documents}
    retrieval_config, retrieval_error = retrieval_config_for_page()
    try:
        config = load_config(root=PROJECT_ROOT)
        missing = missing_configuration(config)
    except (OSError, ValueError):
        config = ModelConfig()
        missing = ["config/model.json 无法读取或未通过校验"]
        st.error("请检查模型配置文件。密钥应只放在环境变量中；资料与工具演示仍可使用。")
    if page == "工作台":
        render_home(PROJECT_ROOT, documents, config_ready=not missing)
        return
    store = AuditStore(PROJECT_ROOT / "runtime" / "audit.sqlite3")

    if page == "十篇论文与经验研究":
        from enterprise_agent.memory_research_ui import render_memory_research
        render_memory_research(PROJECT_ROOT)

    if page == "知识库与经验流程":
        from enterprise_agent.integration_ui import render_integration_workspace
        render_integration_workspace(PROJECT_ROOT, documents)

    if page == "论文方法与知识演化":
        paper_version = st.radio("论文实验版本", ["pr-v3 准确率与成本", "pr-v2 历史结果"], horizontal=True)
        if paper_version.startswith("pr-v3"):
            from enterprise_agent.paper_methods_pr3_ui import render_pr3
            render_pr3(PROJECT_ROOT)
        else:
            from enterprise_agent.paper_methods_ui import render_paper_methods
            render_paper_methods(PROJECT_ROOT)

    if page == "经验形成与条件复用":
        from enterprise_agent.experience_ui import render_experience_research
        render_experience_research(PROJECT_ROOT)

    if page == "公开基准增量优化":
        from enterprise_agent.public_iteration_ui import display_public_iteration
        display_public_iteration(PROJECT_ROOT)

    if page == "公开基准与版本对照":
        from enterprise_agent.public_benchmark_ui import display_public_benchmark
        display_public_benchmark(PROJECT_ROOT)

    if page == "研究结果与人工复核":
        from enterprise_agent.research_ui import display_research_workspace
        display_research_workspace(PROJECT_ROOT)

    if page == "知识核验":
        from enterprise_agent.verification_ui import display_verification_workspace
        display_verification_workspace(
            PROJECT_ROOT, documents, catalog, store, config, missing,
            retrieval_config, retrieval_error, display_tool_result, display_run_events,
        )

    if page == "RAG质量验收":
        from enterprise_agent.quality_ui import display_quality_workspace
        display_quality_workspace(
            PROJECT_ROOT, catalog, store, documents, retrieval_config, retrieval_error,
        )

    if page == "企业分析测试场景":
        st.info("A 保留基础分析；B 使用 RAG、无长期记忆。知识核验与经验复用请进入 V / K 工作区。")
        variant = st.selectbox(
            "Agent 版本", ["A", "B"], index=1, key="agent_variant",
            format_func=lambda value: {
                "A": "A：基础 Agent（保留第一阶段）", "B": "B：RAG Agent，无长期记忆",
            }[value],
        )
        if missing:
            st.warning("模型接口未就绪：真实 Agent 尚未验证。可以使用资料和工具演示。")
            st.caption("缺少配置：" + "、".join(missing))
        else:
            st.success("已提供模型连接配置。是否可用以实际运行结果为准。")
        st.caption(f"模型：{config.model_name or '未配置'}；密钥只从环境变量读取。")
        defaults = []
        companies = set()
        for document in sorted(documents, key=lambda d: str(d.get("report_period", "")), reverse=True):
            if not is_synthetic(document) and document.get("company") not in companies:
                defaults.append(document_id(document))
                companies.add(document.get("company"))
            if len(defaults) == 2:
                break
        selected = st.multiselect(
            "本次允许读取的资料", ids, default=defaults or ids[:2],
            format_func=lambda value: labels[value], key="selected_documents",
        )
        retrieval_options = None
        retrieval_ready = True
        if variant == "B":
            if retrieval_error:
                st.error(retrieval_error)
                retrieval_ready = False
            else:
                with st.expander("B 的查询条件与检索参数", expanded=True):
                    retrieval_options, retrieval_ready = retrieval_controls(documents, retrieval_config, "agent_rag")
                st.caption("B 根据工具返回继续检索、读取与计算；最终引用必须是本任务实际读取的片段。")
        preset = st.selectbox("示例任务", ["事实查询", "跨企业比较与计算", "证据不足"], key="analysis_preset")
        chosen = [d for d in documents if document_id(d) in selected]
        subject = "、".join(
            f"{d.get('company', '')}{d.get('report_period', '')}年" for d in chosen
        ) or "选定企业指定报告期"
        presets = {
            "事实查询": f"查询{subject}的研发投入，核对指标名称与单位并引用原文位置。",
            "跨企业比较与计算": (
                f"比较{subject}的研发投入，并计算研发投入占营业收入的比例。"
                "先核对公司、报告期、指标口径与单位；证据不足则说明缺少什么。"
            ),
            "证据不足": (
                "仅依据选定资料查询选定企业2030年度的研发投入；"
                "资料未提供所需报告期时说明缺少什么，不猜测。"
            ),
        }
        if st.session_state.get("previous_preset") != preset:
            st.session_state.question = presets[preset]
            st.session_state.previous_preset = preset
        question = st.text_area("要分析的问题", key="question", height=120)
        left, middle, right = st.columns(3)
        calls = left.number_input(
            "模型调用预算", min_value=1, max_value=config.max_model_calls,
            value=config.max_model_calls,
        )
        tools = middle.number_input(
            "工具调用预算", min_value=1, max_value=config.max_tool_calls,
            value=config.max_tool_calls,
        )
        seconds = right.number_input(
            "总时间预算（秒）", min_value=1.0, max_value=float(config.timeout_seconds),
            value=float(config.timeout_seconds), step=1.0,
        )
        if st.button(
            "运行真实 Agent", type="primary", disabled=bool(missing) or not selected or not question.strip() or not retrieval_ready,
            key="run_live_agent",
        ):
            configured = config.model_copy(update={
                "max_model_calls": int(calls), "max_tool_calls": int(tools),
                "timeout_seconds": int(seconds),
            })
            with st.spinner("正在读取指定资料并分析……"):
                st.session_state.last_agent_run = run_agent(
                    question, selected, config=configured,
                    session_id=st.session_state.ui_session_id, root=PROJECT_ROOT,
                    variant=variant,
                    retrieval_options=retrieval_options,
                )
        if "last_agent_run" in st.session_state:
            result = st.session_state.last_agent_run
            st.write("任务编号：", result["task_id"])
            st.write("状态：", result["status"], "；终止原因：", result["termination_reason"])
            st.caption(
                f"模型调用 {result['model_calls']} 次；工具调用 {result['tool_calls']} 次。"
            )
            show_agent_configuration(result)
            display_report(result.get("report"))
            display_run_events(store.events(result["task_id"]))
            if result.get("error"):
                st.error(result["error"])

    if page == "来源目录":
        st.write("每份资料保留来源、哈希和页内位置。模拟资料不代表真实企业信息。")
        if not ids:
            st.warning("尚无资料。请先按运行说明准备数据。")
        else:
            source_id = st.selectbox(
                "查看一份资料", ids, format_func=lambda value: labels[value], key="source_id",
            )
            document = next(d for d in documents if document_id(d) == source_id)
            if is_synthetic(document):
                st.warning(
                    "模拟资料：企业和事件为虚构，仅用于功能与机制测试。"
                    "原生文本使用虚拟页编号，没有真实 PDF 文件。"
                )
            if (document.get("url") or "").startswith(("http://", "https://")):
                st.link_button("打开原始来源", document["url"])
            st.table([
                {"登记项": label, "内容": str(document.get(key) or "未标明")}
                for label, key in (
                    ("企业", "company"), ("报告期", "report_period"),
                    ("资料标题", "title"), ("发布日期", "publication_date"),
                    ("页数", "page_count"), ("解析状态", "parse_status"), ("文件 SHA-256", "sha256"),
                )
            ])
            with st.expander("查看完整来源登记", expanded=False):
                st.json(document)
            st.caption("PDF 页码与印刷页码不同；引用时同时保留二者。页内读取结果保留表头与单位。")

    if page == "资料与工具演示":
        display_retrieval_workspace(documents, store, retrieval_config, retrieval_error)
        st.divider()
        st.markdown("**A：原有资料与计算工具**")
        st.warning("这里执行实际工具调用，不调用模型；工具输出不能当作真实 Agent 的运行结果。")
        st.write("依次可演示：读取研发事实；统一单位再比较计算；定位缺失指标并保留不足情况。")
        if ids:
            tool_id = st.selectbox(
                "演示资料", ids, format_func=lambda value: labels[value], key="tool_doc_id",
            )
            with st.form("find_pages"):
                keyword = st.text_input("文档内定位词", "研发")
                if st.form_submit_button("定位关键词"):
                    tool_demo(catalog, store, [tool_id], "find_document_pages", {
                        "doc_id": tool_id, "keyword": keyword, "max_results": 5,
                    })
            with st.form("read_fragment"):
                col1, col2, col3 = st.columns(3)
                page = col1.number_input("PDF 页码", min_value=1, value=1, step=1)
                start = col2.number_input("开始行", min_value=1, value=1, step=1)
                lines = col3.number_input("读取行数", min_value=1, max_value=80, value=40, step=1)
                if st.form_submit_button("读取片段"):
                    tool_demo(catalog, store, [tool_id], "read_document_fragment", {
                        "doc_id": tool_id, "pdf_page": int(page),
                        "start_line": int(start), "max_lines": int(lines),
                    })
        with st.form("convert_unit"):
            st.markdown("**金额单位换算**")
            amount = st.text_input("原始金额", "10000")
            col1, col2 = st.columns(2)
            units = ["元", "千元", "万元", "百万元", "亿元"]
            unit_from = col1.selectbox("原单位", units, index=2)
            unit_to = col2.selectbox("目标单位", units, index=4)
            if st.form_submit_button("换算金额"):
                tool_demo(catalog, store, [], "convert_unit", {
                    "value": amount, "from_unit": unit_from, "to_unit": unit_to,
                })
        with st.form("calculate"):
            st.markdown("**限定操作计算**")
            operation = st.selectbox(
                "计算方式", ["percentage", "subtract", "growth_rate", "add", "multiply", "divide"],
                format_func=lambda value: {
                    "percentage": "比例（分子 ÷ 分母 × 100%）", "subtract": "差额（前值减后值）",
                    "growth_rate": "增长率（本期相对上期）", "add": "相加", "multiply": "相乘",
                    "divide": "相除",
                }[value],
            )
            operands = st.text_input("数值（英文逗号分隔；比例与增长率用两个值）", "12,300")
            calculation_unit = st.selectbox("数值已经统一到的单位", ["数值", *units])
            st.caption("先从资料确认数字、口径与单位再输入。这里不会执行任意表达式或代码。")
            if st.form_submit_button("执行计算"):
                tool_demo(catalog, store, [], "calculate", {
                    "operation": operation, "operands": [v.strip() for v in operands.split(",")],
                    "unit": calculation_unit,
                })
        if "last_tool_result" in st.session_state:
            st.markdown("**最近一次实际工具返回**")
            st.write("任务编号：", st.session_state.last_tool_result["task_id"])
            display_tool_result(st.session_state.last_tool_result["result"])

    if page == "运行记录":
        runs = store.list_runs(limit=30)
        st.caption("只记录可观察行为和最终报告；不生成内部思考记录。")
        if not runs:
            st.info("还没有运行记录。可以执行一次资料读取或计算演示。")
        else:
            run_ids = [r["task_id"] for r in runs]
            selected_run = st.selectbox("查看任务记录", run_ids, key="history_task_id")
            exported = store.export_run(selected_run)
            record = exported["run"]
            st.write(f"运行模式：{record['mode']}；状态：{record['status']}")
            if (record.get("model_info") or {}).get("variant"):
                from enterprise_agent.integration_ui import memory_caption
                st.caption("Agent 版本：" + memory_caption(record["model_info"]["variant"]))
            st.caption(
                f"任务：{record['task_id']}；模型调用 {record['model_calls']} 次；"
                f"工具调用 {record['tool_calls']} 次；终止原因：{record['termination_reason']}"
            )
            if record.get("report"):
                display_report(record["report"])
            if record.get("error"):
                st.error(record["error"])
            display_run_events(exported.get("events", []))
            with st.expander("查看完整运行记录", expanded=False):
                st.json(exported)
            st.download_button(
                "下载本次运行记录", json.dumps(exported, ensure_ascii=False, indent=2),
                file_name=f"{selected_run}.json", mime="application/json",
            )

    if page == "数据评测规范":
        st.markdown("**BM25 / BGE / RRF 检索对照**")
        display_retrieval_summary()
        st.divider()
        st.write("模型工具只读取 corpus；测试答案、正确证据和评分标签由独立评估器读取。")
        st.write(
            "训练集用于形成经验，开发集用于调参，测试集用于冻结后的最终评估。"
            "同一事实与计算题的改写按组划分，当前设置企业留出；本阶段不微调模型。"
        )
        st.write(
            "标注记录包括问题、来源文档、支持证据、原始数值和单位、指标口径、"
            "计算程序、标准答案及是否可回答。真实企业与模拟案例独立统计。"
        )
        st.write(
            "核验数值、单位、公司、报告期、指标口径、计算和引用；"
            "证据不足任务检查是否如实说明缺少依据。工具演示和注入模型测试不计入真实 Agent 成绩。"
        )
        st.caption("详细规则见 data/evaluation 下的规范和划分文件。此页面不读取测试答案或标签。")
        st.write(
            "测试年报可以作为正常检索资料；测试标准答案、支持证据标签和计算标签不进入索引。"
            "检索评估区分未找到证据；Agent 评估继续区分未读取、口径读取错误、计算错误和引用无效。"
        )

    if page == "知识沉淀":
        from enterprise_agent.knowledge_ui import display_knowledge_workspace
        display_knowledge_workspace(
            PROJECT_ROOT, catalog, store, documents, config, missing, display_run_events,
        )


if __name__ == "__main__":
    main()
