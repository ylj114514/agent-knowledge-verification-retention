from pathlib import Path

import streamlit as st

from enterprise_agent.workflow_rule_ui import render_workflow_rule_formation

st.set_page_config(page_title="MR11 · 条件经验形成", layout="wide")
st.title("知识沉淀机制研究 · 条件经验形成")
st.caption("已接入现有应用的研究组件实拍；展示已保存的真实调用结果，打开页面不发起模型请求。")
render_workflow_rule_formation(Path('D:/大四上实验课'))
