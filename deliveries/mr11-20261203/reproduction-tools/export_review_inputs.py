"""Export only fully attempted source blocks for post-run assistant review."""
import argparse
import json
import sys
from pathlib import Path

ROOT=Path('D:/大四上实验课')
WORK=Path(__file__).parent
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'src')]
import run_memory_research_v11_scope_check as m
from enterprise_agent.paper_reproduction_model import file_hash,write_new

def main():
    parser=argparse.ArgumentParser();parser.add_argument('source');args=parser.parse_args()
    f=m.Formation(ROOT);f.verify();plan=m.read(f.inputs)
    seed=next(s for s in plan['seeds'] if s['source_id']==args.source)
    questions=plan['questions'][seed['seed_id']]
    selected=[s for s in plan['slots'] if s['source_id']==args.source]
    records=[]
    for slot in selected:
        qa=[];answers=[]
        for question in questions:
            path=f.archive/(m.qa_id(slot,question['index'])+'.json')
            if not path.exists():
                raise RuntimeError('Source block has not finished; do not invent missing outputs')
            request=m.read(path)
            assert request['input']['messages']==m.core.answer_messages(seed,question,slot['group'])
            status,answer=m.validate_answer(seed,question,slot['group'],request,f.catalog().verify_quote)
            qa.append({**question,'stage':status,'answer':answer,'request_sha256':file_hash(path)})
            if answer is not None:answers.append(answer)
        patch_path=f.archive/(m.patch_id(slot)+'.json')
        if len(answers)==len(questions) and not patch_path.exists():
            raise RuntimeError('Valid source block still awaits final PATCH')
        patch=m.read(patch_path) if patch_path.exists() else None
        revision,draft,protection=m.previous.validate_patch(seed,slot,patch,f.catalog().verify_quote)
        records.append({**slot,'qa':qa,'draft':draft,'revision':revision,
            'request_id':m.patch_id(slot) if patch else None,
            'request_sha256':file_hash(patch_path) if patch else None,'protected_fields':protection})
    folder=WORK/('evaluator-18' if args.source=='t000018' else 'evaluator-24-91' if args.source in {'t000024','t000091'} else 'evaluator-61-62')
    folder.mkdir(exist_ok=True)
    path=folder/(args.source+'.actual.json')
    write_new(path,{'kind':'evaluation_only_post_generation','must_not_enter_model_input':True,
        'source_id':args.source,'seed':seed,'records':records})
    print(json.dumps({'source':args.source,'qa':sum(len(r['qa']) for r in records),'final_slots':len(records),'path':str(path)}))
if __name__=='__main__':main()
