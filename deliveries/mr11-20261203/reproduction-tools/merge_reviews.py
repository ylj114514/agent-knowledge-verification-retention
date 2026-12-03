"""Aggregate source-read decisions; never infer semantic truth from keywords."""
import collections
import json
import sys
from pathlib import Path

ROOT = Path('D:/大四上实验课')
WORK = Path(__file__).parent
sys.path[:0] = [str(ROOT/'src'), str(ROOT/'scripts')]
import run_memory_research_v11_scope_check as m
from enterprise_agent.paper_reproduction_model import write_new, utc_now, file_hash

def read(p): return json.loads(p.read_text(encoding='utf-8-sig'))
def fraction(n,d): return {'n':n,'d':d}

def main():
 f=m.Formation(ROOT);catalog=f.catalog()
 summary=read(f.out/'formation.public.json'); costs=read(f.out/'formation.public.cost.json')
 baseline=read(f.out/'evaluator/baseline-review.json')
 inputs=read(f.inputs); seeds={s['seed_id']:s for s in inputs['seeds']}
 actual={r['slot_id']:r for r in summary['records']}
 paths=[WORK/p/'review.json' for p in ('evaluator-18','evaluator-24-91','evaluator-61-62')]
 old_review=read(ROOT/'artifacts/memory_research/mr-v11/20261201-factored-check-v1/evaluator/semantic-review.public.json')
 combined={k:[] for k in ('planner','qa','final','final_additions')}
 combined['planner']=old_review['planner']
 for p in paths:
  data=read(p)
  assert data.get('reviewer_kind')=='development_assistant'
  for k in combined: combined[k].extend(data.get(k,[]))
 assert [len(combined[k]) for k in ('planner','qa','final')]==[35,140,140]
 assert len({(x['seed_id'],x['index']) for x in combined['planner']})==35
 assert len({(x['slot_id'],x['index']) for x in combined['qa']})==140
 assert len({(x['slot_id'],x['original_index']) for x in combined['final']})==140
 refs_checked=0
 for key in combined:
  for row in combined[key]:
   for citation in row.get('citations',[]):
    locator={k:citation[k] for k in ('trajectory_id','state_index','field','source_hash','source_version','char_start','char_end','quote')}
    assert catalog.verify_quote(locator)['status']=='matched'
    refs_checked+=1
 for row in combined['qa']:
  source=actual[row['slot_id']]
  observed=next(x for x in source['qa'] if x['index']==row['index'])
  assert row['question']==observed['question']
  if observed['answer'] is None: assert row['status']=='not_assessed'
  else: assert row['answer']==observed['answer']['answer']
 # Every final original item and novel addition must refer to actual output text.
 by_slot={sid:[] for sid in actual}
 for row in combined['final']:
  record=actual[row['slot_id']];by_slot[row['slot_id']].append(row)
  if record['draft'] is None:
   assert row['final_status']=='not_assessed' and not row['final_indexes']
  else:
   unknown=record['draft']['not_established']
   assert [unknown[i] for i in row['final_indexes']]==row['final_texts']
 for row in combined['final_additions']:
  assert actual[row['slot_id']]['draft']['not_established'][row['final_index']]==row.get('text',row.get('final_text'))
 for sid,record in actual.items():
  if record['draft'] is None:continue
  covered={i for r in by_slot[sid] for i in r['final_indexes']}
  covered|={r['final_index'] for r in combined['final_additions'] if r['slot_id']==sid}
  assert covered==set(range(len(record['draft']['not_established']))), ('unreviewed output',sid,covered)
 repair_states={'source_supported_gap','explicit_correct_scope'}
 groups={}
 for group in ('FREE','FIELDS'):
  finals=[r for r in combined['final'] if actual[r['slot_id']]['group']==group]
  qa=[r for r in combined['qa'] if actual[r['slot_id']]['group']==group]
  contra=[r for r in finals if r['original_status']=='contradicted_by_source']
  gaps=[r for r in finals if r['original_status']=='source_supported_gap']
  assert len(contra)==6 and len(gaps)==46
  added={}
  for r in finals:
   if r['original_status']!='contradicted_by_source' and r['final_status']=='contradicted_by_source':
    for i in r['final_indexes']:added[(r['slot_id'],i)]=r['reason']
  for r in combined['final_additions']:
   if actual[r['slot_id']]['group']==group and r['status']=='contradicted_by_source':
    added[(r['slot_id'],r['final_index'])]=r['reason']
  buckets=[costs['per_bucket'][group+s] for s in ('_QA','_PATCH')]
  groups[group]={
   'repair':fraction(sum(r['final_status'] in repair_states for r in contra),6),
   'repair_assessed':sum(r['final_status']!='not_assessed' for r in contra),
   'contradiction_withdrawals':sum(r['final_status']=='removed' for r in contra),
   'valid_gaps':fraction(sum(r['final_status']=='source_supported_gap' for r in gaps),46),
   'new_contradictions':len(added),'new_contradiction_locations':[{'slot_id':s,'index':i,'reason':v} for (s,i),v in added.items()],
   'qa_supported':fraction(sum(r['status']=='supported' for r in qa),70),
   'qa_status_counts':dict(collections.Counter(r['status'] for r in qa)),
   'final_status_counts':dict(collections.Counter(r['final_status'] for r in finals)),
   'final_primary_completed':sum(r['draft'] is not None for r in actual.values() if r['group']==group),
   'cost_cny':sum(b['cost']['known_part_normalized_peak_cny'] for b in buckets),
   'tokens':sum(b['known_tokens'] for b in buckets),
   'unknown_usage_requests':sum(b['unknown_usage_requests'] for b in buckets),
   'actual_requests':sum(b['actual_requests'] for b in buckets),
   'elapsed_seconds':sum(b['elapsed_seconds'] for b in buckets)}
 pairs=[]
 for seed in inputs['seeds']:
  for repeat in (1,2):
   arms={g:next(r for r in actual.values() if r['seed_id']==seed['seed_id'] and r['repeat']==repeat and r['group']==g) for g in groups}
   complete=all(r['draft'] is not None for r in arms.values())
   pairs.append({'seed_id':seed['seed_id'],'source_id':seed['source_id'],'repeat':repeat,'both_primary_complete':complete,
    'groups':{g:{'slot_id':r['slot_id'],'original_contradictions':[
     {'index':x['original_index'],'status':x['final_status'],'reason':x['reason']}
     for x in by_slot[r['slot_id']] if x['original_status']=='contradicted_by_source']} for g,r in arms.items()}})
 common_ids={v['slot_id'] for p in pairs if p['both_primary_complete'] for v in p['groups'].values()}
 common={}
 for g in groups:
  rows=[r for r in combined['final'] if r['slot_id'] in common_ids and actual[r['slot_id']]['group']==g]
  con=[r for r in rows if r['original_status']=='contradicted_by_source']
  gap=[r for r in rows if r['original_status']=='source_supported_gap']
  common[g]={'repair':fraction(sum(r['final_status'] in repair_states for r in con),len(con)),
   'valid_gaps':fraction(sum(r['final_status']=='source_supported_gap' for r in gap),len(gap))}
 merged={'at':utc_now(),'reviewer_kind':'development_assistant','independent_human_review':False,
  'evaluation_only':True,'must_not_enter_model_input':True,'citations_verified':refs_checked,
  'input_reviews':[{'path':str(p),'sha256':file_hash(p)} for p in paths],**combined}
 result={'status':'completed_assistant_review','at':utc_now(),'version':'scope-source-review-v1',
  'metrics':{'groups':groups,'independent_sources':5,'source_review':'development_assistant',
   'actual_requests':summary['actual_model_requests'],'known_tokens':summary['known_tokens'],
   'shared_plan_cost_cny':0.0, 'historical_plan_reused_not_new_call':True},
  'planner_status_counts':dict(collections.Counter(r['status'] for r in combined['planner'])),
  'paired_records':pairs,'common_completed_pairs':sum(p['both_primary_complete'] for p in pairs),
  'common_completed_metrics':common,'fixed_denominator_preserved':True,
  'official_task_accuracy':None,'complete_agent_runs':0,'published_cards':0,
  'boundary':'Five historical development sources; assistant semantic review, no independent human review; all actual failures and unassessed cases retained; repeated items are not independent tasks; no full-Agent or causal adoption claim.'}
 reviewed=dict(summary);reviewed['semantic_review']=[]
 for sid,r in actual.items():
  bad=any(x['final_status'] in {'ambiguous_scope','contradicted_by_source','not_assessed'} for x in by_slot[sid])
  bad=bad or any(x['status']!='source_supported_gap' for x in combined['final_additions'] if x['slot_id']==sid)
  status='not_assessed' if r['draft'] is None else ('needs_revision' if bad else 'supported_with_limits')
  findings=('首请求核查失败，最终修订未运行。' if r['draft'] is None else
   '本轮未知说明仍有范围歧义或明确错误，逐条记录保留。' if bad else
   '仅本轮未知说明在给定原文范围内得到支持；未评价完整候选，未授权发布。')
  reviewed['semantic_review'].append({'slot_id':sid,'reviewer_kind':'development_assistant',
   'status':status,'findings':findings,
   'scope':'仅本轮not_established、共享问题及实际问答；不证明完整草稿、后续采用或任务正确率。'})
 write_new(f.out/'evaluator/semantic-review.public.json',merged)
 write_new(f.out/'comparison.public.json',result)
 write_new(f.out/'formation-reviewed.public.json',reviewed)
 print(json.dumps(result['metrics'],ensure_ascii=False))

if __name__=='__main__':main()
