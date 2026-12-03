"""Record the manual continuation without rewriting the original study plan."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path('D:/大四上实验课')
OUT = ROOT / 'artifacts/memory_research/mr-v11/20261202-draft-intake-v1'
paths = [
    'src/enterprise_agent/workflow_draft_intake.py',
    'src/enterprise_agent/workflow_draft_intake_ui.py',
    'src/enterprise_agent/integration_ui.py',
    'scripts/demo_workflow_draft_intake.py',
    'tests/test_workflow_draft_intake.py',
    'tests/test_workflow_draft_intake_ui.py',
    'tests/test_workflow_draft_intake_demo.py',
]
record = {
    'schema_version': 'manual-continuation-v1',
    'recorded_at_utc': datetime.now(timezone.utc).isoformat(),
    'actual_execution_date_beijing': '2026-12-03',
    'original_plan_date': '2026-12-02',
    'reason': 'Resume interrupted draft-intake delivery after user reported the interruption.',
    'kind': 'manual_continuation_of_engineering_acceptance',
    'new_agent_runs': 0, 'new_model_requests': 0, 'new_tokens': 0,
    'original_plan_and_ledger_preserved': True,
    'scope': ['full_offline_checks', 'archived_candidate_intake_in_snapshot',
              'actual_ui_capture', 'results_and_checkpoint', 'authorized_private_github_delivery'],
    'source_files': [
        {'path': name, 'sha256': hashlib.sha256((ROOT / name).read_bytes()).hexdigest()}
        for name in paths
    ],
}
with (OUT / 'continuation-20261203.public.json').open('x', encoding='utf-8') as stream:
    json.dump(record, stream, ensure_ascii=False, indent=2)
print(json.dumps({'recorded': True, 'date_beijing': '2026-12-03', 'model_requests': 0}))
