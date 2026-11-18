"""Describe actual frozen evidence; do not read any answer or scoring record."""
import json
from collections import defaultdict
from pathlib import Path

from enterprise_agent.paper_reproduction_model import write_new

root = Path('D:/大四上实验课')
version = '20261118-fields'
slots = json.loads((root / 'runtime/memory_research/mr-v10' / version / 'reader-inputs.json').read_text(encoding='utf-8'))
rows, totals = [], defaultdict(lambda: defaultdict(int))
for slot in slots:
    if slot['repeat'] != 1:
        continue
    packet = json.loads(slot['messages'][1]['content'])
    blocks = packet['evidence']
    row = {key: slot[key] for key in ('task_id', 'arm')}
    row.update(states=len(blocks), reply_action_states=sum('send_msg_to_user' in (block['action'] or '') for block in blocks),
               withheld_action_states=sum(block['action'] is None for block in blocks),
               action_bytes=sum(len((block['action'] or '').encode('utf-8')) for block in blocks),
               tree_fragment_bytes=sum(len(f['text'].encode('utf-8')) for block in blocks for f in block['fragments']),
               packet_bytes=len(slot['messages'][1]['content'].encode('utf-8')))
    rows.append(row)
    for key in ('states', 'reply_action_states', 'withheld_action_states', 'action_bytes', 'tree_fragment_bytes', 'packet_bytes'):
        totals[slot['arm']][key] += row[key]
write_new(root / 'artifacts/memory_research/mr-v10' / version / 'input-diagnostics.public.json', {
    'records': rows, 'totals_for_32_unique_packets': dict(totals),
    'boundary': 'Literal action type and bytes only; not correctness, evidence recall or method adoption',
    'labels_read': False, 'model_requests': 0})
print(json.dumps(dict(totals)))
