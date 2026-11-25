from pathlib import Path
import streamlit as st
from enterprise_agent.workflow_multirule_ui import render_workflow_multirule_formation
st.set_page_config(page_title='知识沉淀 · 条件经验形成',layout='wide')
st.title('知识沉淀机制研究 · 条件与操作')
st.caption('已接入项目的真实研究组件；只回放已保存结果，不发起模型调用。')
render_workflow_multirule_formation(Path('D:/大四上实验课'))
