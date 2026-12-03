"""Create one new scope-representation experiment baseline without model calls."""
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path('D:/大四上实验课')
WORK = Path(__file__).parent
OUT = ROOT / 'artifacts/memory_research/mr-v11/20261203-scope-fields-v1'
GIT = 'D:/Git/cmd/git.exe'
def sha(p):
    h = hashlib.sha256()
    with p.open('rb') as stream:
        for b in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(b)
    return h.hexdigest()
def entry(p):
    return {'path': p.relative_to(ROOT).as_posix(), 'bytes': p.stat().st_size, 'sha256': sha(p)}
def main():
    OUT.mkdir(parents=True, exist_ok=False)
    selected = ['AGENTS.md', 'config/model.json', 'config/retrieval.json',
        'docs/research-latest.md', 'src/enterprise_agent/knowledge_store.py',
        'src/enterprise_agent/knowledge_validation.py', 'src/enterprise_agent/integration_ui.py',
        'src/enterprise_agent/workflow_factored_check.py', 'src/enterprise_agent/workflow_source_adapter.py',
        'scripts/run_memory_research_v11_factored_check.py',
        'scripts/run_memory_research_v11_bounded_unknown.py',
        'artifacts/memory_research/mr-v11/20261201-factored-check-v1/formation.public.json',
        'artifacts/memory_research/mr-v11/20261201-factored-check-v1/freeze.public.json',
        'artifacts/memory_research/mr-v11/20261202-draft-intake-v1/completion-20261203.public.json']
    cfg = json.loads((ROOT / 'config/model.json').read_text(encoding='utf-8-sig'))
    data = {'at_utc': datetime.now(timezone.utc).isoformat(),
            'head': subprocess.check_output([GIT, 'rev-parse', 'HEAD'], cwd=ROOT).decode().strip(),
            'tracked_status': subprocess.check_output([GIT, 'status', '--short', '--untracked-files=no'], cwd=ROOT).decode(),
            'files': [entry(ROOT / p) for p in selected],
            'root_databases': [entry(p) for p in sorted((ROOT / 'runtime').glob('*.sqlite3*')) if p.is_file()],
            'provider': {k: cfg.get(k) for k in ('model_name', 'temperature', 'thinking_mode', 'max_output_tokens')},
            'private_model_config_content_exported': False, 'model_calls': 0}
    with (OUT / 'baseline.public.json').open('x', encoding='utf-8') as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
    old = WORK.parent / 'memory-round-20261202/run_full_checks.py'
    code = old.read_text(encoding='utf-8').replace('20261202-draft-intake-v1', '20261203-scope-fields-v1').replace('mr11-intake-20261202-check1', 'mr11-scope-20261203-check1')
    with (WORK / 'run_full_checks.py').open('x', encoding='utf-8') as stream:
        stream.write(code)
    print(json.dumps({'baseline_files': len(selected), 'model_calls': 0, 'head': data['head']}))
if __name__ == '__main__':
    main()
