from pathlib import Path
import json
import sys

ROOT = Path('D:/大四上实验课')
sys.path[:0] = [str(ROOT/'src'), str(ROOT/'scripts')]
import run_memory_research_v11_source_revision as m
from enterprise_agent.paper_reproduction_model import write_new, file_hash, utc_now
from enterprise_agent.paper_methods_runtime import PaperMethodsBudget
from enterprise_agent.workflow_evidence_refs import model_evidence_refs
from enterprise_agent.workflow_revision_ui import _read_public

f=m.Formation(ROOT)
f.verify()
slots=m.read(f.inputs)
summary=m.read(f.out/'formation.public.json')
catalog=f.catalog()
audit=[]
for slot in slots:
    for window,provided in zip(slot['windows'],slot['source_content']['source_windows'],strict=True):
        expected=[r for r in slot['refs'] if r['source_id']==window['source_id']]
        assert provided=={'source_id':window['source_id'],'fragments':model_evidence_refs(expected)}
        assert ''.join(r['text'] for r in expected)==window['text']
        quote={k:v for k,v in window.items() if k not in {'text','source_id'}}
        quote['quote']=window['text']
        checked=catalog.verify_quote(quote)
        assert checked['source_integrity'] and checked['status']=='matched'
    first_path=f.archive/(slot['slot_id']+'-s1.json')
    first=m.read(first_path) if first_path.exists() else None
    for stage in (1,2):
        intermediate=first.get('text') if stage==2 and first else None
        expected=m.messages(slot,stage,intermediate if stage==2 and isinstance(intermediate,str) else '' if stage==2 else None)
        for suffix in ('','-retry1'):
            p=f.archive/(slot['slot_id']+f'-s{stage}'+suffix+'.json')
            if not p.exists():continue
            actual=m.read(p)
            assert actual['input']['messages']==expected
            assert actual['input']['max_tokens']==m.MAX_OUTPUT_TOKENS
            supplied=json.loads(actual['input']['messages'][1]['content'])
            assert set(supplied)=={'source_windows','seed_draft','intermediate'}
            assert supplied['source_windows']==slot['source_content']['source_windows']
            assert supplied['seed_draft']==slot['seed_text']
            if stage==2:
                status,_=m.validate_stage(slot,1,first,catalog.verify_quote)
                assert status['validation_status']=='source_bound_semantics_pending'
                assert supplied['intermediate']==first['text']
            audit.append({'request_id':actual['request_id'],'stage':stage,'group':slot['group'],
                'actual_input_matches_freeze':True,'complete_source_characters_preserved':True,
                'request_sha256':file_hash(p),'response_model':actual.get('response_model'),
                'finish_reason':actual.get('finish_reason'),'status':actual['status'],
                'elapsed_seconds':actual.get('elapsed_seconds'),'supplementary_retry':bool(suffix)})
for tid in m.SELECTED:
    for repeat in (1,2):
        pair=[s for s in slots if s['source_id']==tid and s['repeat']==repeat]
        assert len(pair)==2
        for key in ('seed_text','seed_request_sha256','source_content','windows','refs'):
            assert pair[0][key]==pair[1][key]
_read_public(ROOT)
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
    'accepted_draft_quote_count':quote_count,'all_frozen_files_match':True,
    'evaluator_content_in_model_input':False,'same_sources_and_seeds_across_groups':True,
    'stage2_uses_own_actual_stage1_not_other_arm':True,'all_source_windows_verified':True,
    'semantic_correctness_established':False,'published_cards':0,
    'actual_public_ui_read_succeeded':True})
budget=PaperMethodsBudget(f.ledger,f.auth,protocol='mr-v8')
write_new(f.out/'ledger.final.public.json',budget.summary())
print(json.dumps({'audited_requests':len(audit),'tokens':summary['known_tokens'],
    'bound_drafts':sum(r['draft'] is not None for r in summary['records'])}))
