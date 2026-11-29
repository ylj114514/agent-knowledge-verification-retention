"""Evaluator-only review preparation. Never invokes a model or mutates frozen inputs.

Exact text lookup reuses a prior assistant decision. It does not generate semantic truth.
Run once against the explicitly selected completed public summary, not a stale checkpoint.
"""
from pathlib import Path
import argparse, hashlib, json
from collections import Counter

CWORK=Path(__file__).parent
PROJECT=Path('D:/大四上实验课')
RUNTIME=PROJECT/'runtime/memory_research/mr-v11/20261129-bounded-unknown-v1'
BASELINE=CWORK/'evaluator-baseline/baseline-review-v1.json'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write_new(p, value):
    with p.open('x',encoding='utf-8') as f:
        json.dump(value,f,ensure_ascii=False,indent=2)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--summary',type=Path,required=True)
    parser.add_argument('--output',type=Path,default=CWORK/'evaluator-results')
    args=parser.parse_args()
    plan=read(RUNTIME/'formation-inputs.json')
    old=read(BASELINE)
    assert old['source_manifest_sha256']==sha(RUNTIME/'formation-inputs.json')
    summary=read(args.summary)
    assert summary['slots_planned']==76
    assert {r['slot_id'] for r in summary['records']}=={r['slot_id'] for r in plan['slots']}
    seeds={s['seed_id']:s for s in plan['seeds']}
    prior={r['seed_id']:r for r in old['records']}
    prior_unique={(r['source_id'],r['original_text']):r for r in old['unique_reviews']}
    records=[]
    new_by_key={}
    final_by_key={}
    archive=RUNTIME/'mr-v8/requests'
    for rec in summary['records']:
        seed=seeds[rec['seed_id']]
        sid=rec['source_id']
        request_path=archive/(rec['slot_id']+'.json')
        request=read(request_path) if request_path.exists() else None
        usable=rec['binding_status']=='source_bound_semantics_pending' and request is not None and request['status']=='completed'
        final_unknown=[]
        final_object=None
        if usable:
            generated=json.loads(request['text'])
            final_object=json.loads(seed['seed_text']) if rec['group']=='PATCH' else generated
            if rec['group']=='PATCH':
                assert set(generated)=={'not_established'}
                final_object['not_established']=generated['not_established']
            final_unknown=final_object['not_established']
            assert all(isinstance(x,str) for x in final_unknown)
            for index,text in enumerate(final_unknown):
                key=(sid,text)
                mapped={'slot_id':rec['slot_id'],'final_index':index}
                final_by_key.setdefault(key,[]).append(mapped)
                if key not in prior_unique:
                    new_by_key.setdefault(key,[]).append(mapped)
        mappings=[]
        for item in prior[rec['seed_id']]['items']:
            exact=[i for i,t in enumerate(final_unknown) if t==item['original_text']]
            mappings.append({
                'original_index':item['original_index'],'original_text':item['original_text'],
                'baseline_status':item['status'],'baseline_unique_review_id':item['unique_review_id'],
                'relationship':'retained_exact' if exact else 'pending_semantic_mapping' if usable else 'not_scored',
                'final_indices':exact,'semantic_relationship_reason':None,
            })
        records.append({
            'slot_id':rec['slot_id'],'seed_id':rec['seed_id'],'source_id':sid,
            'group':rec['group'],'repeat':rec['repeat'],'usable_final_candidate':usable,
            'request_path':str(request_path),'request_sha256':sha(request_path) if request else None,
            'request_status':request['status'] if request else 'not_run',
            'binding_status':rec['binding_status'],
            'final_not_established':final_unknown,'original_mappings':mappings,
            'protected_fields':rec.get('protected_fields'),
        })
    new_reviews=[]
    for i,key in enumerate(sorted(new_by_key)):
        sid,text=key
        sample=next(s for s in seeds.values() if s['source_id']==sid)
        new_reviews.append({'id':f'n{i+1:03d}','source_id':sid,'text':text,'mappings':new_by_key[key],
                            'status':'pending','reason':None,'citations':[],
                            'source_windows':sample['windows']})
    inherited=[]
    for key,mappings in sorted(final_by_key.items()):
        if key in prior_unique:
            base=prior_unique[key]
            inherited.append({'source_id':key[0],'text':key[1],'mappings':mappings,
                              'baseline_unique_review_id':base['unique_review_id'],
                              'status':base['status'],'reason':base['reason'],'citations':base['citations'],
                              'basis':'Reuses pre-frozen assistant review for same complete source and exact text; not a new string-based truth judgment'})
    checks=[]
    label_map={'supported_gap':'source_supported_gap','contradicted':'contradicted_by_source','uncertain':'ambiguous_scope'}
    for rec in summary['shared_checks']:
        seed=seeds[rec['seed_id']]
        path=archive/('check-'+rec['seed_id']+'.json')
        request=read(path) if path.exists() else None
        usable=rec['check']['validation_status']=='source_bound_semantics_pending' and request is not None
        parsed=json.loads(request['text']) if usable else {'items':[]}
        by_index={x['index']:x for x in parsed['items']}
        refmap={r['ref_id']:r for r in seed['refs']}
        items=[]
        for olditem in prior[rec['seed_id']]['items']:
            proposal=by_index.get(olditem['original_index'])
            items.append({'original_index':olditem['original_index'],'original_text':olditem['original_text'],
                          'baseline_status':olditem['status'],'baseline_unique_review_id':olditem['unique_review_id'],
                          'proposal':proposal,'proposal_citations':[refmap[r] for r in proposal['refs']] if proposal else [],
                          'label_agrees_with_baseline':label_map[proposal['assessment']]==olditem['status'] if proposal else None,
                          'reason_support_status':'pending' if proposal else 'not_scored','reason_review':None})
        checks.append({'seed_id':rec['seed_id'],'source_id':rec['source_id'],'request_path':str(path),
                       'request_sha256':sha(path) if request else None,'usable_check':usable,'items':items})
    args.output.mkdir(exist_ok=True)
    data={'schema_version':'mr11-unknown-review-preparation-v1','evaluator_only':True,
          'must_not_enter_model_input':True,'reviewer_kind':'development_assistant',
          'independent_human_review':False,'baseline_path':str(BASELINE),'baseline_sha256':sha(BASELINE),
          'summary_path':str(args.summary),'summary_sha256':sha(args.summary),
          'records':records,'new_unique_items':new_reviews,'inherited_unique_items':inherited,'shared_checks':checks,
          'fixed_denominators_per_group':{'contradicted_by_source':18,'source_supported_gap':172,'ambiguous_scope':50},
          'summary':{'slots':len(records),'usable_slots':sum(r['usable_final_candidate'] for r in records),
                     'unique_final_source_texts':len(final_by_key),'new_unique_source_texts':len(new_reviews),
                     'inherited_unique_source_texts':len(inherited),
                     'mapping_statuses':dict(Counter(m['relationship'] for r in records for m in r['original_mappings']))}}
    write_new(args.output/'review-preparation-v1.json',data)
    with (args.output/'new-items-preview.txt').open('x',encoding='utf-8') as f:
        for r in new_reviews:
            f.write(f"{r['id']} {r['source_id']} ({len(r['mappings'])}) {r['text']}\n\n")
    with (args.output/'checks-preview.txt').open('x',encoding='utf-8') as f:
        for r in checks:
            f.write('\n# '+r['seed_id']+'\n')
            for x in r['items']:
                f.write(json.dumps({k:x[k] for k in ['original_index','original_text','baseline_status','proposal','label_agrees_with_baseline']},ensure_ascii=False)+'\n')
    print(json.dumps(data['summary'],ensure_ascii=False))

if __name__=='__main__':main()
