"""Read-only final verification, then append one receipt."""
import hashlib,json,sys,zipfile
from pathlib import Path
from datetime import datetime,timezone
ROOT=Path("D:/大四上实验课");WORK=Path(__file__).parent
OUT=ROOT/"artifacts/memory_research/mr-v11/20261129-bounded-unknown-v1"
DESKTOP=Path("C:/Users/52697/Desktop/大四上/近期成果展示_2026-11-29")
sys.path[:0]=[str(ROOT/"src"),str(ROOT/"scripts")]
import run_memory_research_v11_bounded_unknown as m
def read(p):return json.loads(p.read_text(encoding="utf-8-sig"))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
m.Formation(ROOT).verify()
dbs=read(OUT/"checks-full/root-databases.after.json")
for d in dbs:assert sha(ROOT/d["path"])==d["sha256"]
sync=read(OUT/"github-sync.public.json");assert sync["push_performed"] and not sync["force_push"]
files={}
for name in ("近期成果汇报_知识库构建与知识沉淀机制.pptx","近期成果汇报_知识库构建与知识沉淀机制.pdf","逐页讲解_近期成果汇报.docx","逐页讲解_近期成果汇报.md","24页总览.png","今日实验结果.png","项目总体架构.png","阅读与来源说明.md"):
 p=DESKTOP/name;assert p.is_file()
 files[name]={"sha256":sha(p),"bytes":p.stat().st_size}
 if p.suffix in {".pptx",".docx"}:
  with zipfile.ZipFile(p) as z:assert z.testzip() is None
receipt={"at":datetime.now(timezone.utc).isoformat(),"kind":"final_delivery_and_preservation_check","freeze_verified":True,"root_database_hashes_unchanged":len(dbs),"actual_requests":95,"known_tokens":682139,"complete_agent_runs_today":0,"new_knowledge_published":0,"desktop_files":files,"remote_commit":sync["remote_commit"],"remote_url":sync["url"],"assistant_review_not_independent_human":True,"conclusion":"Revision output and estimated cost reduced in this sample, no complete repair of target contradictions; no task-effect gain proved.","presentation_today_and_history_separated":True,"temporary_preview_server_stopped":True}
with (OUT/"final-checkpoint.public.json").open("x",encoding="utf-8") as f:json.dump(receipt,f,ensure_ascii=False,indent=2)
print(json.dumps(receipt,ensure_ascii=False))
