"""Run only the frozen paid study after required offline gates have passed."""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path('D:/大四上实验课')
OUT=ROOT/'artifacts/memory_research/mr-v11/20261203-scope-fields-v1'
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'scripts')]
import run_memory_research_v11_scope_check as study
from enterprise_agent.paper_reproduction_model import write_new,file_hash

def main():
    check=study.read(OUT/'checks-full/result.public.json')
    if not (check['pytest_returncode']==check['ruff_returncode']==0 and check['root_databases_unchanged']):
        raise RuntimeError('Full offline checks are required')
    f=study.Formation(ROOT);f.verify()
    if not study.runtime_base.window_timeout('task'):
        raise RuntimeError('Outside automatic start window')
    if not f.cfg().secret():
        raise RuntimeError('Configured credential unavailable')
    write_new(OUT/'live-start.public.json',{
        'at_utc':datetime.now(timezone.utc).isoformat(),
        'fixed_primary_requests':160,'complete_agent_runs_planned':0,
        'freeze_sha256':file_hash(OUT/'freeze.public.json'),
        'scoring_protocol_sha256':file_hash(OUT/'evaluator/scoring-protocol.public.json'),
        'offline_result_sha256':file_hash(OUT/'checks-full/result.public.json'),
        'preflight_is_live_result':False,'new_ledger':str(f.ledger.relative_to(ROOT)),
        'permission_scope':'User authorized sufficient automatic experiment budget; fixed 160 primary calls with bounded diagnostic retries.',
        'limits':study.LIMITS})
    f.run()
if __name__=='__main__':main()
