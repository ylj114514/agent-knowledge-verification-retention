"""Preserve historical files and save reviewed results; no paid calls or publication."""
import hashlib,json,sys
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path("D:/大四上实验课");WORK=Path(__file__).parent
OUT=ROOT/"artifacts/memory_research/mr-v11/20261129-bounded-unknown-v1"
sys.path[:0]=[str(ROOT/"src"),str(ROOT/"scripts")]
import run_memory_research_v11_bounded_unknown as m

def copy_new(a,b):
 b.parent.mkdir(parents=True,exist_ok=True)
 with b.open("xb") as stream:stream.write(a.read_bytes())
 assert a.read_bytes()==b.read_bytes()
def write_new(p,v):
 with p.open("x",encoding="utf-8") as stream:json.dump(v,stream,ensure_ascii=False,indent=2)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 m.Formation(ROOT).verify()
 docs=ROOT/"docs/memory-research-mr11"
 copy_new(WORK/"results-20261129.md",docs/"results-20261129.md")
 copy_new(WORK/"evaluator-results/unknown-results.md",docs/"failure-analysis-20261129.md")
 copy_new(WORK/"evaluator-results/unknown-summary.public.json",OUT/"evaluator/unknown-summary.public.json")
 for p in sorted((WORK/"charts").iterdir()):
  if p.is_file() and p.suffix in {".png",".svg",".json"}:copy_new(p,OUT/"charts"/p.name)
 latest=ROOT/"docs/research-latest.md";old=latest.read_bytes();copy_new(latest,OUT/"research-latest.before.md")
 header="""# 最新研究成果 · 2026-11-29

本轮完成95次真实请求，研究RARR启发的受限字段修订。对象、规则和执行步骤由程序保留，只允许修改尚未明确项；已接入原应用的只读归档页面。

|本轮观察|FULL整份重写|PATCH只改未知项|
|---|---:|---:|
|输出与原文定位通过|38/38|38/38|
|原明确错误完整修复|0/18|0/18|
|合理未知保留|172/172|172/172|
|新增明确矛盾|0|2|
|修订部分费用估算/元|0.2458344|0.0964668|

修订部分估费下降60.8%；19次共享检查另计0.09910992元，整轮682139 token、合计估费0.44141112元。费用为usage估计而非账户账单。5个独立来源、19份旧草稿的重复检查不是76道新任务；0次完整Agent任务、0张新卡发布。没有获得语义质量或任务正确率提升证据。

[详细结果](memory-research-mr11/results-20261129.md) · [实际失败与局部澄清](memory-research-mr11/failure-analysis-20261129.md) · [方法协议](memory-research-mr11/bounded-unknown-protocol-20261129.md) · [论文对应](memory-research-mr11/papers-20261129.md)

桌面交付：`C:/Users/52697/Desktop/大四上/近期成果展示_2026-11-29`，24页PPT与逐页Word讲解。此前记录完整保留如下。

---

"""
 latest.write_bytes(header.encode("utf-8")+old)
 assert latest.read_bytes()[len(header.encode("utf-8")):]==old
 checks=m.read(OUT/"checks-full/result.public.json");audit=m.read(OUT/"source-audit.public.json")
 assert checks["junit_counts"]=={"status":"read","test_cases":3051,"errors":0,"failed":0,"skipped":1,"passed":3050}
 assert audit["all_frozen_files_match"] and audit["ledger_intent_response_reconciled"]
 databases=m.read(OUT/"checks-full/root-databases.after.json")
 for d in databases:assert sha(ROOT/d["path"])==d["sha256"]
 receipt={"at":datetime.now(timezone.utc).isoformat(),"kind":"research_acceptance_separate_from_task_effect","code_checkpoint":"4cbed572dbd8e6489f5636fe5202971e1e69f6fb","actual_requests":95,"known_tokens":682139,"api_failures":0,"diagnostic_retries":0,"fixed_final_slots":76,"independent_source_guides":5,"semantic_review":"development_assistant_not_independent_human","primary_complete_repairs":{"FULL":0,"PATCH":0,"denominator_each":18},"new_unknown_contradictions":{"FULL":0,"PATCH":2},"usage_estimate_cny":0.44141112,"account_bill_verified":False,"complete_agent_runs":0,"published_cards":0,"freeze_verified":True,"root_database_hashes_unchanged":len(databases),"pytest":checks["junit_counts"],"ruff_passed":checks["ruff_returncode"]==0,"actual_ui_checked":m.read(OUT/"ui-reviewed-check.public.json")["passed"],"decision":"retain optional bounded-editing engineering capability; do not publish candidates or claim semantic/Agent gains","next_hypotheses_not_tested":["condition coverage versus interaction ambiguity","general rule versus example scope","additional/one-or-more connective interpretation"],"research_target_achieved":"paired formation-quality and cost comparison completed, including negative results","unverified":["unseen task generalization","cross-session candidate adoption","official benchmark task accuracy","independent human review","account bill"]}
 write_new(OUT/"acceptance.public.json",receipt)
 m.Formation(ROOT).verify()
 print(json.dumps(receipt,ensure_ascii=False))
if __name__=="__main__":main()
