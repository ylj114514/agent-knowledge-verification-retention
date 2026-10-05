import json

import pytest

from enterprise_agent.research_ui import PUBLIC_FILES, read_research_public
from enterprise_agent.research_ui import (
    paired_run_rows, paired_summary_rows, retrieval_metric_rows, tool_event_rows,
    update_case_rows, update_check_rows,
)


def test_public_artifacts_allowlist_excludes_gold(tmp_path):
    assert all('evaluation-only' not in p for p in PUBLIC_FILES.values())
    with pytest.raises(ValueError):
        read_research_public(tmp_path, 'labels.evaluation-only.json')
    with pytest.raises(ValueError):
        read_research_public(tmp_path, '../runtime/knowledge.sqlite3')
    assert read_research_public(tmp_path, 'comparison') is None


def test_saved_public_report_is_shown_as_actual_not_fallback(tmp_path):
    out = tmp_path / 'artifacts/research_next/rn-v1/experiment-live-v1'
    out.mkdir(parents=True)
    (out / 'summary.public.json').write_text(json.dumps({'pairs': [], 'not_run': 2}), encoding='utf-8')
    assert read_research_public(tmp_path, 'comparison')['not_run'] == 2


def test_malformed_report_is_not_a_fabricated_result(tmp_path):
    out = tmp_path / 'artifacts/research_next/rn-v1/corpus'
    out.mkdir(parents=True)
    (out / 'facts.public.json').write_text('[]', encoding='utf-8')
    with pytest.raises(ValueError):
        read_research_public(tmp_path, 'facts')


def presentation_summary():
    """Offline presentation fixture; never an actual Agent experiment."""
    return {'pairs': [{'task_id': 'display_fixture', 'repeat': 1, 'is_synthetic': True,
        'variants': {'V': {'status': 'completed', 'model_calls': 5, 'tool_calls': 6,
            'elapsed_seconds': 2.5, 'token_usage': {'total_tokens': 123},
            'score': {'observed_statuses': ['insufficient_evidence'], 'accepted_status': 'pending'}},
                     'K': {'status': 'completed', 'model_calls': 6, 'tool_calls': 7,
            'token_usage': {'total_tokens': 156}, 'score': {'observed_statuses': ['needs_human_review'],
                'accepted_status': 'pending', 'knowledge_retrieval': {'query_count': 0},
                'method_task_observation': {'retrieval_status': 'not_queried', 'method_read_count': 0}}}}}],
        'by_variant': {'V': {'all': {'planned_task_denominator': 1, 'task_denominator': 1,
            'preliminary_status': {'pass': 1, 'scored_denominator': 1},
            'accepted_status': {'pass': 0, 'scored_denominator': 0, 'pending': 1, 'unscored': 0}}}},
        'configuration': {'run_mode': 'contract_test', 'purpose': 'presentation-only fixture'}}


def test_paired_table_separates_completed_pending_and_absent_knowledge():
    rows = paired_run_rows(presentation_summary())
    assert len(rows) == 2
    assert rows[0]['模型/工具调用'] == '5/6'
    assert rows[0]['已报告token'] == 123
    assert rows[0]['资料'] == '模拟'
    assert rows[0]['知识动作'] == '未启用'
    assert 'pending' in rows[0]['独立验收']
    assert rows[0]['核验状态'] == '证据不足'
    assert rows[1]['核验状态'] == '待人工复核'
    assert rows[1]['知识动作'] == '未查询 / 方法读取0'


def test_missing_runs_and_counters_are_not_filled_as_success_or_zero():
    summary = {'pairs': [{'task_id': 'not-run', 'variants': {'K': {'status': 'not_run'}}}]}
    row = paired_run_rows(summary)[0]
    assert row['资料'] == '未登记'
    assert row['运行'] == '未运行'
    assert row['已报告token'] is None
    assert row['模型/工具调用'] == '未记录'
    assert row['独立验收'] == '未记录'
    assert row['知识动作'] == '查询未记录 / 读取未记录'
    assert paired_run_rows({}) == []


def test_summary_table_does_not_turn_zero_accepted_denominator_into_accuracy():
    row = paired_summary_rows(presentation_summary())[0]
    assert row['初步状态一致/已评分'] == '1/1'
    assert row['独立验收通过/已评分'] == '—（已评分0项）'
    assert row['独立验收待核'] == 1


def test_retrieval_table_preserves_real_denominator_and_uncertainty():
    rows = retrieval_metric_rows({'metrics': [{'mode': 'bm25', 'k': 5, 'queries': 7,
        'evidence_denominator': 14, 'support_complete': 13, 'recall_complete': 13 / 14,
        'independent_human_pending_queries': 7}]})
    assert rows[0]['完整覆盖证据/标注证据'] == '13/14'
    assert rows[0]['Recall@k（初步）'] == 13 / 14
    assert rows[0]['独立人审待核问题数'] == 7


def test_update_table_counts_na_as_not_applicable_not_as_pass():
    case = {'case_id': 'display_update', 'is_synthetic': True, 'passed': True,
            'check_denominator': 3, 'scored_checks': 2, 'not_applicable_checks': ['new_version'],
            'checks': {'historic_retained': True, 'unrelated_unchanged': True, 'new_version': None}}
    row = update_case_rows({'cases': [case]})[0]
    assert row['适用通过/已评分'] == '2/2'
    assert row['定义检查数'] == 3 and row['NA不适用'] == 1
    assert row['待核检查'] == 0
    assert update_check_rows(case)[2]['结果'] == '不适用（NA）'
    uncertain = {'checks': {'uncertain': 'pending'}, 'scored_checks': 0, 'check_denominator': 1}
    row = update_case_rows({'cases': [uncertain]})[0]
    assert row['程序结果'] == '待核' and row['待核检查'] == 1


def test_only_actual_tool_events_enter_compact_call_table():
    rows = tool_event_rows([{'event_id': 1, 'event_type': 'model_response', 'name': 'claims_used',
                            'result': {'ok': True}},
                           {'event_id': 2, 'event_type': 'tool', 'name': 'read_source_page',
                            'result': {'ok': True, 'evidence_id': 'actual_fixture'}},
                           {'event_id': 3, 'event_type': 'tool', 'name': 'check_claim',
                            'result': {'ok': False}}])
    assert len(rows) == 2
    assert rows[0]['实际工具'] == 'read_source_page' and rows[0]['证据ID'] == 'actual_fixture'
    assert rows[1]['执行结果'] == '失败'


@pytest.fixture
def presentation_page(tmp_path):
    from streamlit.testing.v1 import AppTest
    root = tmp_path / 'artifacts/research_next/rn-v1'
    def save(relative, value):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
    save('experiment-live-v1/summary.public.json', presentation_summary())
    save('experiment-live-v1/pairs.public.json', {'records': [{
        'task_id': 'display_fixture', 'variant': 'K', 'repeat': 1,
        'actual_result': {'task_id': 'actual_contract_task', 'session_id': 'isolated_contract_session',
                          'report': {'records': []}, 'status': 'completed'},
        'score': {'accepted_status': 'pending'}, 'actual_events': []}]})
    save('retrieval/summary.public.json', {'task_count': 7, 'independent_fact_groups': 3,
        'metrics': [{'mode': 'bm25', 'k': 5, 'queries': 7, 'evidence_denominator': 14,
                     'support_complete': 13, 'recall_complete': 13 / 14}]})
    save('updates-v3/summary.public.json', {'cases': [{'case_id': 'display_update', 'is_synthetic': True,
        'checks': {'historic_retained': True, 'new_version': None}, 'passed': True,
        'scored_checks': 1, 'check_denominator': 2, 'not_applicable_checks': ['new_version']}],
        'real_correction_cases': {'status': 'not_run'}})
    save('updates-v3/cases.public.json', {'cases': [{'case_id': 'display_update',
        'checks': {'historic_retained': True, 'new_version': None}, 'timeline': []}]})
    script = ("from pathlib import Path\n"
              "from enterprise_agent.research_ui import display_research_workspace\n"
              f"display_research_workspace(Path({str(tmp_path)!r}))\n")
    return AppTest.from_string(script, default_timeout=20).run()


def test_paired_page_renders_compact_rows_and_expandable_actual_records(presentation_page):
    page = presentation_page
    page.radio(key='research_section').set_value('V/K配对结果').run()
    assert not page.exception
    table = page.dataframe[0].value
    assert list(table['组']) == ['V', 'K']
    assert list(table['独立验收']) == ['pending · 待独立人审'] * 2
    assert any('实际完整事件' in expander.label for expander in page.expander)
    assert any('冻结配置' in expander.label for expander in page.expander)


def test_development_retrieval_page_shows_coverage_table_not_presumed_ranking(presentation_page):
    page = presentation_page
    page.radio(key='research_section').set_value('开发侧检索').run()
    assert not page.exception
    assert page.dataframe[0].value.iloc[0]['完整覆盖证据/标注证据'] == '13/14'
    assert any('不是文档数' in caption.value for caption in page.caption)


def test_update_page_shows_na_and_unrun_real_case(presentation_page):
    page = presentation_page
    page.radio(key='research_section').set_value('来源更新').run()
    assert not page.exception
    assert page.dataframe[0].value.iloc[0]['适用通过/已评分'] == '1/1'
    assert page.dataframe[1].value.iloc[1]['结果'] == '不适用（NA）'
    assert any('真实企业更正案例尚未运行' in info.value for info in page.info)
