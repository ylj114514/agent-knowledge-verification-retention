"""Presentation-only research workspace; no model calls or knowledge publication."""

from __future__ import annotations

import sqlite3
from collections import Counter
from html import escape

import streamlit as st

from enterprise_agent.integration_ui import workflow_snapshot


PAGE_GROUPS = {
    "研究总览": ("工作台", "知识库与经验流程"),
    "知识库": ("来源目录", "资料与工具演示", "RAG质量验收", "知识核验"),
    "知识沉淀": ("知识沉淀", "经验形成与条件复用"),
    "实验与论文": (
        "十篇论文与经验研究", "论文方法与知识演化", "公开基准与版本对照",
        "公开基准增量优化", "研究结果与人工复核",
    ),
    "记录与规范": ("运行记录", "数据评测规范", "企业分析测试场景"),
}

_DESCRIPTIONS = {
    "工作台": "查看资料、任务与候选记录，从这里进入每一个研究环节。",
    "知识库与经验流程": "沿着来源、任务、候选与复用，检查每一步实际留下的记录。",
    "来源目录": "检查原始来源、报告期与文件登记，保留可回查的出处。",
    "资料与工具演示": "读取原文片段，观察检索与限定计算工具的实际返回。",
    "RAG质量验收": "检查解析、检索和证据定位，区分工程检查与内容核实。",
    "知识核验": "围绕具体说法回查原文，记录证据、判断与尚未解决的问题。",
    "知识沉淀": "管理候选、验证与审核，使每条可复用经验有依据、有条件。",
    "经验形成与条件复用": "观察经验如何形成，以及在新任务中是否适用、是否执行。",
    "十篇论文与经验研究": "连接论文原文、研究问题与当前经验机制，保留证据边界。",
    "论文方法与知识演化": "查看方法实验和历史版本，按实际记录比较知识变化。",
    "公开基准与版本对照": "查看公开基准、实验版本与实际结果，核对可比较的范围。",
    "公开基准增量优化": "追踪增量实验和版本差异，保留开发选择与最终评估的边界。",
    "研究结果与人工复核": "回看研究记录、来源检查与人工复核，明确各类验证的范围。",
    "运行记录": "按任务回查运行模式、工具调用和最终报告。",
    "数据评测规范": "查看数据划分、检索对照与评估规则，保持资料和答案标签隔离。",
    "企业分析测试场景": "在企业资料任务中保留 A / B 对照，检查检索与计算的实际过程。",
}

PAGE_META = {
    page: {"group": group, "title": page, "description": _DESCRIPTIONS[page],
           "index": index + 1}
    for group, pages in PAGE_GROUPS.items()
    for index, page in enumerate(pages)
}

_THEME = """
<style>
:root { --kn-ink:#162c4e; --kn-blue:#2458a6; --kn-muted:#62738a;
        --kn-line:#dde5ef; --kn-surface:#f3f6fb; }
.stApp { background:var(--kn-surface); color:var(--kn-ink); }
html, body, [class*="css"], .stApp {
  font-family:Inter,"Segoe UI","Microsoft YaHei",sans-serif;
}
[data-testid="stHeader"] { background:rgba(243,246,251,.94); }
[data-testid="stMainBlockContainer"] {
  max-width:1480px; padding:4rem 2.5rem 3rem;
}
[data-testid="stMain"] h1 { color:#142c50; font-size:2rem; font-weight:750;
  letter-spacing:-.055rem; padding-top:0; padding-bottom:.15rem; }
[data-testid="stMain"] h2 { color:#16345d; font-size:1.32rem; font-weight:700; }
[data-testid="stMain"] h3 { color:#16345d; font-size:1.06rem; font-weight:700; }
[data-testid="stCaptionContainer"] { color:var(--kn-muted); }
[data-testid="stSidebar"] {
  background:linear-gradient(170deg,#152e52 0%,#102542 65%,#132c4f 100%);
  border-right:1px solid #19385f;
}
[data-testid="stSidebarContent"] { padding-top:1.15rem; }
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
[data-testid="stSidebar"] [data-testid="stWidgetLabel"] p {
  color:#dbe6f6;
}
[data-testid="stSidebar"] [data-testid="stSelectbox"] [data-baseweb="select"] > div {
  background:#203e65; border-color:#3b577c; color:#f1f6ff;
}
[data-testid="stSidebar"] [data-baseweb="select"] svg { fill:#dce8f7; }
[data-testid="stSidebar"] [role="radiogroup"] { gap:.38rem; }
[data-testid="stSidebar"] label[data-baseweb="radio"] {
  border:1px solid transparent; border-radius:8px; padding:.42rem .55rem;
  margin:0; width:100%; background:transparent; transition:background .15s ease;
}
[data-testid="stSidebar"] label[data-baseweb="radio"]:hover {
  background:#213e63; border-color:#3b5475;
}
[data-testid="stSidebar"] label[data-baseweb="radio"]:has(input:checked) {
  background:#2c5484; border-color:#5579a8;
}
[data-testid="stSidebar"] label[data-baseweb="radio"] p { color:#f0f5fd; font-size:.9rem; }
[data-testid="stSidebar"] hr { border-color:#38516f; }
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] p { color:#afc0d8; }
[data-testid="stSidebar"] button[kind="headerNoPadding"] { color:#dbe6f6; }
.kn-brand { display:flex; gap:12px; align-items:center; margin:0 0 23px; }
.kn-brand-mark { width:46px; height:46px; display:grid; place-items:center;
  color:#fff; background:#315b8f; border:1px solid #6988b0; border-radius:12px;
  font-family:Georgia,serif; font-size:20px; font-weight:700; letter-spacing:1px; }
.kn-brand-name { color:#fff; font-size:19px; font-weight:700; letter-spacing:.2px; }
.kn-brand-sub { color:#b6c7df; font-size:11px; margin-top:4px; letter-spacing:1.2px; }
.kn-side-label { color:#8fa8cb; font-size:10px; letter-spacing:1.8px;
  font-weight:700; margin:0 0 12px; text-transform:uppercase; }
.kn-side-foot { border-top:1px solid #36506f; padding-top:19px; margin-top:25px;
  font-size:11px; line-height:1.85; color:#a6bad5; }
.kn-eyebrow { color:#6580a3; font-size:10px; font-weight:750; letter-spacing:1.6px;
  text-transform:uppercase; margin:0 0 6px; }
.kn-breadcrumb { color:#6b7e99; font-size:11px; letter-spacing:.8px;
  margin-bottom:.35rem; display:flex; align-items:center; gap:10px; }
.kn-breadcrumb span { color:#a6b5c7; }
[data-testid="stMetric"] { background:#fff; border:1px solid var(--kn-line);
  border-radius:11px; padding:17px 20px 14px; min-height:103px;
  box-shadow:0 3px 10px rgba(32,61,98,.025); }
[data-testid="stMetricLabel"] p { color:#637895; font-size:.79rem; font-weight:600; }
[data-testid="stMetricValue"] { color:#173963; font-size:1.85rem; font-weight:700; }
[data-testid="stVerticalBlockBorderWrapper"] > div {
  border-color:var(--kn-line); border-radius:12px; background:#fff;
}
[data-testid="stDataFrame"], [data-testid="stTable"] {
  border:1px solid var(--kn-line); border-radius:8px; overflow:hidden;
}
[data-testid="stTable"] th { color:#627995; background:#f5f8fc; font-size:12px; }
[data-testid="stTable"] td { border-color:#e8edf4; font-size:13px; }
.stButton > button, .stDownloadButton > button, .stLinkButton > a {
  border-radius:7px; font-weight:600; border-color:#cedaeb;
}
.stButton > button[kind="primary"] { background:#2458a6; border-color:#2458a6; }
.stButton > button:hover { border-color:#2458a6; color:#2458a6; }
.stButton > button[kind="primary"]:hover { background:#1b478a; color:#fff; }
.stButton > button:focus-visible, button:focus-visible, a:focus-visible {
  outline:3px solid #86ade7; outline-offset:3px;
}
.kn-hero { position:relative; display:grid; grid-template-columns:1.08fr 1fr;
  gap:20px; padding:25px 29px; border:1px solid #d4e0ef; border-radius:13px;
  background:linear-gradient(110deg,#fff 20%,#eaf1fb 100%); overflow:hidden;
  margin:4px 0 9px;
}
.kn-hero h2 { font-size:25px!important; letter-spacing:-.6px; margin:8px 0 10px;
  padding:0; line-height:1.5; font-weight:750; }
.kn-hero-copy { font-size:12px; color:#647b99; line-height:1.9; max-width:420px; }
.kn-hero-tag { display:inline-block; margin-top:16px; font-size:10px;
  padding:4px 9px; border:1px solid #d4dfef; border-radius:4px; color:#536e90;
  letter-spacing:.4px; background:#f6f9fd; }
.kn-flow { align-self:center; }
.kn-flow svg { display:block; width:100%; height:auto; }
.kn-flow-note { text-align:right; color:#8191a7; font-size:10px; margin-top:3px; }
.kn-section { display:flex; justify-content:space-between; align-items:center;
  margin:12px 0 6px; gap:12px; }
.kn-section-title { color:#254162; font-size:15px; font-weight:700; }
.kn-section-note { color:#8090a4; font-size:10px; letter-spacing:.3px; }
.kn-entry-top { display:flex; justify-content:space-between; align-items:center; }
.kn-entry-number { font-size:10px; color:#8398b2; letter-spacing:1.5px; }
.kn-entry-icon { width:34px; height:34px; padding:8px; background:#edf3fc;
  color:#315f99; border:1px solid #e0e9f5; border-radius:9px; }
.kn-entry-icon svg { width:100%; height:100%; display:block; }
.kn-entry-title { font-size:16px; color:#1e3c64; font-weight:700; margin:12px 0 6px; }
.kn-entry-copy { color:#70819a; font-size:11px; line-height:1.8; min-height:40px; }
.st-key-workspace_entry_1, .st-key-workspace_entry_2, .st-key-workspace_entry_3 {
  background:#fff; border-radius:12px;
}
.kn-statusline { display:flex; align-items:center; gap:8px; font-size:11px;
  color:#70819a; padding:0 2px; flex-wrap:wrap; }
.kn-statusline strong { color:#526c8e; font-weight:600; }
.kn-status-dot { width:6px; height:6px; border-radius:50%; background:#6280a8; }
.kn-status-dot-missing { background:#b58135; }
.kn-footer { border-top:1px solid #dbe4f0; padding-top:14px; margin-top:20px;
  display:flex; justify-content:space-between; gap:10px; color:#8595aa;
  font-size:10px; letter-spacing:.4px; }
@media (max-width:900px) {
  [data-testid="stMainBlockContainer"] { padding:4rem 1.1rem 2rem; }
  .kn-hero { grid-template-columns:1fr; padding:21px; }
  .kn-flow { max-width:480px; }
  .kn-hero h2 { font-size:22px!important; }
}
</style>
"""


def apply_theme():
    """Inject only fixed presentation CSS, preserving native controls and errors."""
    st.markdown(_THEME, unsafe_allow_html=True)


def _open_page(page):
    """Run as a widget callback, before navigation widgets are instantiated."""
    st.session_state.workspace_group = PAGE_META[page]["group"]
    st.session_state.workspace_page = page


def _change_group():
    pages = PAGE_GROUPS[st.session_state.workspace_group]
    if st.session_state.get("workspace_page") not in pages:
        st.session_state.workspace_page = pages[0]


def render_navigation() -> str:
    """Choose one page with stable IDs; no execution happens during navigation."""
    if st.session_state.get("workspace_group") not in PAGE_GROUPS:
        st.session_state.workspace_group = "研究总览"
    pages = PAGE_GROUPS[st.session_state.workspace_group]
    if st.session_state.get("workspace_page") not in pages:
        st.session_state.workspace_page = pages[0]
    with st.sidebar:
        st.markdown(
            '<div class="kn-brand"><div class="kn-brand-mark">KN</div>'
            '<div><div class="kn-brand-name">Knowledge Lab</div>'
            '<div class="kn-brand-sub">知识库 · 知识沉淀</div></div></div>'
            '<div class="kn-side-label">Research workspace</div>',
            unsafe_allow_html=True,
        )
        st.selectbox("研究分组", tuple(PAGE_GROUPS), key="workspace_group",
                     on_change=_change_group)
        selected = st.radio("页面导航", PAGE_GROUPS[st.session_state.workspace_group],
                            key="workspace_page")
        st.markdown(
            '<div class="kn-side-foot">来源可追踪 · 过程可回查<br>'
            '候选经验证与审核后，按条件复用。<br>'
            '<span lang="en">Knowledge &amp; evidence research</span></div>',
            unsafe_allow_html=True,
        )
    return selected


def render_page_header(page):
    """Render the actual page identity and a short, specific description."""
    meta = PAGE_META[page]
    st.markdown(
        '<div class="kn-breadcrumb">KNOWLEDGE LAB <span>/</span> '
        f'{escape(meta["group"])} <span>/</span> {meta["index"]:02d}</div>',
        unsafe_allow_html=True,
    )
    st.title(meta["title"])
    st.caption(meta["description"])


_HERO = """
<section class="kn-hero" aria-label="研究工作台介绍">
  <div>
    <div class="kn-eyebrow">Evidence first · Knowledge in context</div>
    <h2>让资料有出处，让经验可复用</h2>
    <div class="kn-hero-copy">从原始资料走向有依据的判断，<br>
      让每一次核验留下记录，让每一条经验带着适用条件。</div>
    <div class="kn-hero-tag">来源 · 核验 · 沉淀 · 复用</div>
  </div>
  <div class="kn-flow">
    <svg viewBox="0 0 520 138" role="img" aria-labelledby="kn-flow-title">
      <title id="kn-flow-title">整理资料、核验任务、形成经验、按条件复用：每一步都保留可检查的依据</title>
      <defs>
        <marker id="kn-arrow" markerWidth="5" markerHeight="5" refX="4" refY="2.5"
          orient="auto"><path d="M0 0 L5 2.5 L0 5" fill="none" stroke="#9ab0cd"/></marker>
      </defs>
      <g fill="none" stroke="#a9bdd6" stroke-width="1.2" marker-end="url(#kn-arrow)">
        <path d="M91 48 H155"/><path d="M221 48 H285"/><path d="M351 48 H415"/>
      </g>
      <g fill="#fff" stroke="#cedbed" stroke-width="1.2">
        <rect x="26" y="15" width="66" height="66" rx="15"/>
        <rect x="156" y="15" width="66" height="66" rx="15"/>
        <rect x="286" y="15" width="66" height="66" rx="15"/>
        <rect x="416" y="15" width="66" height="66" rx="15"/>
      </g>
      <g fill="none" stroke="#3c659b" stroke-width="1.8" stroke-linecap="round"
        stroke-linejoin="round">
        <path d="M46 32 H63 L72 41 V64 H46 Z M63 32 V42 H72 M53 49 H65 M53 56 H65"/>
        <circle cx="185" cy="45" r="12"/><path d="M193 54 L204 64 M179 45 L183 49 L191 41"/>
        <rect x="305" y="33" width="28" height="28" rx="4"/>
        <path d="M311 41 H327 M311 48 H327 M311 55 H320 M300 39 V66 H327"/>
        <path d="M436 38 H461 M456 33 L461 38 L456 43 M462 58 H437 M442 53 L437 58 L442 63"/>
        <path d="M434 47 V51 M464 45 V49"/>
      </g>
      <g fill="#26466f" font-family="Segoe UI,Microsoft YaHei,sans-serif" font-size="12"
        font-weight="600" text-anchor="middle">
        <text x="59" y="104">整理资料</text><text x="189" y="104">核验任务</text>
        <text x="319" y="104">形成经验</text><text x="449" y="104">按条件复用</text>
      </g>
      <g fill="#7d90ab" font-family="Segoe UI,Microsoft YaHei,sans-serif" font-size="9"
        text-anchor="middle">
        <text x="59" y="124">来源与版本</text><text x="189" y="124">证据与判断</text>
        <text x="319" y="124">条件与验证</text><text x="449" y="124">权限与范围</text>
      </g>
    </svg>
    <div class="kn-flow-note">研究路径示意 · 不代表任务进度</div>
  </div>
</section>
"""

_ENTRY_ICONS = (
    '<path d="M3 5h6l2 3h10v12H3z"/><path d="M3 10h18"/>',
    '<path d="M4 4h7v16H4zM14 4h6v16h-6zM7 8h1M17 8h1"/>',
    '<path d="M4 20V5M4 20h17M8 16v-4M13 16V8M18 16V4"/>',
)


def _section(title, note):
    st.markdown(
        '<div class="kn-section"><span class="kn-section-title">'
        f'{escape(title)}</span><span class="kn-section-note">{escape(note)}</span></div>',
        unsafe_allow_html=True,
    )


def _render_entry_cards():
    entries = (
        ("来源目录", "从可追踪的资料开始", "查看企业、报告期和原始来源，回到资料本身。",
         "查看来源目录", "workspace_open_sources"),
        ("知识沉淀", "让经验带着依据留下", "查看候选、验证与审核，在适用范围内复用。",
         "进入知识沉淀", "workspace_open_knowledge"),
        ("公开基准与版本对照", "用实际结果检查方法", "回看基准与版本，区分真实调用和演示记录。",
         "查看基准对照", "workspace_open_benchmarks"),
    )
    for number, (column, entry) in enumerate(zip(st.columns(3), entries), start=1):
        page, title, description, label, key = entry
        with column, st.container(border=True, key=f"workspace_entry_{number}"):
            # Icon paths and class names are fixed; all interpolated text is escaped.
            st.markdown(
                '<div class="kn-entry-top"><span class="kn-entry-icon">'
                '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" '
                'stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" '
                f'aria-hidden="true">{_ENTRY_ICONS[number - 1]}</svg></span>'
                f'<span class="kn-entry-number">0{number} / {escape(page)}</span></div>'
                f'<div class="kn-entry-title">{escape(title)}</div>'
                f'<div class="kn-entry-copy">{escape(description)}</div>',
                unsafe_allow_html=True,
            )
            st.button(label, key=key, on_click=_open_page, args=(page,),
                      use_container_width=True)


def _document_rows(documents):
    """Summarize registered real documents without opening original files."""
    counts = Counter(
        (str(document.get("company") or "未标明"),
         str(document.get("report_period") or "未标明"))
        for document in documents if not document.get("is_synthetic", False)
    )
    return [{"企业": company, "报告期": period, "文件数": count}
            for (company, period), count in sorted(counts.items())]


def render_home(root, documents, config_ready: bool):
    """Show only source inventory and existing records via the read-only snapshot."""
    st.title("知识库构建与知识沉淀机制研究")
    exhibit = root / "artifacts/classroom/20261206/知识库构建与知识沉淀机制研究.html"
    if not exhibit.is_file():
        exhibit = root / "artifacts/classroom/20261205/知识库构建与知识沉淀机制研究.html"
    if not exhibit.is_file():
        exhibit = root / "artifacts/classroom/20261204/知识库构建与知识沉淀机制研究.html"
    if exhibit.is_file() and st.toggle("打开课堂成果展 · 案例、实验与历史附录", key="classroom_exhibit"):
        from streamlit.components.v1 import html
        document = exhibit.read_text(encoding="utf-8")
        st.download_button("下载完整离线展页", document, file_name=exhibit.name, mime="text/html")
        html(document, height=760, scrolling=True)
        return
    snapshot = None
    snapshot_error = None
    try:
        snapshot = workflow_snapshot(root, documents)
    except (OSError, ValueError, TypeError, AttributeError, sqlite3.Error) as error:
        snapshot_error = type(error).__name__

    st.markdown(_HERO, unsafe_allow_html=True)
    config_text = "配置已提供" if config_ready else "配置待补全"
    dot_class = "kn-status-dot" if config_ready else "kn-status-dot kn-status-dot-missing"
    st.markdown(
        f'<div class="kn-statusline"><span class="{dot_class}"></span>'
        f'<strong>模型连接 · {escape(config_text)}</strong>'
        '<span>配置状态不代表接口在线，实际可用性以运行记录为准。</span></div>',
        unsafe_allow_html=True,
    )

    _section("当前工作概览", "WORKSPACE OVERVIEW")
    # Source counts remain observable from the supplied catalog if a runtime DB fails.
    counts = snapshot["counts"] if snapshot is not None else {
        "real_documents": sum(not item.get("is_synthetic", False) for item in documents),
        "synthetic_documents": sum(bool(item.get("is_synthetic", False)) for item in documents),
    }
    metrics = (("真实资料", "real_documents"), ("模拟资料", "synthetic_documents"),
               ("已保存任务", "runs"), ("核验候选", "verification_candidates"))
    for column, (label, key) in zip(st.columns(4), metrics):
        value = counts.get(key)
        column.metric(label, value if isinstance(value, int) and value >= 0 else "不可用")
    st.caption("登记 ≠ 核实 · 任务记录 ≠ 正确率 · 核验候选未自动发布；模拟资料单独统计。")
    if snapshot_error:
        st.warning(f"任务与候选清单读取失败（{snapshot_error}）；相关指标不可用，未以 0 代替。")

    _section("从这里开始", "RESEARCH ENTRY POINTS")
    _render_entry_cards()

    sources_column, runs_column = st.columns([1, 1.45], gap="large")
    with sources_column:
        _section("资料概览", "真实资料 · 按企业与报告期")
        rows = _document_rows(documents)
        if rows:
            st.dataframe(rows, hide_index=True, use_container_width=True, height=230)
        else:
            st.info("尚未登记真实资料，可从来源目录查看现有资料。")
        st.caption("文件数来自来源登记；不代表已完成内容核实。")
    with runs_column:
        _section("最近保存的任务", "按保存时间倒序 · 最多 8 条")
        if snapshot is None:
            st.info("任务记录暂不可用，待运行清单恢复后查看。")
        elif snapshot["recent_runs"]:
            # Preserve raw mode, status and identifiers; never infer success or scores.
            st.dataframe(
                snapshot["recent_runs"], hide_index=True, use_container_width=True,
                height=230,
                column_order=("created_at", "mode", "variant", "status", "task_id",
                              "model_calls", "tool_calls"),
                column_config={"created_at": "保存时间", "mode": "运行模式（原记录）",
                               "variant": "版本", "status": "执行状态", "task_id": "任务编号",
                               "model_calls": "模型调用", "tool_calls": "工具调用"},
            )
        else:
            st.info("尚无已保存任务；运行后将在这里展示实际记录。")
        st.caption("live_agent 为真实接口；其他模式按原记录展示，执行完成不代表答案正确。")
    st.markdown(
        '<div class="kn-footer"><span>KN / KNOWLEDGE LAB</span>'
        '<span>资料可追踪 · 判断有依据 · 经验有边界</span></div>',
        unsafe_allow_html=True,
    )
