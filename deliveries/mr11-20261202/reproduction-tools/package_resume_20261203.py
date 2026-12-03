"""Export only today's inspected engineering implementation and receipts."""
import hashlib
import importlib.util
import json
from pathlib import Path
ROOT=Path('D:/大四上实验课');WORK=Path(__file__).parent
OUT=ROOT/'artifacts/memory_research/mr-v11/20261202-draft-intake-v1'
DEST=WORK/'delivery'
spec=importlib.util.spec_from_file_location('guard',WORK.parent/'memory-round-20261129/export_guard.py')
guard=importlib.util.module_from_spec(spec);spec.loader.exec_module(guard)
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 checks=read(OUT/'checks-full-resume-20261203/result.public.json');demo=read(OUT/'intake.public.json')
 assert checks['pytest_returncode']==checks['ruff_returncode']==0 and checks['root_databases_unchanged']
 assert demo['model_requests']==demo['published_cards']==0 and read(OUT/'verification.public.json')['checks_passed']
 assert read(OUT/'ui-capture/acceptance.json')['passed']
 if DEST.exists():raise FileExistsError('Previous package preserved')
 rel=['src/enterprise_agent/workflow_draft_intake.py','src/enterprise_agent/workflow_draft_intake_ui.py',
  'src/enterprise_agent/integration_ui.py','scripts/demo_workflow_draft_intake.py',
  'tests/test_workflow_draft_intake.py','tests/test_workflow_draft_intake_ui.py',
  'tests/test_workflow_draft_intake_demo.py','docs/memory-research-mr11/draft-intake-protocol-20261202.md',
  'docs/memory-research-mr11/papers-20261202.md','docs/memory-research-mr11/results-20261202.md','docs/research-latest.md']
 project=[ROOT/p for p in rel]
 project+=list(OUT.glob('*.public.json'))
 project+=[OUT/'papers'/n for n in ('manifest.json','paper-notes.md','pricing.public.json','acceptance.public.json')]
 project+=[OUT/'checks-full-resume-20261203'/n for n in ('result.public.json','pytest.junit.xml','ruff.log','root-databases.before.json','root-databases.after.json')]
 project+=[p for folder in ('ui-capture','charts') for p in (OUT/folder).glob('*') if p.is_file() and p.suffix in {'.png','.svg','.json','.md'}]
 project += [OUT/'checks-full/interruption.public.json', OUT/'checks-full/pytest.log']
 project=sorted(set(project));helpers=list(WORK.glob('*.py'))
 blobs=[(p.relative_to(ROOT),guard.safe_bytes(p,ROOT)) for p in project]
 blobs += [(Path('reproduction-tools')/p.name,guard.safe_bytes(p,WORK)) for p in helpers]
 blobs.append((Path('README.md'),(WORK/'delivery-readme.md').read_bytes()))
 DEST.mkdir()
 for name,data in blobs:
  target=DEST/name;target.parent.mkdir(parents=True,exist_ok=True)
  with target.open('xb') as f:f.write(data)
 entries=[{'path':p.relative_to(DEST).as_posix(),'sha256':sha(p),'bytes':p.stat().st_size} for p in sorted(DEST.rglob('*')) if p.is_file()]
 with (DEST/'manifest.json').open('x',encoding='utf-8') as f:json.dump(entries,f,ensure_ascii=False,indent=2)
 with (WORK/'local-checkpoint-files.json').open('x',encoding='utf-8') as f:json.dump([p.relative_to(ROOT).as_posix() for p in project],f,ensure_ascii=False,indent=2)
 print(json.dumps({'files':len(entries)+1,'bytes':sum(r['bytes'] for r in entries),'model_requests':0,'private_databases_exported':False}))
if __name__=='__main__':main()
