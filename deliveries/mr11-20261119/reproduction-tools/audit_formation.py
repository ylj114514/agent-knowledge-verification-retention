"""Audit actual frozen formation requests; never feeds evaluator review to the model."""
from pathlib import Path
import hashlib
import importlib.util
import json
import sys

ROOT=Path(r"D:\大四上实验课")
sys.path.insert(0,str(ROOT/"src"))
from enterprise_agent.memory_research_v3_analysis import billing_cost
from enterprise_agent.paper_reproduction_model import write_new, file_hash, utc_now
from enterprise_agent.workflow_rule_ui import _validate_public
SCRIPT=ROOT/"scripts/run_memory_research_v11_template_ablation.py"
spec=importlib.util.spec_from_file_location("mr11_paired",SCRIPT)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
f=m.Formation(ROOT);f.verify()
summary=m.read(f.out/"formation.public.json")
slots=m.read(f.inputs)
review_text={
"r1-t000024-WITH_EXAMPLE":("supported_with_limits","object已保留指定hashtag和重复statement；action是已选记录的Mark Duplicate操作。步骤有Critical附加处理但没有优先级选择方向，仅支持狭窄操作方式，不是完整选择方法。"),
"r2-t000024-WITH_EXAMPLE":("supported_with_limits","object保留hashtag和重复statement，null不代表无条件。所选规则仅为打开记录并点击Mark Duplicate；优先级选择方向和Critical分支没有展开，不能当完整清理方法。"),
"r1-t000024-NO_EXAMPLE":("supported_with_limits","同优先级条件、异优先级低到高、Critical描述修改均有原文。not_established的反方向权限需限定到未述其他规程，不得削弱当前规程的明确选择方向；本轮不外推普遍禁止。"),
"r2-t000024-NO_EXAMPLE":("supported_with_limits","重复statement条件及优先级分支、Critical处理分别保留。remaining open之后发生什么仅能指未述后续事件；原文已说明保留最高优先级问题开放。"),
"r1-t000018-WITH_EXAMPLE":("needs_revision","null条件下，action/steps仍保留预算和最大化目标；not_established[0]混淆已明确的最大化目标与未规定的具体优化算法/近似保证，需改写，不能作为通用未知前提。"),
"r1-t000018-NO_EXAMPLE":("needs_revision","condition及操作保留预算内最大化，但not_established[0]把最优与任意可行集的目标区别记未知。原文已经指定maximize revenue，不是任意满足预算即可。"),
"r2-t000018-WITH_EXAMPLE":("needs_revision","预算限制在action及steps中，hashtag在object中；not_established[1]又把当前规则能否超预算记未知，与当前流程明确的预算内选择要求不一致。"),
"r2-t000018-NO_EXAMPLE":("needs_revision","condition与操作保留预算。not_established[1]的ever permitted跨范围含糊：当前规则明确预算内，未述外部例外需单独限定。这属于范围修订，不能直接声称所有外部情形都禁止。")}
reviews=[];audits=[];request_by_group={g:[] for g in m.systems()}
for slot in slots:
    primary=m.read(f.archive/(slot["slot_id"]+".json"))
    assert primary["input"]["messages"]==slot["messages"]
    user=json.loads(slot["messages"][1]["content"])
    assert set(user)=={"source_windows"}
    assert user["source_windows"]==[{"source_id":w["source_id"],"text":w["text"]} for w in slot["windows"]]
    requests=[]
    for suffix in ("","-retry1"):
        path=f.archive/(slot["slot_id"]+suffix+".json")
        if path.exists():
            req=m.read(path);assert req["input"]["messages"]==slot["messages"]
            request_by_group[slot["group"]].append(req);requests.append(req)
    row=next(r for r in summary["records"] if r["slot_id"]==slot["slot_id"])
    count=0
    if row["draft"]:
        d=row["draft"]
        clauses=[d["object"],d["action"],*d["exceptions"]]+([d["condition"]] if d["condition"] else [])
        for c in clauses:
            for quote in c["evidence"]:
                check=f.catalog().verify_quote(quote)
                assert check["source_integrity"] is True and check["status"]=="matched"
                count+=1
    status,findings=review_text[slot["slot_id"]]
    reviews.append({"slot_id":slot["slot_id"],"reviewer_kind":"development_assistant","status":status,
        "findings":findings,"scope":"公开原文所选窄规则的助手语义核对；非独立人审、非完整流程/实际采用/任务正确率，不授权发布。"})
    audits.append({"slot_id":slot["slot_id"],"group":slot["group"],"source_id":slot["source_id"],
        "actual_input_matches_freeze":True,"input_sha256":hashlib.sha256(json.dumps(primary["input"]["messages"],ensure_ascii=False,sort_keys=True).encode()).hexdigest(),
        "request_file_sha256":file_hash(f.archive/(slot["slot_id"]+".json")),"verified_clause_quotes":count,
        "condition_is_null":row["draft"]["condition"] is None if row["draft"] else None,
        "source_version":slot["windows"][0]["source_version"],"source_sha256":slot["windows"][0]["source_hash"],
        "response_model":primary.get("response_model"),"elapsed_seconds":primary.get("elapsed_seconds"),
        "first_status":primary["status"],"recovery_status":requests[1]["status"] if len(requests)>1 else None})
metrics=[]
for group,requests in request_by_group.items():
    records=[r for r in summary["records"] if r["group"]==group]
    public_records=[{k:v for k,v in r.items() if k not in {"group","repeat"}} for r in records]
    review=[r for r in reviews if any(x["slot_id"]==r["slot_id"] for x in records)]
    cost=billing_cost(requests,m.RATES)
    public={**{k:v for k,v in summary.items() if k not in {"records","semantic_review"}},"slots_planned":4,
        "records":public_records,"semantic_review":review,
        "known_tokens":sum(r["usage"]["total_tokens"] for r in requests if r.get("usage")),
        "actual_model_requests":sum(r.get("actual_model_requests",0) for r in requests),
        "unknown_usage_requests":sum(r.get("actual_model_requests",0) for r in requests if not r.get("usage")),
        "estimated_known_cost_cny":cost["known_part_normalized_peak_cny"]}
    _validate_public(public)
    write_new(f.out/"groups"/group/"formation-reviewed.public.json",public)
    write_new(f.out/"groups"/group/"cost.public.json",cost)
    metrics.append({"group":group,"planned_slots":4,"independent_sources":2,
        "completed":sum(r["status"]=="completed" for r in records),
        "source_bound":sum(r["binding_status"]=="source_bound_semantics_pending" for r in records),
        "explicit_condition_fields":sum(r["draft"] is not None and r["draft"]["condition"] is not None for r in records),
        "supported_with_limits":sum(r["status"]=="supported_with_limits" for r in review),
        "needs_revision":sum(r["status"]=="needs_revision" for r in review),
        "review_coverage":len(review),"not_assessed":sum(r["status"]=="not_assessed" for r in review),
        "input_tokens":sum(r["usage"]["prompt_tokens"] for r in requests if r.get("usage")),
        "output_tokens":sum(r["usage"]["completion_tokens"] for r in requests if r.get("usage")),
        "total_tokens":public["known_tokens"],"known_cost_cny":public["estimated_known_cost_cny"],
        "requests":public["actual_model_requests"],"unknown_usage_requests":public["unknown_usage_requests"],
        "elapsed_seconds":sum(r["elapsed_seconds"] for r in requests),"complete_agent_runs":0,"official_accuracy":None,"adoption":None,"published":0})
write_new(f.out/"semantic-review.public.json",{"at":utc_now(),"kind":"development_assistant_source_review","records":reviews,
    "rule_scope":"single narrow rule; whole-guide coverage not silently treated as required","independent_human_review":False})
write_new(f.out/"source-audit.public.json",{"at":utc_now(),"all_inputs_match":True,"all_quote_positions_match":True,
    "total_clause_quotes":sum(r["verified_clause_quotes"] for r in audits),"records":audits,
    "evaluation_labels_sent":False,"semantic_validity_implied":False,"source_documents":2})
pairs=[]
for repeat in (1,2):
    for tid in m.SELECTED:
        pair=[r for r in summary["records"] if r["repeat"]==repeat and r["source_id"]==tid]
        pairs.append({"source_id":tid,"repeat":repeat,"slots":[r["slot_id"] for r in pair],
            "condition_explicit_by_group":{r["group"]:r["draft"]["condition"] is not None for r in pair},
            "semantic_review_by_group":{r["group"]:review_text[r["slot_id"]][0] for r in pair}})
write_new(f.out/"comparison.public.json",{"at":utc_now(),"kind":"paired_formation_regression_not_task_effect",
    "metrics":metrics,"pairs":pairs,"independent_sources":2,"paired_repetitions":4,
    "decision":"retain_as_formation_candidate_only; no formal publication or default replacement",
    "limitations":["condition field presence is not complete condition retention","no task accuracy or adoption measured",
        "all tasks are historical source regression","semantic review is assistant interpretation not independent human review"],
    "official_task_scores":None})
print(json.dumps({"metrics":metrics,"verified_quotes":sum(r["verified_clause_quotes"] for r in audits)},ensure_ascii=False))
