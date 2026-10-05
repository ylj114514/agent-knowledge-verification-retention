"""Local UI. Evaluation answers are deliberately outside the page's read paths."""

from __future__ import annotations

import json
import uuid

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
    elif "text" in result:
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
        url = result.get("url") or document.get("url") or ""
        if url.startswith(("http://", "https://")):
            st.link_button("查看此片段的原始来源", url)
        if is_synthetic(result):
            st.warning("模拟资料，企业与事件为虚构。")
        st.code(result["text"], language=None)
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
    st.markdown(render_report_markdown(report))
    with st.expander("核对证据原文与计算记录"):
        st.json({
            "sources": report.get("sources", []),
            "calculation_records": report.get("calculation_records", {}),
        })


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
    st.set_page_config(page_title="企业情报分析实验", page_icon="📄", layout="wide")
    st.title("企业情报分析实验 · 第一阶段")
    st.caption("指定资料分析 · 有出处的事实与计算 · 可复核的运行记录")
    st.info("本阶段没有向量检索和跨会话长期记忆。运行记录用于复核，不作为 Agent 记忆。")
    st.session_state.setdefault("ui_session_id", f"ui-{uuid.uuid4().hex}")
    catalog = DataCatalog(PROJECT_ROOT)
    store = AuditStore(PROJECT_ROOT / "runtime" / "audit.sqlite3")
    documents = document_list(catalog.list_documents())
    ids = [document_id(d) for d in documents]
    labels = {document_id(d): document_label(d) for d in documents}
    try:
        config = load_config(root=PROJECT_ROOT)
        missing = missing_configuration(config)
    except (OSError, ValueError):
        config = ModelConfig()
        missing = ["config/model.json 无法读取或未通过校验"]
        st.error("请检查模型配置文件。密钥应只放在环境变量中；资料与工具演示仍可使用。")
    tabs = st.tabs(["任务工作台", "来源目录", "资料与工具演示", "运行记录", "数据评测规范"])

    with tabs[0]:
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
        preset = st.selectbox("示例任务", ["事实查询", "跨企业比较与计算", "证据不足"])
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
            "运行真实 Agent", type="primary", disabled=bool(missing) or not selected or not question.strip(),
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
                )
        if "last_agent_run" in st.session_state:
            result = st.session_state.last_agent_run
            st.write("任务编号：", result["task_id"])
            st.write("状态：", result["status"], "；终止原因：", result["termination_reason"])
            st.caption(
                f"模型调用 {result['model_calls']} 次；工具调用 {result['tool_calls']} 次。"
            )
            display_report(result.get("report"))
            if result.get("error"):
                st.error(result["error"])

    with tabs[1]:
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

    with tabs[2]:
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

    with tabs[3]:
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
            st.caption(
                f"任务：{record['task_id']}；模型调用 {record['model_calls']} 次；"
                f"工具调用 {record['tool_calls']} 次；终止原因：{record['termination_reason']}"
            )
            if record.get("report"):
                display_report(record["report"])
            if record.get("error"):
                st.error(record["error"])
            with st.expander("查看完整运行记录", expanded=False):
                st.json(exported)
            st.download_button(
                "下载本次运行记录", json.dumps(exported, ensure_ascii=False, indent=2),
                file_name=f"{selected_run}.json", mime="application/json",
            )

    with tabs[4]:
        st.write("模型工具只读取 corpus；测试答案、正确证据和评分标签由独立评估器读取。")
        st.write(
            "训练集用于形成经验，开发集用于调参，测试集用于冻结后的最终评估。"
            "同一事实与计算题的改写按组划分，设置企业或年份留出；本阶段不微调模型。"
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


if __name__ == "__main__":
    main()
