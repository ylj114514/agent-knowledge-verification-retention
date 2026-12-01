"""Snapshot existing evidence and preregister evaluation; never calls a model."""
import hashlib
import json
import subprocess
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path('D:/大四上实验课')
OUT=ROOT/'artifacts/memory_research/mr-v11/20261201-factored-check-v1'
OLD=ROOT/'artifacts/memory_research/mr-v11/20261129-bounded-unknown-v1'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def new(p,v):
 p.parent.mkdir(parents=True,exist_ok=True)
 with p.open('x',encoding='utf-8') as f:json.dump(v,f,ensure_ascii=False,indent=2)
plan=read(ROOT/'runtime/memory_research/mr-v11/20261129-bounded-unknown-v1/formation-inputs.json')
selected={}
for s in sorted(plan['seeds'],key=lambda s:(s['source_id'],s['seed_id'])):
 selected.setdefault(s['source_id'],s)
old=read(OLD/'evaluator/baseline-unknown-review.json')
ids={s['seed_id'] for s in selected.values()}
rows=[r for r in old['records'] if r['seed_id'] in ids]
assert len(rows)==5 and sum(len(r['items']) for r in rows)==35
for row in rows:
 s=selected[row['source_id']]
 assert [i['original_text'] for i in row['items']]==json.loads(s['seed_text'])['not_established']
statuses=Counter(i['status'] for r in rows for i in r['items'])
new(OUT/'evaluator/baseline-review.json',{
 'schema_version':'factored-baseline-v1','created_at_utc':datetime.now(timezone.utc).isoformat(),
 'evaluation_only':True,'must_not_enter_model_input':True,'reviewer_kind':'development_assistant',
 'independent_human_review':False,'selection':'lexicographically first seed per registered source, without label-based selection',
 'source_review':str(OLD/'evaluator/baseline-unknown-review.json'),
 'source_review_sha256':sha(OLD/'evaluator/baseline-unknown-review.json'),
 'status_definitions':old['status_definitions'],'counts':dict(statuses),'records':rows,
 'new_outputs_seen':False,'new_model_calls':0})
tracked=subprocess.check_output(['D:/Git/cmd/git.exe','-C',str(ROOT),'status','--porcelain','-uno'],text=True)
head=subprocess.check_output(['D:/Git/cmd/git.exe','-C',str(ROOT),'rev-parse','HEAD'],text=True).strip()
files={p.relative_to(ROOT).as_posix():sha(p) for p in (ROOT/'runtime').glob('*.sqlite3*') if p.is_file()}
new(OUT/'baseline.public.json',{'at':datetime.now(timezone.utc).isoformat(),'head':head,
 'tracked_changes_before':tracked,'root_database_hashes':files,
 'old_frozen_manifest_sha256':sha(OLD/'freeze.public.json'),
 'old_inputs_sha256':sha(ROOT/'runtime/memory_research/mr-v11/20261129-bounded-unknown-v1/formation-inputs.json'),
 'old_results_sha256':sha(OLD/'comparison.public.json'),
 'original_documents_indexes_cards_unchanged':True,'selected_seed_ids':sorted(ids),
 'independent_sources':5,'original_unknowns':35,'baseline_status_counts':dict(statuses)})
print(json.dumps({'selected':sorted(ids),'statuses':dict(statuses),'output':str(OUT)},ensure_ascii=False))
