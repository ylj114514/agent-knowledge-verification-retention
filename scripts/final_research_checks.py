"""Preservation and actual-run accounting for rn-v1; never replace output."""

import argparse
import hashlib
import json
import sqlite3
import subprocess
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'artifacts/research_next/rn-v1'


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def write_new(path, value):
    with path.open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)


def main():
    parser = argparse.ArgumentParser(description='Preserve original acceptance output; select a new version')
    parser.add_argument('--output-name', default='acceptance.public.json')
    parser.add_argument('--ui-junit', default='tests-ui-presentation.junit.xml')
    args = parser.parse_args()
    if (Path(args.output_name).name != args.output_name or not args.output_name.endswith('.public.json')
            or Path(args.ui_junit).name != args.ui_junit or not args.ui_junit.endswith('.xml')):
        raise ValueError('Use versioned report basenames within rn-v1')
    if (OUT / args.output_name).exists():
        raise ValueError('Choose a new acceptance version instead of replacing results')
    baseline = json.loads((OUT / 'baseline.json').read_text(encoding='utf-8'))
    preserved = {name: checksum for name, checksum in baseline['files'].items()
                 if name.startswith(('data/', 'models/', 'artifacts/'))
                 or name in {'config/retrieval.json', 'config/retrieval_frozen.json',
                             'prompts/system.txt', 'prompts/system_rag.txt',
                             'prompts/system_verification.txt', 'prompts/system_retention.txt'}}
    changed = [name for name, checksum in preserved.items()
               if not (ROOT / name).is_file() or digest(ROOT / name) != checksum]
    missing_rows = {}
    for key, old in baseline['historical_rows'].items():
        database, table = key.split(':', 1)
        path = ROOT / 'runtime' / database
        with sqlite3.connect(path.as_uri() + '?mode=ro', uri=True) as db:
            db.row_factory = sqlite3.Row
            identifier = '"' + table.replace('"', '""') + '"'
            current = {hashlib.sha256(json.dumps(dict(row), ensure_ascii=False,
                sort_keys=True).encode()).hexdigest() for row in db.execute('SELECT * FROM ' + identifier)}
        missing_rows[key] = sorted(set(old) - current)
    suites = ET.parse(OUT / 'tests-final.junit.xml').getroot()
    tests = {key: sum(int(s.get(key, '0')) for s in suites.iter('testsuite'))
             for key in ('tests', 'failures', 'errors', 'skipped')}
    ui_suites = ET.parse(OUT / args.ui_junit).getroot()
    ui_tests = {key: sum(int(s.get(key, '0')) for s in ui_suites.iter('testsuite'))
                for key in ('tests', 'failures', 'errors', 'skipped')}
    frozen = json.loads((OUT / 'freeze-test-v2.public.json').read_text(encoding='utf-8'))
    frozen_changes = [name for name, checksum in frozen['hashes'].items()
                      if not (ROOT / name).is_file() or digest(ROOT / name) != checksum]
    presentation_only = {'src/enterprise_agent/research_ui.py'}
    live = {}
    for name in ('experiment-dev-live-v1', 'experiment-live-v1'):
        path = OUT / name / 'summary.public.json'
        live[name] = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'status': 'not_run'}
    updates = json.loads((OUT / 'updates-v3/summary.public.json').read_text(encoding='utf-8'))
    facts = json.loads((OUT / 'corpus/facts.public.json').read_text(encoding='utf-8'))
    code_paths = [*ROOT.glob('src/enterprise_agent/*.py'), *ROOT.glob('prompts/*experiment*.txt'),
                  ROOT / 'app.py']
    modifications = subprocess.check_output(['git', 'diff', '--name-only'], cwd=ROOT).decode().splitlines()
    value = {'experiment_version': 'rn-v1', 'created_at': datetime.now(timezone.utc).isoformat(),
             'baseline_commit': baseline['commit'], 'tests': tests,
             'report_name': args.output_name, 'presentation_junit': args.ui_junit,
             'post_live_presentation_tests': ui_tests,
             'freeze_integrity': {'changed_frozen_paths': frozen_changes,
                 'agent_data_retrieval_scoring_unchanged': not (set(frozen_changes) - presentation_only),
                 'reason': 'Only research result display was arranged after live calls; no test-guided Agent tuning'},
             'preservation': {'passed': not changed and not any(missing_rows.values()),
                 'immutable_files_checked': len(preserved), 'changed_original_files': changed,
                 'missing_old_rows': missing_rows},
             'source_hashes': {p.relative_to(ROOT).as_posix(): digest(p) for p in code_paths},
             'modified_preexisting_files': modifications, 'live_runs': live,
             'updates': updates,
             'human_review': {'fact_denominator': len(facts['facts']),
                 'independent_approved': sum(f.get('independent_human_review', {}).get('status') == 'approved'
                                             for f in facts['facts']),
                 'boundary': 'Assistant/program checks are separate; pending is not a pass'},
             'unverified': ['No causal accuracy improvement established',
                 'New main claims lack independent arithmetic tasks (calculation denominator zero)',
                 'Independent financial label/method review pending', 'No real correction experiment',
                 'Single-repeat exploratory runs do not estimate run-to-run variation',
                 'Provider backend version and monetary prices may be unavailable']}
    write_new(OUT / args.output_name, value)
    print(json.dumps({'tests': tests, 'preserved': value['preservation']['passed'],
                     'fact_review_pending': len(facts['facts']) - value['human_review']['independent_approved']},
                    ensure_ascii=False))


if __name__ == '__main__':
    main()
