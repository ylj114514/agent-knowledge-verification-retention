from pathlib import Path
import streamlit as st
from enterprise_agent.workflow_unknown_ui import render_workflow_unknown_revision
st.set_page_config(page_title='知识沉淀 · 范围受限修订',layout='wide')
st.title('知识沉淀机制研究 · 受限修订')
st.caption('实际原应用组件与已保存结果回放；不发API，不发布知识。')
render_workflow_unknown_revision(Path('D:/大四上实验课'))
