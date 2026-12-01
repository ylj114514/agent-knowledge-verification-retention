"""Reconcile actual request inputs, source bindings and an independent ledger."""
import importlib.util
import json
import sys
from pathlib import Path
ROOT=Path('D:/大四上实验课')
WORK=Path(__file__).parent
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'scripts')]
import run_memory_research_v11_factored_check as m
from enterprise_agent.paper_reproduction_model import file_hash,write_new,utc_now
from enterprise_agent.memory_research_v3_analysis import billing_cost
spec=importlib.util.spec_from_file_location('prior_audit',WORK.parent/'memory-round-20261129/audit_outputs.py')
prior=importlib.util.module_from_spec(spec);spec.loader.exec_module(prior)
require=prior.require

def main():
 f=m.Formation(ROOT);f.verify();plan=m.read(f.inputs)
 summary=m.read(f.out/'formation.public.json');catalog=f.catalog()
 require(len(summary['records'])==20,'Fixed final denominator changed')
 require(summary['complete_agent_runs']==summary['published_cards']==0,'Formation is not task execution/publication')
 require(summary['official_task_accuracy'] is None,'No official task score exists')
 expected={};quotes=0;context_pairs=0
 for seed in plan['seeds']:
  for window in seed['windows']:
   locator={k:v for k,v in window.items() if k not in {'source_id','text'}}
   locator['quote']=window['text']
   require(catalog.verify_quote(locator)['status']=='matched','Complete source no longer matches')
  pid=m.plan_id(seed);expected[pid]=(m.core.planning_messages(seed),'PLAN')
  saved=m.read(f.archive/(pid+'.json')) if (f.archive/(pid+'.json')).exists() else None
  status,questions=m.validate_plan(seed,saved)
  if questions is None:continue
  for q in questions:
   visible=m.core.answer_messages(seed,q,'DRAFT');blind=m.core.answer_messages(seed,q,'BLIND')
   require(visible[0]==blind[0],'Answer instructions differ')
   a,b=(json.loads(x[1]['content']) for x in (visible,blind))
   require(a.pop('seed_draft')==seed['seed_text'] and a==b,'More than draft visibility changed')
   require(set(b)=={'source_windows','question'},'Blind context contains extra material')
   context_pairs+=1
  for slot in (s for s in plan['slots'] if s['seed_id']==seed['seed_id']):
   answers=[]
   for q in questions:
    rid=m.qa_id(slot,q['index']);expected[rid]=(m.core.answer_messages(seed,q,slot['group']),slot['group']+'_QA')
    p=f.archive/(rid+'.json');request=m.read(p) if p.exists() else None
    _,answer=m.validate_answer(seed,q,request,catalog.verify_quote)
    if answer is not None: answers.append(answer);quotes+=len(answer['evidence'])
   if len(answers)==len(questions):
    rid=m.patch_id(slot);expected[rid]=(m.core.revision_messages(seed,answers,system=m.previous.PATCH_SYSTEM),slot['group']+'_PATCH')
    p=f.archive/(rid+'.json');request=m.read(p) if p.exists() else None
    _,draft,protection=m.validate_patch(seed,slot,request,catalog.verify_quote)
    public=next(r for r in summary['records'] if r['slot_id']==slot['slot_id'])
    require(public['draft']==draft and public['protected_fields']==protection,'Public output differs from raw primary')
    if draft:require(protection['unchanged'],'Protected fields changed')
   else:
    require(not (f.archive/(m.patch_id(slot)+'.json')).exists(),'Patch received invalid primary answer chain')
 requests=[];seen=set();records=[]
 for rid,(messages,bucket) in expected.items():
  for suffix in ('','-retry1'):
   path=f.archive/(rid+suffix+'.json');intent=f.archive/(rid+suffix+'.intent.json')
   require(not intent.exists() or path.exists(),'Unresolved paid intent')
   if not path.exists():continue
   result=m.read(path)
   if suffix:
    primary=m.read(f.archive/(rid+'.json'))
    require(primary['status']=='request_failed' and primary.get('error_type') in m.RETRY_ERRORS,'Unexpected retry')
   prior.validate_request(result,m.read(intent) if intent.exists() else None,messages,f.cfg())
   requests.append(result);seen.add(path.name)
   if intent.exists():seen.add(intent.name)
   records.append({'request_id':result['request_id'],'bucket':bucket,'sha256':file_hash(path),
                   'status':result['status'],'input_matches_preregistered_construction':True})
 require(seen=={p.name for p in f.archive.glob('*.json')},'Unknown archive file')
 require(summary['actual_model_requests']==sum(r.get('actual_model_requests',0) for r in requests),'Call total differs')
 require(summary['known_tokens']==sum(r['usage']['total_tokens'] for r in requests if r.get('usage')),'Token total differs')
 costs=m.read(f.out/'formation.public.cost.json')
 require(costs['cost']==billing_cost(requests,m.runtime_base.RATES),'Costs do not reconcile')
 ledger,actors=prior.ledger_readonly(f.ledger)
 admitted={r['request_id']:r for r in requests if r['status']!='not_run_budget'}
 require(set(admitted)=={r['request_id'] for r in ledger},'Ledger IDs differ')
 for row in ledger:
  result=admitted[row['request_id']]
  require(row['actual_calls']==result['actual_model_requests'] and row['status']==result['status'],'Ledger outcome differs')
  require(row['reported_tokens']==(result['usage']['total_tokens'] if result.get('usage') else None),'Ledger usage differs')
  require(row['charged_tokens']==result['charged_tokens'],'Ledger charge differs')
 require(actors==0,'Auxiliary calls reported as Agent episodes')
 baseline=m.read(f.out/'baseline.public.json')
 for name,digest in baseline['root_database_hashes'].items():require(file_hash(ROOT/name)==digest,'Root database changed')
 m.previous.Formation(ROOT).verify();f.verify()
 report={'at':utc_now(),'requests':records,'actual_requests':len(requests),'ledger_intent_response_reconciled':True,
 'all_frozen_files_match':True,'old_freeze_preserved':True,'independent_sources':5,
 'answer_visibility_only_pairs_checked':context_pairs,'accepted_qa_quotes':quotes,
 'evaluator_content_in_model_input':False,'semantic_correctness_established':False,
 'complete_agent_runs':0,'published_cards':0,'root_databases_unchanged':len(baseline['root_database_hashes'])}
 write_new(f.out/'source-audit.public.json',report)
 write_new(f.out/'ledger.final.public.json',{'at':utc_now(),'limits':m.LIMITS,'rows':ledger,'actor_episodes':actors,
 'actual_requests':sum(r['actual_calls'] for r in ledger),'known_reported_tokens':sum(r['reported_tokens'] or 0 for r in ledger),
 'unknown_usage_requests':sum(r['reported_tokens'] is None for r in ledger),'account_bill_verified':False})
 print(json.dumps({k:v for k,v in report.items() if k!='requests'},ensure_ascii=False))

if __name__=='__main__':main()
