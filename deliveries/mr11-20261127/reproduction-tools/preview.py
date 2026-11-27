from pathlib import Path
import streamlit as st
from enterprise_agent.workflow_reference_ui import render_workflow_reference_formation, SCHEMA_PUBLIC
st.set_page_config(page_title='知识沉淀 · 结构与引用',layout='wide')
st.title('知识沉淀机制研究 · 经验形成')
st.caption('原应用真实组件，回放已保存结果；不调用模型、不发布知识。')
render_workflow_reference_formation(Path('D:/大四上实验课'),public=SCHEMA_PUBLIC)
