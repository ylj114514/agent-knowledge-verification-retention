"""Final program integrity checks, separately labeled from semantic judgment."""
import collections
import copy
import json
import sqlite3
import sys
from pathlib import Path

ROOT=Path('D:/大四上实验课'); WORK=Path(__file__).parent
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'scripts')]
import run_memory_research_v11_scope_check as m
from enterprise_agent.paper_reproduction_model import file_hash,write_new,utc_now

def main():
 f=m.Formation(ROOT);f.verify()
 plan=m.read(f.inputs);form=m.read(f.out/'formation.public.json')
 review=m.read(f.out/'evaluator/semantic-review.public.json')
 comp=m.read(f.out/'comparison.public.json'); paired=m.read(f.out/'paired-analysis.public.json')
 checks=m.read(f.out/'checks-full/result.public.json')
 assert form['status']=='completed' and len(form['records'])==20
 assert len(review['qa'])==140 and len(review['final'])==140 and len(review['planner'])==35
 before=m.read(f.out/'checks-full/root-databases.before.json')
 after=[{**row,'sha256':file_hash(ROOT/row['path']),'bytes':(ROOT/row['path']).stat().st_size} for row in before]
 assert before==after
 snapshot=f.out/'root-databases.post-live.public.json'
 if snapshot.exists():assert m.read(snapshot)==after
 else:write_new(snapshot,after)
 actual=[];rejection=[];network=[];patch_count=0
 for r in form['records']:
  seed=next(s for s in plan['seeds'] if s['seed_id']==r['seed_id']);answers=[]
  for q in r['qa']:
   pure={'index':q['index'],'question':q['question']};rid=m.qa_id(r,q['index'])
   path=f.archive/(rid+'.json');req=m.read(path)
   assert req['input']['messages']==m.core.answer_messages(seed,pure,r['group'])
   status,answer=m.validate_answer(seed,pure,r['group'],req,f.catalog().verify_quote)
   assert status==q['stage'] and answer==q['answer'];actual.append(req)
   if answer:answers.append(answer)
   if status['validation_status']=='rejected':rejection.append(rid)
   if req['status']=='request_failed':network.append(rid)
   retry=f.archive/(rid+'-retry1.json')
   if retry.exists():
    diag=m.read(retry);assert diag['input']['messages']==req['input']['messages'];actual.append(diag)
  patch=f.archive/(m.patch_id(r)+'.json')
  if len(answers)!=len(r['qa']):assert not patch.exists() and r['draft'] is None
  else:
   req=m.read(patch);assert req['input']['messages']==m.core.revision_messages(seed,answers,system=m.bounded.PATCH_SYSTEM)
   actual.append(req);patch_count+=1
   assert r['draft'] is not None
   original=json.loads(seed['seed_text'])
   bound_original=m.bounded.bind_reference_draft(original,seed['windows'],seed['refs'],f.catalog().verify_quote,formation_id=r['draft']['formation_id'])
   protected=lambda value:{k:value[k] for k in ('object','rules','method_steps')}
   assert protected(r['draft'])==protected(bound_original)
   assert r['protected_fields']['before_sha256']==r['protected_fields']['after_sha256']
   assert r['draft']['status']=='draft' and r['draft']['publication_authorized'] is False
   mutation=copy.deepcopy(bound_original);mutation['object']['text']+=' changed'
   assert protected(mutation)!=protected(bound_original)
 assert len(actual)==154 and patch_count==11 and len(network)==3 and len(rejection)==10
 assert sum(x['usage']['total_tokens'] for x in actual if x.get('usage'))==form['known_tokens']==718838
 assert len(actual)==len({r['request_id'] for r in actual})
 with sqlite3.connect(f.ledger.as_uri()+'?mode=ro',uri=True) as conn:
  cols=[r[1] for r in conn.execute('pragma table_info(requests)')]
  rows=[dict(zip(cols,r)) for r in conn.execute('select * from requests')]
  episode_count=conn.execute('select count(*) from episodes').fetchone()[0]
 assert {r['request_id'] for r in rows}=={r['request_id'] for r in actual}
 assert sum(r['actual_calls'] for r in rows)==154 and episode_count==0
 assert all(r['status'] not in {'reserved','pending','running'} for r in rows)
 for group in ('FREE','FIELDS'):
  slots={r['slot_id'] for r in form['records'] if r['group']==group}
  qa=[r for r in review['qa'] if r['slot_id'] in slots]
  assert len(qa)==70
  assert sum(r['status']=='supported' for r in qa)==comp['metrics']['groups'][group]['qa_supported']['n']
 assert comp['official_task_accuracy'] is None and comp['published_cards']==0 and comp['complete_agent_runs']==0
 assert checks['pytest_returncode']==checks['ruff_returncode']==0
 assert m.read(f.out/'ui-capture/acceptance.json')['passed']
 old=m.read(f.out/'report-manifest.public.json'); latest=(ROOT/'docs/research-latest.md').read_bytes()
 assert len(latest)>0 and old['old_latest_preserved']
 result={'at':utc_now(),'integrity_passed':True,'semantic_findings_complete':True,
  'program_checks':'Actual payload equality, frozen hashes, deterministic citation binding, complete denominator/slot/ledger correspondence, protected original fields and root DB hashes',
  'assistant_semantic_review':'Actual source-reading decisions for 140 QA slots, 140 original final-item mappings and all 3 added final items; unresolved and unavailable observations retained',
  'independent_human_review':False,'published_cards':0,'frozen_inputs_unchanged':True,'root_databases_unchanged':True,
  'new_primary_qa':140,'actual_patch_calls':patch_count,'prerequisite_blocked_patch_slots':9,
  'actual_requests':154,'diagnostic_requests':3,'network_failed_primaries':network,'structure_rejected_qa':rejection,
  'unknown_usage_requests':3,'known_tokens':718838,'ledger_charged_tokens':sum(r['charged_tokens'] for r in rows),
  'ledger_status_counts':dict(collections.Counter(r['status'] for r in rows)),'complete_agent_runs':episode_count,
  'qa_semantic_unassessed':13,'qa_semantic_ambiguous':15,'final_original_items_unassessed':64,
  'all_final_output_indexes_reviewed':True,'citation_locations_verified':review['citations_verified'],
  'evaluator_input_isolation':'Frozen expected payload equality checked for every real call; evaluator reviews and tags are not among payload builders',
  'legacy_frozen_configuration_preserved':True,'visual_check':'v1 overlap retained; v2 inspected without overlap, data unchanged',
  'main_result':'No default replacement or publication; semantic support and full workflow coverage did not jointly improve',
  'not_proven':['official benchmark accuracy','new-task transfer','correct downstream method adoption','independent human validation','stable efficiency or accuracy gains'],
  'record_hashes':{name:file_hash(f.out/name) for name in ('freeze.public.json','formation.public.json','formation.public.cost.json','comparison.public.json','paired-analysis.public.json','evaluator/semantic-review.public.json')}}
 write_new(f.out/'self-check.public.json',result)
 print(json.dumps(result,ensure_ascii=False))

if __name__=='__main__':main()
