"""Explicit, scanned, append-only research delivery. Import is read-only."""
import importlib.util,json,hashlib,zipfile
from pathlib import Path
ROOT=Path("D:/大四上实验课")
WORK=Path(__file__).parent
OUT=ROOT/"artifacts/memory_research/mr-v11/20261129-bounded-unknown-v1"
DEST=WORK/"delivery"
DESKTOP=Path("C:/Users/52697/Desktop/大四上/近期成果展示_2026-11-29")
spec=importlib.util.spec_from_file_location("previous_pack",WORK/"export_guard.py")
safe=importlib.util.module_from_spec(spec);spec.loader.exec_module(safe)
def read(p):return json.loads(p.read_text(encoding="utf-8-sig"))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 if DEST.exists():raise FileExistsError("Previous package preserved")
 project=[ROOT/"src/enterprise_agent"/n for n in ("workflow_unknown_patch.py","workflow_unknown_ui.py","integration_ui.py")]
 project += [ROOT/"scripts/run_memory_research_v11_bounded_unknown.py",ROOT/"docs/research-latest.md"]
 project += [ROOT/"tests"/n for n in ("test_workflow_unknown_patch.py","test_workflow_unknown_ui.py","test_workflow_bounded_unknown_experiment.py")]
 project += [ROOT/"docs/memory-research-mr11"/n for n in ("bounded-unknown-protocol-20261129.md","papers-20261129.md","results-20261129.md","failure-analysis-20261129.md","results-20261128.md","papers-20261128.md","source-revision-protocol-20261128.md")]
 project += sorted(OUT.glob("*.public.json"))
 project += [OUT/"live.log"]
 project += [OUT/"checks-full"/n for n in ("result.public.json","pytest.junit.xml","ruff.log","root-databases.before.json","root-databases.after.json")]
 project += [OUT/"papers"/n for n in ("paper-notes.md","manifest.json")]
 project += sorted((OUT/"evaluator").glob("*.json"))
 project += [p for p in (OUT/"ui-capture").iterdir() if p.suffix in {".png",".json"}]
 project += [p for p in (OUT/"charts").iterdir() if p.suffix in {".png",".svg",".json"}]
 project += [OUT.parent/"20261128-source-revision-v1"/n for n in ("formation.public.json","semantic-review.public.json","comparison.public.json","acceptance.public.json")]
 project += [ROOT/"artifacts/memory_research/mr-v9/longmemeval-v2-20261106/ingestion/acquisition.public.json"]
 project=sorted(set(project))
 excluded_tests={"test_memory_research_v5_service.py","test_public_benchmark_experiment.py"}
 code=sorted(set(safe.code_files()+[p for p in (ROOT/"tests").glob("*.py") if p.name not in excluded_tests]+list(ROOT.glob("SPEC*.md"))+[ROOT/"README.md"]))
 helpers=[p for p in WORK.glob("*.py") if p.name not in {"capture_ui.py","capture_ui_v2.py"}]
 presentations=[DESKTOP/n for n in ("近期成果汇报_知识库构建与知识沉淀机制.pptx","逐页讲解_近期成果汇报.docx","逐页讲解_近期成果汇报.md","24页总览.png","今日实验结果.png","项目总体架构.png","阅读与来源说明.md")]
 config=read(WORK/"delivery-additions.json")
 extra=[]
 for row in config["files"]:
  origin=Path(row["source"]);rel=Path(row["destination"])
  assert not rel.is_absolute() and ".." not in rel.parts
  assert sha(origin)==row["sha256"]
  extra.append((rel,safe.safe_bytes(origin,Path(row["allowed_root"]))))
 missing=[str(p) for p in project+code+helpers+presentations if not p.is_file()]
 assert not missing,missing
 for p in presentations:
  if p.suffix in {".pptx",".docx"}:safe.scan_pptx(p)
  if p.suffix==".pptx":assert sha(p)==config["approved_pptx_sha256"]
  if p.suffix==".docx":assert sha(p)==config["approved_docx_sha256"]
 formation=read(OUT/"formation.public.json");checks=read(OUT/"checks-full/result.public.json")
 assert formation["actual_model_requests"]==95 and len(formation["records"])==76
 assert formation["known_tokens"]==682139 and formation["published_cards"]==0
 assert checks["pytest_returncode"]==checks["ruff_returncode"]==0 and checks["root_databases_unchanged"]
 assert read(OUT/"ui-capture/acceptance.json")["passed"]
 selected=[(p,safe.safe_bytes(p,ROOT)) for p in project]
 codebytes=[(p,safe.safe_bytes(p,ROOT)) for p in code]
 helperbytes=[(p,safe.safe_bytes(p,WORK)) for p in helpers]
 ppbytes=[(p,safe.safe_bytes(p,DESKTOP)) for p in presentations]
 DEST.mkdir()
 def put(rel,data):
  target=DEST/rel;target.parent.mkdir(parents=True,exist_ok=True)
  with target.open("xb") as stream:stream.write(data)
 for p,data in selected:put(p.relative_to(ROOT),data)
 with zipfile.ZipFile(DEST/"code-snapshot.zip","x",zipfile.ZIP_DEFLATED) as archive:
  for p,data in codebytes:archive.writestr(p.relative_to(ROOT).as_posix(),data)
 put(Path("code-snapshot.manifest.json"),json.dumps([{"path":p.relative_to(ROOT).as_posix(),"sha256":hashlib.sha256(b).hexdigest(),"bytes":len(b)} for p,b in codebytes],ensure_ascii=False,indent=2).encode())
 for p,data in helperbytes:put(Path("reproduction-tools")/p.name,data)
 for p,data in ppbytes:put(Path("presentation")/p.name,data)
 for rel,data in extra:put(rel,data)
 put(Path("presentation/README.md"),("# 近期成果汇报 2026-11-29\n\n24页PPT与Word逐页讲解，真实归档与来源核查。PDF只在本机桌面交付。\n\n"+"\n".join("- ["+p.name+"]("+p.name+")" for p in presentations)+"\n").encode())
 put(Path("excluded-test-fixtures.json"),json.dumps({"files":[{"path":"tests/"+n,"sha256":sha(ROOT/"tests"/n)} for n in sorted(excluded_tests)],"reason":"Credential-shaped test constants rejected by conservative export scanner; originals preserved locally; full pytest report remains actual local validation. This export does not claim all tests are bundled."},ensure_ascii=False,indent=2).encode())
 put(Path("README.md"),("# 范围受限的经验修订 · 2026-11-29\n\n[研究报告](docs/memory-research-mr11/results-20261129.md) · [失败分析](docs/memory-research-mr11/failure-analysis-20261129.md) · [PPT与Word](presentation/README.md)\n\n5份公开历史开发指南、19份草稿、两组各38修订槽；95次真实请求、682139 token，0接口失败/重试。FULL与PATCH明确错误修复均0/18；PATCH新增2条矛盾。两组合理未知均保留172/172。修订部分usage估费0.2458344对0.0964668元，降约60.8%，共享检查另计0.09910992元，总0.44141112元（非账单）。\n\n没有完整Agent任务、没有发布新卡，未证明任务正确率或稳定语义质量提升。正式数据/模型/数据库/密钥不上传。源数据需按固定官方版本重建；本包包含源登记、形成结果、逐条评估、代码快照及检查日志。助手核查不是独立人工审核。\n").encode())
 entries=[{"path":p.relative_to(DEST).as_posix(),"sha256":sha(p),"bytes":p.stat().st_size} for p in sorted(DEST.rglob("*")) if p.is_file()]
 put(Path("manifest.json"),json.dumps(entries,ensure_ascii=False,indent=2).encode())
 with (WORK/"local-checkpoint-files.json").open("x",encoding="utf-8") as f:json.dump([p.relative_to(ROOT).as_posix() for p in project],f,ensure_ascii=False,indent=2)
 print(json.dumps({"files":len(entries),"code_files":len(codebytes),"remote_upload_performed":False}))
if __name__=="__main__":main()
