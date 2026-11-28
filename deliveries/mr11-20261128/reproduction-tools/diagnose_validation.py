from pathlib import Path
import sys,json
ROOT=Path('D:/大四上实验课')
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'src')]
import run_memory_research_v11_source_revision as m
from enterprise_agent.paper_reproduction_model import file_hash,write_new,utc_now
f=m.Formation(ROOT);f.verify();rows=[]
for slot in m.read(f.inputs):
    for stage in (1,2):
        p=f.archive/(slot['slot_id']+f'-s{stage}.json')
        if not p.exists():continue
        r=m.read(p);status,bound=m.validate_stage(slot,stage,r,f.catalog().verify_quote)
        error=None
        if status['validation_status']=='rejected':
            try:
                binder=m.bind_critique if stage==1 and slot['group']=='CRITIQUE' else m.bind_revision
                binder(slot,r['text'],f.catalog().verify_quote,r['request_id'])
            except (ValueError,KeyError,TypeError,AttributeError) as e:
                error=str(e)
        rows.append({'slot_id':slot['slot_id'],'group':slot['group'],'stage':stage,
            'request_id':r['request_id'],'request_sha256':file_hash(p),
            'status':status,'finish_reason':r.get('finish_reason'),'validation_error':error})
write_new(f.out/'validation-diagnostics.public.json',{'at':utc_now(),'records':rows,
    'scores_changed':False,'requests_retried_for_validation':False})
print(json.dumps([r for r in rows if r['validation_error']],ensure_ascii=False))
