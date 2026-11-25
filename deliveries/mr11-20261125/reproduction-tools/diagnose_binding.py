import hashlib
import importlib.util
import json
import sys
from collections import Counter
from pathlib import Path
ROOT=Path(r'D:\大四上实验课');sys.path.insert(0,str(ROOT/'src'))
spec=importlib.util.spec_from_file_location('run',ROOT/'scripts/run_memory_research_v11_multirule.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
f=m.Formation(ROOT);f.verify(); rows=[]
for slot in m.read(f.inputs):
    request=m.read(f.archive/(slot['slot_id']+'.json'))
    issues=[];error=None;count=0
    try:
        p=m.parse_output(slot['group'],request['text'])
        try:m.bind_output(slot['group'],p,slot['windows'],f.catalog().verify_quote,slot['slot_id'])
        except (ValueError,KeyError,TypeError) as e:error=str(e)
        def walk(value,path):
            global count
            if isinstance(value,dict):
                if set(value)=={'source_id','quote'}:
                    count+=1
                    w=next((w for w in slot['windows'] if w['source_id']==value['source_id']),None)
                    n=0 if w is None else w['text'].count(value['quote'])
                    if n!=1:issues.append({'path':path,'kind':'source_id_unprovided' if w is None else 'absent' if n==0 else 'ambiguous',
                                          'exact_occurrences':n,'quote':value['quote']})
                else:
                    for k,v in value.items():walk(v,path+'.'+k)
            elif isinstance(value,list):
                for i,v in enumerate(value):walk(v,path+f'[{i}]')
        walk(p,'draft')
    except (ValueError,KeyError,TypeError) as e:error=type(e).__name__+': '+str(e)
    rows.append({'slot_id':slot['slot_id'],'group':slot['group'],'error':error,
                 'declared_quotes':count,'issues':issues,'binding_accepted':error is None})
result={'kind':'deterministic_rejection_diagnosis_not_semantic_score','records':rows,
        'issue_counts':dict(Counter(i['kind'] for r in rows for i in r['issues'])),
        'cost_function_sha256':hashlib.sha256((ROOT/'src/enterprise_agent/memory_research_v3_analysis.py').read_bytes()).hexdigest(),
        'cost_function_hash_recorded_after_run':True}
m.write_new(f.out/'binding-diagnosis.public.json',result)
print(json.dumps({'issue_counts':result['issue_counts'],'errors':dict(Counter(r['error'] for r in rows)),
                 'examples':[r for r in rows if r['issues']][:2]},ensure_ascii=False))
