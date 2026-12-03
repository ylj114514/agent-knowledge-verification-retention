"""Render the actual read-only result component, with no live model action."""
from pathlib import Path

import streamlit as st

from enterprise_agent.workflow_scope_ui import render_workflow_scope_check
from enterprise_agent.workspace_ui import apply_theme

st.set_page_config(page_title="知识沉淀 · 已知与未知分栏对照", layout="wide")
apply_theme()
st.title("知识沉淀机制研究 · 已知与未知分栏对照")
st.caption("原应用只读结果组件；显示真实归档，不发起新模型请求，不发布候选知识。")
render_workflow_scope_check(Path("D:/大四上实验课"))
