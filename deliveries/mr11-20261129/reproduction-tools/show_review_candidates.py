from pathlib import Path
import json, sys, difflib
root=Path(__file__).parent
prep=json.loads((root/'evaluator-results/review-preparation-v1.json').read_text(encoding='utf-8'))
base=json.loads((root/'evaluator-baseline/baseline-review-v1.json').read_text(encoding='utf-8'))
source=sys.argv[1]
for n in prep['new_unique_items']:
    if n['source_id']!=source:continue
    matches=sorted([(difflib.SequenceMatcher(None,n['text'].lower(),b['original_text'].lower()).ratio(),b) for b in base['unique_reviews'] if b['source_id']==source],key=lambda p:p[0],reverse=True)
    b=matches[0][1]
    print(f"{n['id']} ~{b['unique_review_id']}: {n['text']}")
