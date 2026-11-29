from pathlib import Path
import json, hashlib

base = Path('D:/大四上实验课/runtime/memory_research/mr-v11/20261128-source-revision-v1')
out = Path(__file__).parent / 'evaluator-baseline'
out.mkdir(exist_ok=True)
inputs = json.loads((base / 'formation-inputs.json').read_text(encoding='utf-8'))
inputs_by_slot = {x['slot_id']: x for x in inputs}
sources = {}
unique = {}
seeds = []
for request_path in sorted((base/'mr-v8/requests').glob('*-s2.json')):
    request = json.loads(request_path.read_text(encoding='utf-8'))
    if request.get('status') != 'completed':
        continue
    try:
        draft = json.loads(request['text'])
    except (ValueError, KeyError):
        continue
    slot = request['request_id'].removesuffix('-s2')
    inp = inputs_by_slot[slot]
    source = inp['source_id']
    sources.setdefault(source, {'windows': inp['windows'], 'registry': inp['registry'] if 'registry' in inp else inp.get('citation_registry')})
    items=[]
    for i, text in enumerate(draft['not_established']):
        key = source+'\0'+text
        if key not in unique:
            unique[key] = {'id': f'u{len(unique)+1:03}', 'source_id': source, 'text': text, 'mappings': []}
        u=unique[key]
        u['mappings'].append({'slot_id':slot,'index':i})
        items.append({'unique_id':u['id'],'index':i,'text':text})
    seeds.append({'slot_id':slot, 'request_path':str(request_path), 'request_sha256':hashlib.sha256(request_path.read_bytes()).hexdigest(),'source_id':source,'items':items})
data={'inputs_path':str(base/'formation-inputs.json'),'sources':sources,'seeds':seeds,'unique_items':list(unique.values())}
target=out/'preparation.json'
if target.exists():
    raise SystemExit('exists')
target.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
preview=[]
for source, d in sources.items():
    preview += ['# '+source,'\n'.join(w['text'] for w in d['windows'])]
    for u in unique.values():
        if u['source_id']==source:
            preview.append(f"{u['id']} ({len(u['mappings'])}): {u['text']}")
(out/'review-preview.txt').write_text('\n\n'.join(preview),encoding='utf-8')
print(json.dumps({'seeds':len(seeds),'items':sum(len(s['items']) for s in seeds),'unique':len(unique),'input_keys':list(inputs[0])},ensure_ascii=False))
