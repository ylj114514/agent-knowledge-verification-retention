"""Read frozen outputs and source-reviewed decisions; add no semantic labels."""
import collections
import json
import random
import statistics
import sys
from pathlib import Path

ROOT=Path('D:/大四上实验课')
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'scripts')]
import run_memory_research_v11_scope_check as m
from enterprise_agent.paper_reproduction_model import write_new,file_hash,utc_now
from enterprise_agent.memory_research_v3_analysis import billing_cost

def main():
 f=m.Formation(ROOT);f.verify(); inputs=m.read(f.inputs)
 formation=m.read(f.out/'formation.public.json')
 review=m.read(f.out/'evaluator/semantic-review.public.json')
 records={r['slot_id']:r for r in formation['records']}
 qa={(q['slot_id'],q['index']):q for q in review['qa']}
 costs=m.read(f.out/'formation.public.cost.json')
 pairs=[]; source_stats=[]
 for seed in inputs['seeds']:
  sr={'source_id':seed['source_id'],'FREE':0,'FIELDS':0,'pairs':0,'repeats':[]}
  for repeat in (1,2):
   slots={g:next(r for r in records.values() if r['seed_id']==seed['seed_id'] and r['repeat']==repeat and r['group']==g) for g in ('FREE','FIELDS')}
   rc={'repeat':repeat,'FREE':0,'FIELDS':0,'denominator':len(inputs['questions'][seed['seed_id']])}
   for question in inputs['questions'][seed['seed_id']]:
    states={g:qa[(r['slot_id'],question['index'])]['status'] for g,r in slots.items()}
    good={g:s=='supported' for g,s in states.items()}
    if 'not_assessed' in states.values():category='unassessed_in_at_least_one_arm'
    elif all(good.values()):category='both_supported'
    elif not any(good.values()):category='neither_supported'
    elif good['FIELDS']:category='free_not_supported_fields_supported'
    else:category='free_supported_fields_not_supported'
    pairs.append({'source_id':seed['source_id'],'repeat':repeat,'question_index':question['index'],
     'statuses':states,'category':category,'fixed_denominator_success':good})
    sr['pairs']+=1
    for g in good:sr[g]+=int(good[g]);rc[g]+=int(good[g])
   sr['repeats'].append(rc)
  sr['difference_pp']=100*(sr['FIELDS']-sr['FREE'])/sr['pairs'];source_stats.append(sr)
 # Resample whole source guides, preserving both repeats and all questions.
 rng=random.Random(20261203); distribution=[]
 for _ in range(20000):
  selected=rng.choices(source_stats,k=len(source_stats))
  distribution.append(100*sum(s['FIELDS']-s['FREE'] for s in selected)/sum(s['pairs'] for s in selected))
 distribution.sort()
 qa_requests={g:[] for g in ('FREE','FIELDS')}; all_requests={g:[] for g in qa_requests}
 validation=[];field_execution=[];common_final={g:[] for g in qa_requests}
 common_slots=set()
 for seed in inputs['seeds']:
  for repeat in (1,2):
   rs=[r for r in records.values() if r['seed_id']==seed['seed_id'] and r['repeat']==repeat]
   if all(r['draft'] is not None for r in rs):common_slots.update(r['slot_id'] for r in rs)
 for r in records.values():
  seed=next(s for s in inputs['seeds'] if s['seed_id']==r['seed_id'])
  for q in r['qa']:
   req=m.read(f.archive/(q['stage']['request_id']+'.json'))
   qa_requests[r['group']].append(req);all_requests[r['group']].append(req)
   retry=f.archive/(q['stage']['request_id']+'-retry1.json')
   if retry.exists():all_requests[r['group']].append(m.read(retry))
   error=None
   if q['stage']['validation_status']=='rejected':
    try:m.core.bind_answer(req['text'],seed,{'index':q['index'],'question':q['question']},r['group'],f.catalog().verify_quote)
    except (ValueError,TypeError,KeyError) as ex:error=str(ex)
    assert error is not None
   if error:
    validation.append({'slot_id':r['slot_id'],'source_id':r['source_id'],'group':r['group'],
     'question_index':q['index'],'request_id':req['request_id'],'request_sha256':file_hash(f.archive/(req['request_id']+'.json')),
     'error':error,'transport_status':req['status'],'semantic_status':'not_assessed'})
   if r['group']=='FIELDS':
    bound=q['answer'];parts=bound.get('response_fields',{}) if bound else {}
    field_execution.append({'slot_id':r['slot_id'],'question_index':q['index'],
     'accepted_structural_fields':bool(bound),'known_items':len(parts.get('known',[])),
     'not_specified_items':len(parts.get('not_specified',[])),
     'whole_answer_source_review':qa[(r['slot_id'],q['index'])]['status'],
     'provided_to_patch':r['request_id'] is not None,
     'final_method_semantic_adoption':'not_independently_determined',
     'boundary':'Field presence and provision are observations, not proof of correct adoption or causality.'})
  if r['request_id']:
   p=f.archive/(r['request_id']+'.json');all_requests[r['group']].append(m.read(p))
   retry=f.archive/(r['request_id']+'-retry1.json')
   if retry.exists():all_requests[r['group']].append(m.read(retry))
  if r['slot_id'] in common_slots:
   common_final[r['group']].extend(x for x in all_requests[r['group']] if x['request_id'].startswith('qa-'+r['slot_id']+'-') or x['request_id'] in {m.patch_id(r),m.patch_id(r)+'-retry1'})
 metrics={}
 common_transport_qa={g:[] for g in qa_requests}
 common_bound_qa={g:[] for g in qa_requests}
 for pair in pairs:
  rows={g:next(r for r in records.values() if r['source_id']==pair['source_id'] and r['repeat']==pair['repeat'] and r['group']==g) for g in qa_requests}
  requests={g:m.read(f.archive/(m.qa_id(r,pair['question_index'])+'.json')) for g,r in rows.items()}
  if all(req['status']=='completed' and req.get('usage') for req in requests.values()):
   for g in requests:common_transport_qa[g].append(requests[g])
  if all(next(q for q in r['qa'] if q['index']==pair['question_index'])['answer'] is not None for r in rows.values()):
   for g in requests:common_bound_qa[g].append(requests[g])
 def costpart(rows):
  bill=billing_cost(rows,m.runtime_base.RATES)
  return {'requests':len(rows),'known_tokens':sum(x.get('usage',{}).get('total_tokens',0) for x in rows if x.get('usage')),
   'usage_unknown_requests':sum(not x.get('usage') for x in rows),
   'known_elapsed_seconds':sum(x.get('elapsed_seconds',0) for x in rows),
   'estimated_cost_cny':bill['known_part_normalized_peak_cny'] if bill['unknown_requests']==0 else None,
   'known_part_estimated_cost_cny':bill['known_part_normalized_peak_cny'],'billing':bill}
 for g in qa_requests:
  metrics[g]={'all_actual_requests':costpart(all_requests[g]),'qa_primary_only':costpart(qa_requests[g]),
   'common_transport_completed_qa':costpart(common_transport_qa[g]),
   'common_source_bound_qa':costpart(common_bound_qa[g]),
   'common_final_complete_sources':costpart(common_final[g]),
   'final_valid_slots':sum(r['draft'] is not None for r in records.values() if r['group']==g),
   'fixed_final_slots':10}
  assert metrics[g]['all_actual_requests']['requests']==sum(costs['per_bucket'][g+s]['actual_requests'] for s in ('_QA','_PATCH'))
 out={'at':utc_now(),'version':'scope-paired-descriptive-v1','semantic_rules_changed':False,
  'formation_sha256':file_hash(f.out/'formation.public.json'),'semantic_review_sha256':file_hash(f.out/'evaluator/semantic-review.public.json'),
  'fixed_qa_pairs':70,'independent_sources':5,'pair_counts':dict(collections.Counter(p['category'] for p in pairs)),
  'qa_pairs':pairs,'per_source':source_stats,'cost':metrics,
  'exploratory_source_cluster_bootstrap':{'seed':20261203,'resamples':20000,'clusters':5,
   'difference_fields_minus_free_pp':100*sum(s['FIELDS']-s['FREE'] for s in source_stats)/70,
   'percentile_95_interval_pp':[distribution[499],distribution[19499]],
   'boundary':'Five historical, nonrandom source guides; descriptive resampling sensitivity only, not a significance or population-generalization claim.'},
  'validation_failures':validation,'validation_error_counts':dict(collections.Counter(v['error'] for v in validation)),
  'field_execution':field_execution,
  'rate_period':'off_peak','rates_cny_per_million':m.runtime_base.RATES,
  'cost_boundary':'Observed usage with verified rates, not account bill; normalized_peak field is a legacy key but supplied rates are off-peak. Blocked PATCH calls make totals noncomparable as equal completed work.',
  'semantic_adoption_boundary':'No separate causal adoption credit; structured answer fidelity, final unknown-item review and downstream Agent success remain separate.',
  'official_task_accuracy':None,'complete_agent_runs':0,'published_cards':0}
 write_new(f.out/'paired-analysis.public.json',out)
 print(json.dumps({k:out[k] for k in ('pair_counts','validation_error_counts','exploratory_source_cluster_bootstrap')},ensure_ascii=False))

if __name__=='__main__':main()
