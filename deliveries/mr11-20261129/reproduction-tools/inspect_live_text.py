from pathlib import Path
import json, hashlib
from collections import defaultdict

root=Path('D:/大四上实验课/runtime/memory_research/mr-v11/20261129-bounded-unknown-v1')
baseline=json.loads((Path(__file__).parent/'evaluator-baseline/baseline-review-v1.json').read_text(encoding='utf-8'))
known={(x['source_id'],x['original_text']) for x in baseline['unique_reviews']}
plan=json.loads((root/'formation-inputs.json').read_text(encoding='utf-8'))
groups=defaultdict(list)
for slot in plan['slots']:
    p=root/'mr-v8/requests'/(slot['slot_id']+'.json')
    if not p.exists():continue
    request=json.loads(p.read_text(encoding='utf-8'))
    if request['status']!='completed':continue
    try: texts=json.loads(request['text'])['not_established']
    except (ValueError,KeyError):continue
    for text in texts:
        if (slot['source_id'],text) not in known:
            groups[(slot['source_id'],text)].append(slot['slot_id'])
for (source,text),slots in sorted(groups.items()):
    digest=hashlib.sha256((source+'\0'+text).encode()).hexdigest()[:12]
    print(json.dumps({'key':digest,'source':source,'text':text,'slots_count':len(slots)},ensure_ascii=False))
