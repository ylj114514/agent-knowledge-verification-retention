"""Actual original application component, only saved source-verified records."""
from pathlib import Path

import streamlit as st

from enterprise_agent.workflow_factored_ui import render_workflow_factored_check
from enterprise_agent.workspace_ui import apply_theme

st.set_page_config(page_title="知识沉淀 · 独立逐问核查", layout="wide")
apply_theme()
st.title("知识沉淀机制研究 · 独立逐问核查")
st.caption("实际原应用组件与已保存结果的静态回放；不调用API，不发布知识。")
render_workflow_factored_check(Path("D:/大四上实验课"))
