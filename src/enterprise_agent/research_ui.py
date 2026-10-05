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
    'acceptance': 'acceptance-v2.public.json',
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


_STATUS_LABELS = {
    'supported': '证据支持', 'contradicted': '证据矛盾',
    'insufficient_evidence': '证据不足', 'needs_human_review': '待人工复核',
    'pending': 'pending · 待独立人审', 'pass': '通过', 'fail': '未通过',
    'unscored': '未评分', 'not_run': '未运行', 'completed': 'completed · 运行结束',
}


def _status(value):
    return _STATUS_LABELS.get(value, value or '未记录')


def _ratio(passed, denominator):
    if denominator is None:
        return '未记录分母'
    if denominator == 0:
        return '—（已评分0项）'
    return f'{passed}/{denominator}' if passed is not None else f'未记录/{denominator}'


def paired_run_rows(summary):
    """Presentation only: keep pending and missing fields distinct from success."""
    rows = []
    for pair in summary.get('pairs', []):
        for variant in ('V', 'K'):
            run = pair.get('variants', {}).get(variant)
            if run is None:
                continue
            score = run.get('score') or {}
            retrieval = score.get('knowledge_retrieval') or {}
            method = score.get('method_task_observation') or {}
            queries = method.get('query_attempts', retrieval.get('query_count'))
            reads = method.get('method_read_count')
            if variant == 'V' or method.get('retrieval_status') == 'not_enabled':
                knowledge = '未启用'
            elif method.get('retrieval_status') == 'not_queried' or queries == 0:
                knowledge = '未查询' + (f' / 方法读取{reads}' if reads is not None else '')
            else:
                knowledge = (f'查询{queries}' if queries is not None else '查询未记录')
                knowledge += f' / 方法读取{reads}' if reads is not None else ' / 读取未记录'
            source = ('模拟' if pair['is_synthetic'] else '真实') if 'is_synthetic' in pair else '未登记'
            calls = run.get('model_calls')
            tools = run.get('tool_calls')
            rows.append({'任务': pair.get('task_id'), '组': variant, '资料': source,
                         '运行': _status(run.get('status')),
                         '核验状态': '；'.join(_status(value) for value in score.get('observed_statuses', [])) or '未保存',
                         '独立验收': _status(score.get('accepted_status')),
                         '模型/工具调用': f'{calls}/{tools}' if calls is not None and tools is not None else '未记录',
                         '已报告token': (run.get('token_usage') or {}).get('total_tokens'),
                         '耗时秒': run.get('elapsed_seconds'), '知识动作': knowledge})
    return rows


def paired_summary_rows(summary):
    rows = []
    for variant, cohorts in summary.get('by_variant', {}).items():
        for cohort, label in [('all', '全部'), ('real', '真实'), ('synthetic', '模拟')]:
            item = cohorts.get(cohort)
            if not isinstance(item, dict):
                continue
            preliminary = item.get('preliminary_status') or {}
            accepted = item.get('accepted_status') or {}
            rows.append({'组': variant, '资料': label,
                         '计划任务': item.get('planned_task_denominator'),
                         '已执行': item.get('task_denominator'),
                         '初步状态一致/已评分': _ratio(preliminary.get('pass'), preliminary.get('scored_denominator')),
                         '独立验收通过/已评分': _ratio(accepted.get('pass'), accepted.get('scored_denominator')),
                         '独立验收待核': accepted.get('pending'),
                         '未评分': accepted.get('unscored')})
    return rows


def retrieval_metric_rows(report):
    return [{'算法': item.get('mode', '').upper(), 'k': item.get('k'),
             '开发问题数': item.get('queries'), '完整覆盖证据/标注证据':
             _ratio(item.get('support_complete'), item.get('evidence_denominator')),
             'Recall@k（初步）': item.get('recall_complete'),
             '全部证据找到的问题数': item.get('all_supports_complete_queries'),
             '独立人审待核问题数': item.get('independent_human_pending_queries')}
            for item in report.get('metrics', [])]


def update_case_rows(report):
    rows = []
    for case in report.get('cases', []):
        checks = case.get('checks') or {}
        passed = sum(value is True for value in checks.values())
        source = ('模拟' if case['is_synthetic'] else '真实') if 'is_synthetic' in case else '未登记'
        rows.append({'案例': case.get('case_id'), '资料': source,
                     '程序结果': '通过（仅适用项）' if case.get('passed') is True else
                                   '未通过' if case.get('passed') is False else '待核',
                     '适用通过/已评分': _ratio(passed, case.get('scored_checks')),
                     '定义检查数': case.get('check_denominator'),
                     'NA不适用': len(case.get('not_applicable_checks', [])),
                     '待核检查': sum(value is not True and value is not False and value is not None
                                     for value in checks.values())})
    return rows


def update_check_rows(case):
    return [{'检查': name, '结果': '通过' if value is True else '未通过' if value is False else
             '不适用（NA）' if value is None else '待核'} for name, value in (case.get('checks') or {}).items()]


def tool_event_rows(events):
    rows = []
    for event in events:
        if event.get('event_type') != 'tool':
            continue
        result = event.get('result') or {}
        rows.append({'事件': event.get('event_id'), '实际工具': event.get('name'),
                     '执行结果': '成功' if result.get('ok') is True else '失败' if result.get('ok') is False else '未记录',
                     '核验状态': _status(result.get('status')) if result.get('status') else '—',
                     '证据ID': result.get('evidence_id') or '；'.join(result.get('evidence_ids', [])) or '—'})
    return rows


def _paired_section(root):
    for key, label in [('development', '开发侧接口检查'), ('comparison', '冻结后的探索性测试')]:
        st.write(label)
        record = _load(root, key)
        if not record:
            st.info('未运行或尚未保存。')
            continue
        rows = paired_run_rows(record)
        if rows:
            st.dataframe(rows, hide_index=True, width='stretch')
        st.caption('运行结束与正确性分开；token来自接口实际报告，不推算未配置的价格。未查询不代表库中不存在适用方法。')
        with st.expander(f'{label}：分母、未评分与人工待核'):
            st.dataframe(paired_summary_rows(record), hide_index=True, width='stretch')
            st.caption('初步状态一致只表示机器状态与待人审标签相符。独立验收已评分为0时不显示正确率；pending不算通过。')
            st.json(record.get('by_variant', {}))
        with st.expander(f'{label}：冻结配置与实际预算'):
            st.json(record.get('configuration', {}))
            st.json(record.get('actual_budget_usage', {}))
            st.write(record.get('effect_claim', '效果未建立。'))
    pairs = _load(root, 'pairs')
    records = (pairs or {}).get('records', [])
    if not records:
        return
    index = st.selectbox('选择逐题真实记录', range(len(records)),
        format_func=lambda i: f"{records[i].get('task_id')} · {records[i].get('variant')} · 第{records[i].get('repeat', 1)}次",
        key='research_pair')
    current = records[index]
    actual = current.get('actual_result') or {}
    st.caption(f"实际任务：{actual.get('task_id', '未记录')}；会话：{actual.get('session_id', '未记录')}")
    with st.expander('本题实际工具调用表'):
        st.dataframe(tool_event_rows(current.get('actual_events', [])), hide_index=True, width='stretch')
    with st.expander('实际最终记录、引用原文与核验范围'):
        st.json(actual.get('report') or {'status': actual.get('status'), 'report': None})
    with st.expander('方法读取与采用观察（不是因果证明）'):
        st.json({'实际知识读取': actual.get('knowledge'),
                 '方法执行评分': (current.get('score') or {}).get('method_usage_v2'),
                 '任务级观察': (current.get('score') or {}).get('method_task_observation')})
    with st.expander('逐题初步评分与实际完整事件'):
        st.json(current.get('score') or {})
        st.json(current.get('actual_events') or [])


def _retrieval_section(root):
    record = _load(root, 'retrieval')
    if not record:
        st.info('尚无本轮检索比较产物；旧质量结果可从原页面查看。')
        return
    st.dataframe(retrieval_metric_rows(record), hide_index=True, width='stretch')
    st.caption('分母是开发集标注的支持证据区间总数，不是文档数。前k个主片段在同来源、同页上的行范围合并后完整覆盖区间才算找到。')
    st.write(f"本轮开发问题 {record.get('task_count', '未记录')} 个；独立底层事实组 {record.get('independent_fact_groups', '未记录')} 个。真实资料和模拟案例分开；这些标注仍待独立人审。")
    st.write(f"开发片段 {record.get('dev_chunk_count', '未记录')} 个；超过BGE编码预算的片段 {record.get('dev_chunks_over_bge_budget', '未记录')} 个。截断风险不能解释所有失败。")
    with st.expander('固定检索配置、分母原始定义与风险记录'):
        st.json(record)


def _updates_section(root):
    summary = _load(root, 'updates')
    details = _load(root, 'update_cases')
    if summary:
        st.dataframe(update_case_rows(summary), hide_index=True, width='stretch')
        st.caption('NA只从适用检查分母中排除，不计通过，也不等同待核。程序更新检查与独立人工财务审核分开。')
        real = summary.get('real_correction_cases') or {}
        if real.get('status') == 'not_run':
            st.info('真实企业更正案例尚未运行；当前展示明确标记的模拟更新流程。')
        with st.expander('来源更新实际汇总与边界'):
            st.json(summary)
    else:
        st.info('该更新检查尚未保存，不能称为通过。')
    cases = (details or {}).get('cases', [])
    if cases:
        index = st.selectbox('选择更新案例', range(len(cases)),
                              format_func=lambda i: cases[i].get('case_id'), key='research_update_case')
        case = cases[index]
        st.dataframe(update_check_rows(case), hide_index=True, width='stretch')
        with st.expander('时间顺序、来源依赖与保留的版本记录'):
            st.json(case)
    first = _load(root, 'update_first_attempt')
    if first:
        with st.expander('保留的首次接入失败'):
            st.json(first)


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
            published = training.get('published') or {}
            st.write(f"形成方式：{training.get('execution_mode', '未记录')}；知识版本：{published.get('version', '未记录')}；独立人审：{training.get('independent_human_review', '未记录')}。")
            with st.expander('实际训练形成记录与审核边界'):
                st.json(training)
        summary = _load(root, 'comparison')
        if summary:
            with st.expander('冻结实验配置'):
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
        _retrieval_section(root)
    elif section == 'V/K配对结果':
        _paired_section(root)
    elif section == '来源更新':
        _updates_section(root)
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
    current = [('企业', 'company'), ('列所属报告期', 'column_period'), ('行指标', 'row_label'),
               ('原文记录值', 'value'), ('单位', 'unit'), ('PDF 页码', 'pdf_page')]
    st.write('；'.join(f'{label}：{fact[field] if fact.get(field) is not None else "未登记"}'
                      for label, field in current))
    review_status = (fact.get('independent_human_review') or {}).get('status', 'pending')
    st.caption(f'独立人审：{review_status}。原文值来自资料核对记录，不能直接视作已验收标准答案。')
    with st.expander('来源版本、表头、单元格与检查记录'):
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
