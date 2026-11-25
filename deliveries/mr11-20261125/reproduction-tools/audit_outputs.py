from pathlib import Path
import importlib.util
import json
import sys

ROOT=Path(r'D:\大四上实验课')
sys.path.insert(0,str(ROOT/'src'))
from enterprise_agent.paper_reproduction_model import write_new, file_hash, utc_now
from enterprise_agent.paper_methods_runtime import PaperMethodsBudget
from enterprise_agent.workflow_multirule_ui import _read_public

spec=importlib.util.spec_from_file_location('formation',ROOT/'scripts/run_memory_research_v11_multirule.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
f=m.Formation(ROOT); frozen=f.verify();summary=m.read(f.out/'formation.public.json')
slots=m.read(f.inputs);catalog=f.catalog();audit=[]
for slot in slots:
    row=next(r for r in summary['records'] if r['slot_id']==slot['slot_id'])
    path=f.archive/(slot['slot_id']+'.json')
    actual=m.read(path)
    assert actual['input']['messages']==slot['messages']
    user=json.loads(actual['input']['messages'][1]['content'])
    assert user=={'source_windows':[{'source_id':w['source_id'],'text':w['text']} for w in slot['windows']]}
    assert actual['input']['max_tokens']==m.MAX_OUTPUT_TOKENS
    d=row['draft']; count=0
    if d:
        clauses=[d['object']]
        for rule in d.get('rules',[d]):
            clauses += [rule['action'], *rule['exceptions']]
            if rule['condition']:clauses.append(rule['condition'])
        for clause in clauses:
            for quote in clause['evidence']:
                checked=catalog.verify_quote(quote)
                assert checked['source_integrity'] is True and checked['status']=='matched'
                count+=1
        assert d['status']=='draft' and d['publication_authorized'] is False
    audit.append({'slot_id':slot['slot_id'],'actual_input_matches_freeze':True,
                  'source_quote_count':count,'request_sha256':file_hash(path),
                  'response_model':actual.get('response_model'),
                  'finish_reason':actual.get('finish_reason'),
                  'elapsed_seconds':actual.get('elapsed_seconds'),
                  'status':actual['status']})
_read_public(ROOT)
write_new(f.out/'source-audit.public.json',{'at':utc_now(),'records':audit,
    'all_frozen_files_match':True,'evaluator_content_in_model_input':False,
    'source_quote_count':sum(r['source_quote_count'] for r in audit),
    'semantic_correctness_established':False,'published_cards':0,
    'actual_public_ui_read_succeeded':True})
budget=PaperMethodsBudget(f.ledger,f.auth,protocol='mr-v8')
write_new(f.out/'ledger.final.public.json',budget.summary())
print(json.dumps({'audited_requests':len(audit),'quotes':sum(r['source_quote_count'] for r in audit),
                 'models':list({r['response_model'] for r in audit}),
                 'binding':{g:sum(r['draft'] is not None for r in summary['records'] if r['group']==g) for g in m.systems()}}))
