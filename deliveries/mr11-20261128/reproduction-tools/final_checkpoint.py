"""Read-only preservation checks, then one append-only final receipt."""
import hashlib
import json
from pathlib import Path
from datetime import datetime, timezone
import sys
import zipfile

ROOT=Path('D:/大四上实验课')
WORK=Path(__file__).parent
OUT=ROOT/'artifacts/memory_research/mr-v11/20261128-source-revision-v1'
DESKTOP=Path('C:/Users/52697/Desktop/大四上/近期成果展示_2026-11-28')
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'scripts')]
import run_memory_research_v11_source_revision as m

def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

m.Formation(ROOT).verify()
databases=read(OUT/'checks-full/root-databases.after.json')
for record in databases:
    assert sha(ROOT/record['path'])==record['sha256'],record['path']
data=read(OUT/'comparison.public.json')
assert data['actual_requests']==39 and data['known_tokens']==292426
assert data['complete_agent_runs']==data['published_cards']==0
sync=read(OUT/'github-sync.public.json')
assert sync['push_performed'] and not sync['force_push']
files={}
for name in ('近期成果汇报_知识库构建与知识沉淀机制.pptx','近期成果汇报_知识库构建与知识沉淀机制.pdf','逐页讲解_近期成果汇报.docx','逐页讲解_近期成果汇报.md','22页总览.png','今日实验结果.png','项目总体架构.png','阅读与来源说明.md'):
    p=DESKTOP/name
    assert p.is_file()
    files[name]={'sha256':sha(p),'bytes':p.stat().st_size}
    if p.suffix in ('.pptx','.docx'):
        with zipfile.ZipFile(p) as z:assert z.testzip() is None
receipt={'at':datetime.now(timezone.utc).isoformat(),'kind':'final_delivery_and_preservation_check','root_database_hashes_unchanged':len(databases),'freeze_verified':True,'actual_requests':39,'known_tokens':292426,'new_knowledge_published':0,'complete_agent_runs_today':0,'desktop_files':files,'remote_commit':sync['remote_commit'],'remote_url':sync['url'],'source_semantic_review':'development_assistant_not_independent_human','research_effect_claim':'local source-clause repair observed; stable overall or downstream gain not established','presentation_today_and_history_separated':True}
target=OUT/'final-checkpoint.public.json'
with target.open('x',encoding='utf-8') as f:json.dump(receipt,f,ensure_ascii=False,indent=2)
print(json.dumps(receipt,ensure_ascii=False))
