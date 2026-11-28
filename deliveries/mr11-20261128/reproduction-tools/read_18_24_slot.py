"""Read one real final-stage artifact for assistant review, without assigning scores."""
from pathlib import Path
import argparse
import hashlib
import json

root = Path('D:/大四上实验课')
runtime = root / 'runtime/memory_research/mr-v11/20261128-source-revision-v1'
parser = argparse.ArgumentParser()
parser.add_argument('slot_id')
args = parser.parse_args()
slots = json.loads((runtime / 'formation-inputs.json').read_text(encoding='utf-8'))
slot = next(s for s in slots if s['slot_id'] == args.slot_id)
assert slot['source_id'] in {'t000018', 't000024'}
path = runtime / 'mr-v8/requests' / (slot['slot_id'] + '-s2.json')
if not path.exists():
    print(json.dumps({'slot_id': slot['slot_id'], 'status': 'no_final_request'}))
    raise SystemExit(0)
response = json.loads(path.read_text(encoding='utf-8'))
print(slot['slot_id'], response['status'], hashlib.sha256(path.read_bytes()).hexdigest())
if response['status'] != 'completed':
    print('NO COMPLETE FINAL MODEL OUTPUT', response.get('error_type'))
    raise SystemExit(0)
draft = json.loads(response['text'])
clauses = [('object', draft['object'])]
for i, rule in enumerate(draft['rules']):
    clauses.extend((f'rules[{i}].{kind}', rule[kind]) for kind in ('condition', 'action') if rule[kind] is not None)
    clauses.extend((f'rules[{i}].exceptions[{j}]', value) for j, value in enumerate(rule['exceptions']))
refs = {r['ref_id']: r for r in slot['refs']}
for key, value in clauses:
    print(key, value['text'])
    for ev in value['evidence']:
        ref = refs.get(ev.get('ref_id'))
        print(' E', ev, 'SOURCE=', ref['text'] if ref else 'MISSING')
print('UNKNOWN', draft['not_established'])
print('STEPS', draft['method_steps'])
