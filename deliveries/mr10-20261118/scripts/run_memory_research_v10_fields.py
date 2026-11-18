"""MR10: frozen public workflow-memory retrieval and real reader comparison."""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
from collections import Counter
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import httpx
import numpy as np

from enterprise_agent.memory_research_v3_analysis import billing_cost
from enterprise_agent.paper_methods_runtime import PaperMethodsBudget, PaperMethodsRuntime
from enterprise_agent.paper_reproduction_model import Connection, file_hash, utc_now, write_new
from enterprise_agent.workflow_memory_fields import ObservationRetrieval
from enterprise_agent.workflow_memory_segments import SegmentRetrieval, validate_packet

VERSION = '20261118-fields'
ARMS = ('MIXED', 'OBSERVATION')
LIMITS = {'agent_runs': 1, 'model_requests': 256, 'tokens': 12000000}
RATES = {'cache_hit_input': .04, 'cache_miss_input': 2., 'output': 8.}
AUTH_QUOTE = '我现在就让你再进行1-2次完整的搜寻论文阅读论文实验论文并且修改现有架构来让效果更好的任务，不要担心预算和token花费，继续完成我的任务'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def lines(path):
    return [json.loads(s) for s in path.read_text(encoding='utf-8').splitlines() if s.strip()]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class Study:
    def __init__(self, root):
        self.root = root.resolve()
        self.out = root / 'artifacts/memory_research/mr-v10' / VERSION
        self.runtime = root / 'runtime/memory_research/mr-v10' / VERSION
        self.old = root / 'artifacts/memory_research/mr-v9/longmemeval-v2-20261106'
        self.ingest = root / 'runtime/memory_research/mr-v9/longmemeval-v2-20261106/ingestion'
        self.inputs = self.runtime / 'reader-inputs.json'
        self.archive = self.runtime / 'mr-v8/requests'
        self.ledger = self.runtime / 'mr-v8/budget.sqlite3'
        self.auth = self.out / 'mr-v8/authorization.json'
        self.official = root / 'runtime/memory_research/mr-v9/longmemeval-v2-feasibility/code/evaluation__qa_eval_metrics.py'
        self.index = load('mr10_baseline', self.old / 'reading/index_windows.py')
        sys.path.insert(0, str(self.old / 'reading-ui-actions'))
        self.guard = load('mr10_guard', self.old / 'reading-content-guard/guard.py')
        self.scorer = load('mr10_score', self.old / 'reading/deterministic_score.py')

    def cfg(self):
        return replace(Connection.from_file(self.root / 'config/model.json'),
                       temperature=0, request_timeout_seconds=45, thinking_mode='disabled')

    def source(self):
        ready = read(self.old / 'ingestion/ready.public.json')
        acquisition = read(self.old / 'ingestion/acquisition.public.json')
        assert ready['whole_source_verified'] and acquisition['whole_source_verified']
        assert acquisition['committed_stream_sha256'] == '363cec9a8e87aa8d9101ce4e600aadbf7031d674056ebe4f969e8424abc5f3c6'
        reader = self.ingest / 'reader'
        question_path, order_path = reader / 'questions.public.jsonl', reader / 'history-order.public.json'
        assert file_hash(question_path) == ready['public_question_file_sha256']
        assert file_hash(order_path) == ready['history_order_file_sha256']
        tasks, order = lines(question_path), read(order_path)
        assert len(tasks) == 32 and len(order) == 100
        assert all(set(t) == {'task_id', 'question'} for t in tasks)
        registrations = {r['neutral_trajectory_id']: r for r in acquisition['projections']}
        trajectories, hashes, paths, withheld = [], {}, [question_path, order_path], []
        for identifier in order:
            path = reader / 'trajectories' / (identifier + '.json')
            digest = file_hash(path)
            assert digest == registrations[identifier]['projection_sha256']
            raw = read(path)
            assert raw['trajectory_id'] == identifier
            states = []
            for state in raw['states']:
                guarded = self.guard.guard_state(state)
                if guarded.pop('action_withheld'):
                    withheld.append([identifier, state['state_index']])
                assert not self.guard.risky(guarded['action'])
                states.append(guarded)
            trajectories.append({'trajectory_id': identifier, 'states': states})
            hashes[identifier] = digest
            paths.append(path)
        return tasks, order, trajectories, hashes, paths, withheld

    def prepare(self):
        tasks, order, trajectories, hashes, paths, withheld = self.source()
        indexes, build = {}, {}
        for arm, cls in zip(ARMS, (SegmentRetrieval, ObservationRetrieval), strict=True):
            started = time.perf_counter()
            indexes[arm] = cls(trajectories, allowed_trajectory_ids=order, source_hashes=hashes)
            build[arm] = time.perf_counter() - started
        packages, observations = {}, []
        prior = read(self.root / 'runtime/memory_research/mr-v10/20261118-segments-v2/reader-inputs.json')
        old_packets = {s['task_id']: s['messages'][1]['content'] for s in prior if s['arm'] == 'SEGMENT'}
        for task in tasks:
            for arm in ARMS:
                started = time.perf_counter()
                package = indexes[arm].pack(task['question'], max_bytes=24000)
                elapsed = time.perf_counter() - started
                validate_packet(package['body'], trajectories, allowed_trajectory_ids=order,
                                source_hashes=hashes, max_bytes=24000)
                if arm == 'MIXED':
                    assert package['body'] == old_packets[task['task_id']], 'Original arm changed'
                assert json.loads(package['body'])['question'] == task['question']
                packages[task['task_id'], arm] = package
                observations.append({'task_id': task['task_id'], 'arm': arm,
                    'retrieval_seconds': elapsed, **{k: v for k, v in package.items() if k != 'body'}})
        slots = []
        for repeat in (1, 2):
            for position, task in enumerate(tasks):
                for arm in ARMS if (position + repeat) % 2 else ARMS[::-1]:
                    slots.append({'slot_id': f"r{repeat}-{task['task_id']}-{arm}", 'repeat': repeat,
                        'task_id': task['task_id'], 'arm': arm,
                        'messages': [{'role': 'system', 'content': self.index.SYSTEM},
                                     {'role': 'user', 'content': packages[task['task_id'], arm]['body']}]})
        changed = sum(packages[t['task_id'], ARMS[0]]['body'] != packages[t['task_id'], ARMS[1]]['body'] for t in tasks)
        state_changed = sum(packages[t['task_id'], ARMS[0]]['source_state_ids'] != packages[t['task_id'], ARMS[1]]['source_state_ids'] for t in tasks)
        assert state_changed >= 8, 'Insufficient actual source-state intervention'
        write_new(self.inputs, slots)
        write_new(self.out / 'packing.public.json', {'records': observations,
            'withheld_action_locations': withheld, 'index_build_seconds': build})
        paths += [self.inputs, Path(__file__), self.out / 'evaluator-hash.public.json',
            self.root / 'src/enterprise_agent/workflow_memory_segments.py',
            self.root / 'src/enterprise_agent/workflow_memory_fields.py',
            self.root / 'scripts/run_memory_research_v10.py',
            self.root / 'docs/memory-research-mr10/round2-protocol.md',
            self.old / 'reading/index_windows.py', self.old / 'reading-content-guard/guard.py',
            self.old / 'reading-ui-actions/content_boundary.py', self.old / 'reading/deterministic_score.py',
            self.official, self.root / 'src/enterprise_agent/paper_methods_runtime.py',
            self.root / 'src/enterprise_agent/paper_reproduction_model.py']
        write_new(self.out / 'freeze.public.json', {'at': utc_now(), 'tasks': [t['task_id'] for t in tasks],
            'slots': len(slots), 'repeats': 2, 'cohort': 'existing_public_development_regression',
            'changed_packets': changed, 'changed_state_sets': state_changed,
            'mixed_matches_round1_segment_inputs': True, 'provider': self.cfg().public_dict(),
            'files': {str(p.relative_to(self.root)).replace(chr(92), '/'): file_hash(p) for p in paths},
            'answer_labels_read': False, 'model_calls': 0})
        print(json.dumps({'slots': len(slots), 'changed_packets': changed,
            'changed_state_sets': state_changed, 'source_states': sum(len(t['states']) for t in trajectories),
            'withheld_actions': len(withheld)}), flush=True)

    def verified(self):
        freeze = read(self.out / 'freeze.public.json')
        for name, digest in freeze['files'].items():
            if file_hash(self.root / name) != digest:
                raise ValueError('Frozen file changed: ' + name)
        assert freeze['provider'] == self.cfg().public_dict()
        return freeze

    def authorization(self, ledger, mock=False):
        return {'schema_version': 'memory-research-budget-v8', 'experiment_id': 'mr-v8-mr10-' + VERSION,
                'status': 'contract_test' if mock else 'approved', 'authorized_by': 'user',
                'authorized_at': utc_now(), 'user_authorization_quote': 'offline fixture' if mock else AUTH_QUOTE,
                'ledger_path': str(ledger), 'allowed_kinds': ['actor', 'reader'], 'limits': LIMITS,
                'limits_source': 'engineering_protocol'}

    def preflight(self):
        freeze = self.verified()
        self.scorer.assert_contract(self.scorer.load_scorer(self.official))
        observed = []

        def transport(payload):
            observed.append(payload)
            return {'choices': [{'message': {'content': r'\boxed{UNKNOWN}'}, 'finish_reason': 'stop'}],
                    'model': self.cfg().model_name, 'usage': {'prompt_tokens': 100, 'completion_tokens': 10,
                    'total_tokens': 110, 'prompt_cache_hit_tokens': 0, 'prompt_cache_miss_tokens': 100}}

        # Keep the mock-wire ledger as an auditable artifact. SQLite context
        # managers commit but do not necessarily release handles on Windows.
        with nullcontext(self.out / 'offline-wire') as folder:
            base = Path(folder) / 'mr-v8'
            ledger, auth = base / 'budget.sqlite3', base / 'authorization.json'
            write_new(auth, self.authorization(ledger, True))
            budget = PaperMethodsBudget(ledger, auth, allow_contract=True, protocol='mr-v8')
            reader = PaperMethodsRuntime(budget, self.cfg(), base / 'requests', transport=transport,
                                         accounting_mode='known_success_actual_v2')
            for slot in read(self.inputs):
                name = slot['slot_id']
                reader.begin_task(name)
                result = reader.text_request(name, 'reader', slot['messages'], task_id=name, max_output_tokens=128)
                assert result['status'] == 'completed' and result['execution_mode'] == 'contract_test_mock'
                assert result['input']['messages'] == observed[-1]['messages'] == slot['messages']
        assert len(observed) == freeze['slots']
        write_new(self.out / 'preflight.public.json', {'passed': True, 'mock_requests': len(observed),
                  'actual_requests': 0, 'scored_public_questions': 0, 'evaluator_labels_read': False,
                  'input_sha256': file_hash(self.inputs), 'freeze_sha256': file_hash(self.out / 'freeze.public.json')})
        print('All frozen messages, source inputs and official scorer fixture contracts passed.', flush=True)

    def run(self):
        freeze = self.verified()
        check = read(self.out / 'preflight.public.json')
        assert check['passed'] and check['input_sha256'] == file_hash(self.inputs)
        cfg = self.cfg()
        with httpx.Client(timeout=20, trust_env=False) as client:
            response = client.get(cfg.base_url.rstrip('/').removesuffix('/v1') + '/user/balance',
                                  headers={'Authorization': 'Bearer ' + cfg.secret()})
            available = response.status_code == 200 and response.json().get('is_available') is True
        write_new(self.out / 'provider-preflight.public.json', {'at': utc_now(), 'http_status': response.status_code,
                  'available': available, 'model_requests': 0})
        if not available:
            raise RuntimeError('Provider balance unavailable; no reader calls started')
        write_new(self.auth, self.authorization(self.ledger))
        budget = PaperMethodsBudget(self.ledger, self.auth, protocol='mr-v8')
        reader = PaperMethodsRuntime(budget, cfg, self.archive, accounting_mode='known_success_actual_v2')
        write_new(self.out / 'live-start.public.json', {'at': utc_now(), 'slots': freeze['slots']})
        attempts, consecutive, stop = [], 0, None
        try:
            for slot in read(self.inputs):
                name = slot['slot_id']
                reader.begin_task(name)
                for attempt in (1, 2):
                    request_id = name if attempt == 1 else name + '-retry1'
                    result = reader.text_request(request_id, 'reader', slot['messages'], task_id=name, max_output_tokens=128)
                    assert result['input']['messages'] == slot['messages']
                    attempts.append({'slot': name, 'attempt': attempt, 'status': result['status'],
                                     'request_id': request_id, 'error_type': result.get('error_type')})
                    print(json.dumps(attempts[-1]), flush=True)
                    if result['status'] in {'completed', 'output_truncated'}:
                        consecutive = 0
                        break
                    # Finite transport retries only; never repair answer based on scoring.
                    error = result.get('error_type', '')
                    if error not in {'URLError', 'TimeoutError', 'ConnectionError', 'RemoteDisconnected',
                                     'ReadTimeout', 'ConnectError', 'ConnectTimeout', 'SSLError'}:
                        consecutive += 1
                        break
                    if attempt == 1:
                        time.sleep(2)
                    else:
                        consecutive += 1
                if attempts[-1].get('error_type') == 'HTTPError':
                    stop = 'http_failure_status_unavailable_no_blind_retry'
                    break
                if consecutive >= 3:
                    stop = 'three_unrecovered_provider_errors'
                    break
        finally:
            write_new(self.out / 'live-checkpoint.public.json', {'at': utc_now(), 'attempts': attempts,
                      'stop': stop, 'actual_agent_runs': 0, 'planned_reader_slots': freeze['slots'],
                      'budget': budget.summary()})

    def analyze(self):
        self.verified()
        checkpoint = read(self.out / 'live-checkpoint.public.json')
        assert file_hash(self.ingest / 'evaluator/questions.evaluator.jsonl') == read(
            self.out / 'evaluator-hash.public.json')['sha256']
        references = {r['task_id']: r for r in lines(self.ingest / 'evaluator/questions.evaluator.jsonl')}
        scorer = self.scorer.load_scorer(self.official)
        records, raw_by_arm = [], {arm: [] for arm in ARMS}
        for slot in read(self.inputs):
            path = self.archive / (slot['slot_id'] + '.json')
            primary = read(path) if path.exists() else {}
            retry_path = self.archive / (slot['slot_id'] + '-retry1.json')
            retry = read(retry_path) if retry_path.exists() else {}
            if primary:
                assert primary['input']['messages'] == slot['messages']
            ref = references[slot['task_id']]
            correct, unknown = self.scorer.exact_score(scorer, primary.get('text'), ref['answer'], ref['eval_function'])
            recovered, _ = self.scorer.exact_score(scorer, (retry or primary).get('text'), ref['answer'], ref['eval_function'])
            records.append({k: slot[k] for k in ('slot_id', 'repeat', 'task_id', 'arm')} | {
                'status': primary.get('status', 'not_run'), 'correct': correct, 'unknown': unknown,
                'recovery_correct': recovered, 'primary_tokens': (primary.get('usage') or {}).get('total_tokens'),
                'primary_elapsed': primary.get('elapsed_seconds'), 'had_retry': bool(retry)})
            raw_by_arm[slot['arm']] += [v for v in (primary, retry) if v]
        groups = {}
        for arm in ARMS:
            rows = [r for r in records if r['arm'] == arm]
            requests = raw_by_arm[arm]
            groups[arm] = {'unique_tasks': 32, 'repeats': 2, 'denominator': len(rows),
                'correct': sum(r['correct'] for r in rows), 'recovery_correct': sum(r['recovery_correct'] for r in rows),
                'per_repeat': {str(rep): sum(r['correct'] for r in rows if r['repeat'] == rep) for rep in (1, 2)},
                'statuses': dict(Counter(r['status'] for r in rows)), 'unknown_answers': sum(r['unknown'] for r in rows),
                'requests': sum(r.get('actual_model_requests', 0) for r in requests),
                'known_tokens': sum((r.get('usage') or {}).get('total_tokens', 0) for r in requests),
                'unknown_usage_requests': sum(not r.get('usage_known') for r in requests),
                'peak_estimate_cny': billing_cost(requests, RATES),
                'elapsed_seconds': sum(r.get('elapsed_seconds', 0) for r in requests)}
        paired, differences = {}, []
        for rep in (1, 2):
            a = {r['task_id']: r for r in records if r['repeat'] == rep and r['arm'] == ARMS[0]}
            b = {r['task_id']: r for r in records if r['repeat'] == rep and r['arm'] == ARMS[1]}
            paired[str(rep)] = dict(Counter(f"{int(a[t]['correct'])}_to_{int(b[t]['correct'])}" for t in a))
            differences.append([int(b[t]['correct']) - int(a[t]['correct']) for t in sorted(a)])
        task_delta = np.mean(differences, axis=0)
        rng = np.random.default_rng(20261118)
        boot = task_delta[rng.integers(0, 32, size=(20000, 32))].mean(axis=1)
        interval = [float(x) for x in np.quantile(boot, [.025, .975])]
        summary = {'at': utc_now(), 'groups': groups, 'paired': paired,
                   'mean_accuracy_difference': float(task_delta.mean()), 'task_cluster_95_interval': interval,
                   'unique_tasks': 32, 'task_result_rows': len(records), 'checkpoint_stop': checkpoint['stop'],
                   'scoring': 'pinned official deterministic functions; primary attempt; all planned slots',
                   'boundary': 'Existing dev regression, text-only context gathering. Not full official benchmark or Agent execution success.',
                   'independent_human_review': 'not_performed', 'source_checks': 'exact fragments; semantic relevance not implied'}
        write_new(self.out / 'per-task.public.json', records)
        write_new(self.out / 'summary.public.json', summary)
        print(json.dumps(summary, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('phase', choices=['prepare', 'preflight', 'run', 'analyze'])
    parser.add_argument('--root', type=Path, required=True)
    args = parser.parse_args()
    if args.phase != 'analyze':
        def prohibit_labels(event, arguments):
            if event == 'open' and isinstance(arguments[0], (str, bytes)):
                filename = str(arguments[0]).replace('\\', '/').casefold()
                if '/evaluator/' in filename or 'evaluator-only' in filename:
                    raise PermissionError('Evaluator files are forbidden in reader phases')
        sys.addaudithook(prohibit_labels)
    study = Study(args.root)
    if args.phase == 'run':
        study.run()
    else:
        with patch('socket.socket.connect', side_effect=AssertionError('Offline stage must not connect')):
            getattr(study, args.phase)()


if __name__ == '__main__':
    main()
