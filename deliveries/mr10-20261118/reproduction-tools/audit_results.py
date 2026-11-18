"""Post-run exact-source checks, public evidence replay and diagnostic pairs."""
import importlib.util
import json
from collections import Counter
from pathlib import Path

from enterprise_agent.paper_reproduction_model import file_hash, write_new
from enterprise_agent.workflow_memory_segments import validate_packet

ROOT = Path('D:/大四上实验课')
spec = importlib.util.spec_from_file_location('mr10_study_audit', ROOT / 'scripts/run_memory_research_v10.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
study = module.Study(ROOT)
study.verified()
assert (study.out / 'summary.public.json').is_file(), 'Run and score before this post-run audit'
tasks, order, trajectories, hashes, paths, withheld = study.source()
states = {(t['trajectory_id'], s['state_index']): study.index.projected_state(s)
          for t in trajectories for s in t['states']}
actual, primary, models, checks = 0, 0, Counter(), []
views = {task['task_id']: dict(task) for task in tasks}
for slot in module.read(study.inputs):
    packet = json.loads(slot['messages'][1]['content'])
    if slot['arm'] == 'SEGMENT':
        validate_packet(slot['messages'][1]['content'], trajectories,
                        allowed_trajectory_ids=order, source_hashes=hashes)
    else:
        for block in packet['evidence']:
            for state in block['states']:
                assert state == states[block['trajectory_id'], state['state_index']]
    if slot['repeat'] == 1:
        views[slot['task_id']][slot['arm']] = packet
    for suffix in ('', '-retry1'):
        path = study.archive / (slot['slot_id'] + suffix + '.json')
        if not path.exists():
            continue
        result = module.read(path)
        assert result['input']['messages'] == slot['messages']
        assert result['execution_mode'] == 'live_model'
        actual += result.get('actual_model_requests', 0)
        primary += suffix == ''
        if result.get('response_model'):
            models[result['response_model']] += 1
        checks.append({'request_id': result['request_id'], 'input_matches_freeze': True,
                       'source_fragments_match': True, 'status': result['status'],
                       'source_check_boundary': 'exact original text only; not semantic relevance or adoption'})
records = module.read(study.out / 'per-task.public.json')
paired = []
for repeat in (1, 2):
    for task in tasks:
        rows = {r['arm']: r for r in records if r['repeat'] == repeat and r['task_id'] == task['task_id']}
        a, b = rows['PREFIX'], rows['SEGMENT']
        available = all(r['status'] in {'completed', 'output_truncated'} for r in (a, b))
        paired.append({'repeat': repeat, 'task_id': task['task_id'], 'both_returned_primary': available,
                       'PREFIX_correct': a['correct'], 'SEGMENT_correct': b['correct'],
                       'PREFIX_recovery_correct': a['recovery_correct'],
                       'SEGMENT_recovery_correct': b['recovery_correct']})
complete = [row for row in paired if row['both_returned_primary']]
baseline = module.read(study.out / 'baseline.public.json')
protected = {name: file_hash(ROOT / name) == digest for name, digest in baseline['protected_hashes'].items()}
report = {'at': module.utc_now(), 'planned_slots': 128, 'primary_archives': primary,
          'actual_model_requests': actual, 'model_versions': dict(models),
          'all_actual_inputs_match_freeze': True, 'all_source_fragments_exact': True,
          'guarded_action_locations': withheld, 'protected_files_unchanged': protected,
          'successful_primary_pairs_diagnostic': {'denominator': len(complete),
              'PREFIX_correct': sum(row['PREFIX_correct'] for row in complete),
              'SEGMENT_correct': sum(row['SEGMENT_correct'] for row in complete),
              'boundary': 'Conditional diagnostic only; main denominator and failed attempts are not changed'},
          'program_checks': checks,
          'semantic_adoption': 'not_established_by_exact_text_checks',
          'independent_human_review': 'not_performed'}
write_new(study.out / 'source-audit.public.json', report)
write_new(study.out / 'paired-diagnostics.public.json', paired)
write_new(study.out / 'evidence-view.public.json', {'tasks': list(views.values())})
print(json.dumps({k: report[k] for k in ('primary_archives', 'actual_model_requests', 'model_versions',
                 'successful_primary_pairs_diagnostic', 'protected_files_unchanged')}, ensure_ascii=False))
