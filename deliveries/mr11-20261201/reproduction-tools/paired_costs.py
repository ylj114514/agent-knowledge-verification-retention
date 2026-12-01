"""Descriptive cost of the prespecified pairs with both primary chains complete."""
import json
import sys
from pathlib import Path
ROOT=Path('D:/大四上实验课')
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'scripts')]
import run_memory_research_v11_factored_check as m
from enterprise_agent.memory_research_v3_analysis import billing_cost
from enterprise_agent.paper_reproduction_model import write_new,utc_now

f=m.Formation(ROOT)
comparison=m.read(f.out/'comparison.public.json')
formation=m.read(f.out/'formation.public.json')
records={r['slot_id']:r for r in formation['records']}
paired=[];buckets={'DRAFT':[],'BLIND':[]}
for pair in comparison['paired_records']:
 if not pair['both_primary_complete']:continue
 row={'source_id':pair['source_id'],'repeat':pair['repeat'],'groups':{}}
 for group,data in pair['groups'].items():
  record=records[data['slot_id']]
  ids=[x['stage']['request_id'] for x in record['qa']]+[record['revision']['request_id']]
  responses=[m.read(f.archive/(i+'.json')) for i in ids]
  assert all(x['status']=='completed' and x['usage'] for x in responses)
  buckets[group]+=responses
  row['groups'][group]={'slot_id':data['slot_id'],'requests':len(responses),
   'tokens':sum(x['usage']['total_tokens'] for x in responses),
   'cost':billing_cost(responses,m.runtime_base.RATES)}
 paired.append(row)
out={'at':utc_now(),'common_primary_completed_pairs':len(paired),'groups':{},'records':paired,
 'shared_plan_excluded_and_reported_separately':True,'selection':'both primary chains completed, not answer quality',
 'boundary':'Supplementary complete-pair cost only. Two incomplete pairs and all retry costs remain in primary full-study ledger. Cache mix is observed; this is not an account bill or stable future saving rate.'}
for group,responses in buckets.items():
 out['groups'][group]={'requests':len(responses),'tokens':sum(x['usage']['total_tokens'] for x in responses),
  'cost':billing_cost(responses,m.runtime_base.RATES)}
write_new(f.out/'paired-cost.public.json',out)
print(json.dumps({k:v for k,v in out.items() if k!='records'},ensure_ascii=False))
