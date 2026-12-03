import hashlib
import json
import subprocess
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path('D:/大四上实验课');WORK=Path(__file__).parent
OUT=ROOT/'artifacts/memory_research/mr-v11/20261202-draft-intake-v1'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
OUT.mkdir(exist_ok=False)
paths=[ROOT/'AGENTS.md',ROOT/'docs/research-latest.md',ROOT/'config/model.json',ROOT/'config/retrieval.json',
 ROOT/'src/enterprise_agent/knowledge_store.py',ROOT/'src/enterprise_agent/knowledge_validation.py',
 ROOT/'src/enterprise_agent/workflow_source_adapter.py',ROOT/'src/enterprise_agent/integration_ui.py']
paths+=list((ROOT/'runtime').glob('*.sqlite3*'))
paths+=list((ROOT/'data/indexes').glob('*/manifest.json'))
paths += [ROOT/'artifacts/memory_research/mr-v11/20261201-factored-check-v1'/n for n in ('freeze.public.json','formation.public.json','comparison.public.json')]
g=lambda args:subprocess.check_output(['D:/Git/cmd/git.exe','-C',str(ROOT),*args]).decode('utf-8')
baseline={'at':datetime.now(timezone.utc).isoformat(),'head':g(['rev-parse','HEAD']).strip(),
 'tracked_status':g(['status','--short','--untracked-files=no']),
 'files':[{'path':p.relative_to(ROOT).as_posix(),'sha256':sha(p),'bytes':p.stat().st_size} for p in paths if p.is_file()],
 'root_database_hashes':{p.relative_to(ROOT).as_posix():sha(p) for p in (ROOT/'runtime').glob('*.sqlite3*') if p.is_file()},
 'configuration_values_exported':False,'existing_experiment_processes_at_start':0}
for name,data in [('baseline.public.json',baseline),('ledger.public.json',{'kind':'engineering_only','model_calls_authorized_for_this_protocol':0,'agent_runs':0,'actual_requests':0,'tokens':0,'model_cost_cny':0,'note':'No inference is required. Historical requests stay in their original ledger.'})]:
 with (OUT/name).open('x',encoding='utf-8') as f:json.dump(data,f,ensure_ascii=False,indent=2)
# Only baseline source files; never copy private configuration or databases.
snap=OUT/'baseline-code';snap.mkdir()
for p in paths:
 if p.is_file() and p.suffix=='.py':(snap/p.name).write_bytes(p.read_bytes())
check=(WORK.parent/'memory-round-20261201/run_full_checks.py').read_text(encoding='utf-8')
check=check.replace('20261201-factored-check-v1','20261202-draft-intake-v1').replace('mr11-factored-20261201-check1','mr11-intake-20261202-check1')
with (WORK/'run_full_checks.py').open('x',encoding='utf-8') as f:f.write(check)
print(json.dumps({'out':str(OUT),'baseline_files':len(baseline['files']),'model_requests':0},ensure_ascii=False))
