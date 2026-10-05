"""Account for saved rn-v1 observations; never call models or replace outputs."""

import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'artifacts/research_next/rn-v1'


def load(name):
    return json.loads((BASE / name).read_text(encoding='utf-8'))


def write_new(name, value):
    with (BASE / name).open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)


def main():
    output_names = ['cost-ledger.public.json', 'failure-analysis.public.json']
    if any((BASE / name).exists() for name in output_names):
        raise ValueError('Use a new report version; existing accounting must be preserved')
    summaries = {name: load(name + '/summary.public.json') for name in
                 ('experiment-dev-live-v1', 'experiment-live-v1')}
    rows = []
    for experiment, summary in summaries.items():
        for pair in summary['pairs']:
            for variant, run in pair['variants'].items():
                score = run.get('score', {})
                rows.append({'experiment': experiment, 'task_id': pair['task_id'],
                             'variant': variant, 'is_synthetic': pair['is_synthetic'],
                             'run_status': run['status'], 'check_statuses': score.get('observed_statuses'),
                             'accepted_status': score.get('accepted_status'),
                             'model_calls': run.get('model_calls', 0),
                             'tool_calls': run.get('tool_calls', 0),
                             'elapsed_seconds': run.get('elapsed_seconds'),
                             'token_usage': run.get('token_usage', {}),
                             'knowledge_observation': score.get('method_task_observation', {})})
    write_new('cost-ledger.public.json', {
        'version': 'rn-v1-cost-1', 'created_at': datetime.now(timezone.utc).isoformat(),
        'run_rows': rows,
        'total_live': {
            'model_calls': sum(row['model_calls'] for row in rows),
            'tool_calls': sum(row['tool_calls'] for row in rows),
            'provider_reported_tokens': sum(row['token_usage'].get('total_tokens', 0) for row in rows),
            'elapsed_seconds_sum': round(sum(row['elapsed_seconds'] or 0 for row in rows), 3),
            'monetary_cost': None, 'pricing_reason': 'No verified price/cache accounting was collected'},
        'formation': {'mode': 'scripted_synthetic_training', 'model_calls': 0, 'tool_calls': 4,
                      'developer_authoring_time': None, 'independent_human_review_time': None,
                      'review_status': 'program_demo_only_independent_human_pending'},
        'retrieval_and_context': {'K_task_denominator': sum(row['variant'] == 'K' for row in rows),
                                 'actual_knowledge_queries': 0, 'actual_card_reads': 0,
                                 'returned_card_context_characters': 0,
                                 'memory_specific_token_cost': None,
                                 'reason': 'Saved live K traces contain no knowledge query; model input totals are not memory attribution'},
        'maintenance': {'mode': 'two_separate_synthetic_update_cases', 'model_calls': 0,
                        'applicable_program_checks': 14, 'not_applicable_checks': 2,
                        'operator_time': None, 'real_update_cost': None},
        'effect_attribution': 'Not established; only task-paired observations, one repeat'})
    write_new('failure-analysis.public.json', {
        'version': 'rn-v1-failures-1', 'created_at': datetime.now(timezone.utc).isoformat(),
        'records': [
            {'id': 'dev-token-reservation', 'stage': 'dev_live', 'task_id': 'rn_dev_haier23_capital',
             'category': 'execution_budget', 'observation': 'V budget_exhausted; K completed with needs_human_review',
             'action': 'Raised both test token caps equally before first test; original dev and both freezes retained',
             'not_an_accuracy_gain': True},
            {'id': 'gree-parse-review', 'stage': 'test_live', 'task_id': 'rn_test_gree23_unit',
             'category': 'parse_error_requires_review',
             'observation': 'Both variants retained needs_human_review after original/parsed text mismatch',
             'action': 'No test-guided parser change; inspect padding and table columns independently in next development version',
             'boundary': 'Assistant page comparisons show padding differences on selected pages; do not automatically generalize all mismatches'},
            {'id': 'gree-unread-evidence-id', 'stage': 'test_live', 'task_id': 'rn_test_gree23_unit',
             'variant': 'V', 'category': 'evidence_read_error',
             'observation': 'A constructed unread source ID was rejected by the tool; subsequent legal evidence checks preserved',
             'action': 'Retain failed event; this run did not grant the invented citation validity'},
            {'id': 'autonomous-memory-not-observed', 'stage': 'dev_and_test_live',
             'category': 'knowledge_not_queried', 'K_task_denominator': 3,
             'observation': 'All three K tasks made zero search_knowledge calls',
             'action': 'Do not count as correct method adoption or conclude no applicable knowledge exists',
             'future_experiment': 'After this frozen experiment, study task triggers on new development tasks and version separately'},
            {'id': 'independent-review-coverage', 'stage': 'data_and_test',
             'category': 'human_review_pending',
             'observation': 'Ten financial facts and all new labels/method review remain independently unapproved; each V/K has 2 pending test tasks',
             'action': 'Use human-review entry; keep acceptance scoring denominator zero'},
            {'id': 'update-origin-isolation', 'stage': 'offline_development',
             'category': 'provenance_runtime_path',
             'observation': 'First isolated update validation looked in historical runtime and failed',
             'action': 'Trusted explicit origin_runtime_dir repair; failed first output and v2/v3 success retained'},
            {'id': 'test-environment-and-ui-count', 'stage': 'offline_development',
             'category': 'environment_or_contract',
             'observation': 'Temporary-directory permission failures and old eight-tab expectation retained',
             'action': 'Authorized new temporary paths and first-eight-plus-ninth tab assertion; final pre-live 355 tests pass'}],
        'test_feedback_policy': 'No Agent, retrieval, label or scoring revision based on final test outcomes',
        'pending_is_not_pass': True})
    print(json.dumps({'live_runs': len(rows), 'outputs': output_names}))


if __name__ == '__main__':
    main()
