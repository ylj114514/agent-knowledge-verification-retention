"""Research results and human-review entry; evaluator labels stay private."""

from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

from enterprise_agent.research_review import ResearchReviewStore

PUBLIC_FILES = {
    'baseline': 'baseline.json',
    'facts': 'corpus/facts.public.json',
    'transfer_before': 'transfer/before.json',
    'transfer_after': 'transfer/after.json',
    'retrieval': 'retrieval/summary.public.json',
    'development': 'experiment-dev-live-v1/summary.public.json',
    'comparison': 'experiment-live-v1/summary.public.json',
    'pairs': 'experiment-live-v1/pairs.public.json',
    'updates': 'updates-v3/summary.public.json',
    'update_cases': 'updates-v3/cases.public.json',
    'update_first_attempt': 'updates/failure.public.json',
    'training': 'training/training.public.json',
    'acceptance': 'acceptance.public.json',
}


def read_research_public(root, key):
    if key not in PUBLIC_FILES:
        raise ValueError('Only registered public research artifacts are readable')
    directory = (Path(root) / 'artifacts/research_next/rn-v1').resolve()
    path = (directory / PUBLIC_FILES[key]).resolve()
    if not path.is_relative_to(directory):
        raise ValueError('Public report escaped research directory')
    if not path.exists():
        return None
    result = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(result, dict):
        raise ValueError('Public research report must be an object')
    return result


def _load(root, key):
    try:
        return read_research_public(root, key)
    except (OSError, ValueError):
        st.warning('该实际产物暂不可读取；不以预设结果代替。')
        return None


def display_research_workspace(root):
    st.subheader('核验、方法迁移、来源更新与公平评测')
    st.write('研究供 Agent 使用的知识内容是否准确、方法能否迁移，以及审核和更新能否保持可追溯。企业财务资料只是测试场景。')
    st.warning('completed 只表示运行结束；pending 不算通过。程序检查、助手检查和独立人审分列。小样本行为观察不证明记忆提高正确率。')
    section = st.radio('查看本轮成果', ['本轮基线与配置', '真实资料与人工待核', '跨任务方法复用',
                        '开发侧检索', 'V/K配对结果', '来源更新', '检查与失败边界'],
                       horizontal=True, key='research_section')
    if section == '本轮基线与配置':
        baseline = _load(root, 'baseline')
        if baseline:
            st.json({'版本': baseline.get('version'), '基线提交': baseline.get('commit'),
                     '保存文件数': len(baseline.get('files', {})),
                     '数据库快照': list(baseline.get('databases', {})),
                     '历史记录数量': {k: len(v) for k, v in baseline.get('historical_rows', {}).items()}})
        training = _load(root, 'training')
        if training:
            st.caption('训练/形成知识过程；模拟程序审批与独立人审分别标记。')
            st.json(training)
        summary = _load(root, 'comparison')
        if summary:
            st.json(summary.get('configuration', {}))
        else:
            st.info('本轮在线比较尚无已保存结果。')
    elif section == '真实资料与人工待核':
        _review_section(root)
    elif section == '跨任务方法复用':
        for key, label in [('transfer_before', '修改前实际复现'), ('transfer_after', '修改后与权限反例')]:
            st.write(label)
            record = _load(root, key)
            if record:
                st.json(record)
            else:
                st.info('未保存该检查结果。')
    elif section == '开发侧检索':
        record = _load(root, 'retrieval')
        if record:
            st.json(record)
        else:
            st.info('尚无本轮检索比较产物；旧质量结果可从原页面查看。')
    elif section == 'V/K配对结果':
        for key, label in [('development', '开发侧接口检查'), ('comparison', '冻结后的探索性测试')]:
            st.write(label)
            record = _load(root, key)
            if record:
                st.json(record)
            else:
                st.info('未运行或尚未保存。')
        pairs = _load(root, 'pairs')
        if pairs:
            records = pairs.get('records', [])
            if records:
                index = st.selectbox('逐题证据与实际调用', range(len(records)),
                    format_func=lambda i: f"{records[i].get('task_id')} · {records[i].get('variant')} · 第{records[i].get('repeat', 1)}次",
                    key='research_pair')
                st.json(records[index])
    elif section == '来源更新':
        for key in ('updates', 'update_cases'):
            record = _load(root, key)
            if record:
                st.json(record)
            else:
                st.info('该更新检查尚未保存，不能称为通过。')
        first = _load(root, 'update_first_attempt')
        if first:
            with st.expander('保留的首次接入失败'):
                st.json(first)
    else:
        record = _load(root, 'acceptance')
        if record:
            st.json(record)
        else:
            st.info('最终检查仍在执行。旧 QA-v2 是评分器修订和历史回归，不是本轮 Agent 优化效果。')


def _review_section(root):
    public = _load(root, 'facts') or {}
    facts = public.get('facts', [])
    if not facts:
        st.info('本轮真实资料核验记录尚未生成。')
        return
    st.dataframe([{'事实ID': f.get('fact_id'), '企业': f.get('company'), '期间': f.get('column_period'),
                   '行指标': f.get('row_label'), '单位': f.get('unit'), '原文值': f.get('value'),
                   '独立人审': (f.get('independent_human_review') or {}).get('status', 'pending')}
                  for f in facts], hide_index=True, width='stretch')
    fact_id = st.selectbox('选择待复核事实', [f['fact_id'] for f in facts], key='research_fact')
    fact = next(f for f in facts if f['fact_id'] == fact_id)
    st.caption('原文值来自资料核对记录，尚未完成独立人审；不能直接视作已验收标准答案。')
    st.json({k: v for k, v in fact.items() if k not in {'original_text', 'parsed_text', 'chunk_text'}})
    image_path = fact.get('image_path')
    if image_path:
        path = (Path(root) / image_path).resolve()
        if path.is_relative_to(Path(root).resolve()) and path.suffix.lower() == '.png' and path.exists():
            st.image(str(path), caption='原 PDF 渲染页；请核对指标行、年度列和表头单位。')
    for label, field in [('原文片段', 'original_text'), ('登记解析页片段', 'parsed_text'), ('入库检索片段', 'chunk_text')]:
        with st.expander(label):
            st.code(fact.get(field, ''), language=None)
    store = ResearchReviewStore(root)
    st.caption('下方保存实际人工意见，不修改冻结标准答案、不发布知识。审核人是本地自报身份，没有认证签字。')
    with st.form('research_human_review'):
        reviewer = st.text_input('实际审核人姓名')
        decision = st.selectbox('对当前核验记录的意见', ['uncertain', 'supports', 'disputes'],
                    format_func=lambda v: {'uncertain': '仍需补查', 'supports': '原文支持', 'disputes': '发现不一致'}[v])
        note = st.text_area('核对理由与证据位置')
        original = st.checkbox('我实际查看了原 PDF、表头单位、年度列和指标口径')
        independent = st.checkbox('我没有参与本条原始标注，声明本次为独立复核')
        submitted = st.form_submit_button('追加人工意见')
    if submitted:
        try:
            store.append(fact_id, decision, reviewer, note, fact, independent, original)
            st.success('人工意见已追加；冻结标签和正式知识没有变更。')
        except (ValueError, OSError) as exc:
            st.error(str(exc))
    with st.expander('已保存人工意见（空列表表示尚无人审）'):
        st.json(store.list_reviews(fact_id))
