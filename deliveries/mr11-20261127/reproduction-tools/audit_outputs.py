from pathlib import Path
import json
import sys

ROOT = Path('D:/大四上实验课')
sys.path[:0] = [str(ROOT/'src'), str(ROOT/'scripts')]
import run_memory_research_v11_explicit_schema as m
from enterprise_agent.paper_reproduction_model import write_new, file_hash, utc_now
from enterprise_agent.paper_methods_runtime import PaperMethodsBudget
from enterprise_agent.workflow_reference_ui import _read_public, SCHEMA_PUBLIC

f=m.Formation(ROOT)
f.verify()
slots=m.previous.read(f.inputs)
summary=m.previous.read(f.out/'formation.public.json')
catalog=f.catalog()
audit=[]
for slot in slots:
    actual=m.previous.read(f.archive/(slot['slot_id']+'.json'))
    assert actual['input']['messages']==slot['messages']
    assert actual['input']['max_tokens']==m.MAX_OUTPUT_TOKENS
    supplied=json.loads(actual['input']['messages'][1]['content'])
    assert set(supplied)=={'source_windows'}
    for window,provided in zip(slot['windows'],supplied['source_windows'],strict=True):
        expected=[r for r in slot['refs'] if r['source_id']==window['source_id']]
        assert provided=={'source_id':window['source_id'],'fragments':m.previous.model_evidence_refs(expected)}
        assert ''.join(r['text'] for r in expected)==window['text']
        quote={k:v for k,v in window.items() if k not in {'text','source_id'}}
        quote['quote']=window['text']
        checked=catalog.verify_quote(quote)
        assert checked['source_integrity'] and checked['status']=='matched'
    audit.append({'slot_id':slot['slot_id'],'actual_input_matches_freeze':True,
        'complete_source_characters_preserved':True,
        'request_sha256':file_hash(f.archive/(slot['slot_id']+'.json')),
        'response_model':actual.get('response_model'),'finish_reason':actual.get('finish_reason'),
        'status':actual['status'],'elapsed_seconds':actual.get('elapsed_seconds')})
    retry_path=f.archive/(slot['slot_id']+'-retry1.json')
    if retry_path.exists():
        retry=m.previous.read(retry_path)
        assert retry['input']['messages']==slot['messages'] and retry['input']['max_tokens']==m.MAX_OUTPUT_TOKENS
        audit.append({'slot_id':slot['slot_id']+'-retry1','supplementary_retry':True,
                      'actual_input_matches_freeze':True,'request_sha256':file_hash(retry_path),
                      'response_model':retry.get('response_model'),'status':retry['status']})
for tid in m.SELECTED:
    for repeat in (1,2):
        pair=[s for s in slots if s['source_id']==tid and s['repeat']==repeat]
        assert len(pair)==2
        assert pair[0]['messages'][1]==pair[1]['messages'][1]
_read_public(ROOT, public=SCHEMA_PUBLIC)
quote_count=0
for row in summary['records']:
    draft=row['draft']
    if draft is None:continue
    clauses=[draft['object']]
    for rule in draft['rules']:
        clauses.extend([rule['action'],*rule['exceptions']])
        if rule['condition'] is not None:clauses.append(rule['condition'])
    for clause in clauses:
        for quote in clause['evidence']:
            result=catalog.verify_quote(quote)
            assert result['source_integrity'] and result['status']=='matched'
            quote_count+=1
write_new(f.out/'source-audit.public.json',{'at':utc_now(),'records':audit,
    'accepted_draft_quote_count':quote_count,
    'all_frozen_files_match':True,'evaluator_content_in_model_input':False,
    'actual_inputs_equal_across_groups':True,'all_source_windows_verified':True,
    'semantic_correctness_established':False,'published_cards':0,
    'actual_public_ui_read_succeeded':True})
budget=PaperMethodsBudget(f.ledger,f.auth,protocol='mr-v8')
write_new(f.out/'ledger.final.public.json',budget.summary())
print(json.dumps({'audited_requests':len(audit),'tokens':summary['known_tokens'],
    'models':list({r['response_model'] for r in audit}),
    'bound_drafts':sum(r['draft'] is not None for r in summary['records'])}))
