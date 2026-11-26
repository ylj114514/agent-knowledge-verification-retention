from pathlib import Path
import streamlit as st
from enterprise_agent.workflow_reference_ui import render_workflow_reference_formation
st.set_page_config(page_title='知识沉淀 · 引用定位实验',layout='wide')
st.title('知识沉淀机制研究 · 引用定位')
st.caption('原项目真实组件，回放已保存失败和核查记录；不调用模型、不发布知识。')
render_workflow_reference_formation(Path('D:/大四上实验课'))
