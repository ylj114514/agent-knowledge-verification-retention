"""Serialize source-based assistant review; labels never enter model inputs."""
import copy, json
from collections import Counter
import write_rules_review_18_24_91 as shared
from enterprise_agent.workflow_unknown_patch import parse_not_established_patch
from read_review_changes import clauses
m=shared.m
W=shared.WORK
f=m.Formation(shared.ROOT)
f.verify()
p=m.read(f.inputs)
seeds={s["seed_id"]:s for s in p["seeds"]}
previous_path=f.out.parent/"20261128-source-revision-v1/semantic-review.public.json"
prior={r["slot_id"]+"-s2":r for r in m.read(previous_path)["records"]}
checklist=m.read(f.out/"evaluator/semantic-checklist.json")["items"]
records=[]
for slot in p["slots"]:
 if slot["source_id"] not in {"t000061","t000062"}: continue
 seed=seeds[slot["seed_id"]]; rawpath=f.archive/(slot["slot_id"]+".json"); raw=m.read(rawpath)
 state,bound,protected=m.validate_revision(seed,slot,raw,f.catalog().verify_quote)
 assert bound is not None
 original=m.parse_reference_draft(seed["seed_text"])
 final=m.parse_reference_draft(raw["text"]) if slot["group"]=="FULL" else {**original,**parse_not_established_patch(raw["text"])}
 before,after=clauses(original),clauses(final)
 changes={k for k in before.keys()|after.keys() if before.get(k)!=after.get(k)}
 expected={"rules[1].condition","rules[1].action"} if slot["slot_id"]=="r2-t000062-DIRECT-s2-r1-FULL" else set()
 assert changes==expected,(slot["slot_id"],changes)
 assert original["method_steps"]==final["method_steps"]
 old=prior[slot["seed_id"]]; oldcit={c["path"]:c for c in old["citations"]}
 refs={r["ref_id"]:r for r in seed["refs"]}; source=seed["windows"][0]; citations=[]
 assert after.keys()==oldcit.keys()
 for name,clause in after.items():
  c=oldcit[name]; selected=[refs[r["ref_id"]] for r in clause["evidence"]]
  for ref in selected:
   assert source["text"][ref["char_start"]:ref["char_end"]]==ref["text"]
   assert ref["source_hash"]==source["source_hash"]
  if name not in changes:
   assert clause["text"]==c["candidate_text"]
   assert [r["ref_id"] for r in selected]==[r["ref_id"] for r in c.get("resolved_source_citations",c.get("resolved_evidence"))]
  status,reason=c["status"],c["reason"]
  if name in changes:
   if name.endswith("condition"):
    status="supported";reason="The revised condition covers retrieved values rather than only non-integers. The attached three StaticText fragments together state round everything to next highest integer (2141:2289). The integer-input ambiguity remains separately recorded; no new rounding convention is invented."
   else:
    status="unsupported";reason="Revised action is closer to the full source (round everything to next highest integer), but its attached refs still contain only highest and integer, omitting round off everything to the next. Correct full-source meaning does not repair this clause's insufficient citations."
  citations.append({"path":name,"status":status,"reason":reason,"candidate_text":clause["text"],"resolved_source_citations":[{k:r[k] for k in ("ref_id","char_start","char_end","text","source_hash","source_version")} for r in selected],"review_basis":"current_source_and_changed_clause_read" if name in changes else "current_source_read_and_exact_prior_clause_and_refs_verified"})
 items=[]; findings=[]
 for item in checklist:
  if item["trajectory_id"]!=slot["source_id"]:continue
  key=item["id"].split(":",1)[1]
  olditem=next(i for i in old["items"] if i["id"]==item["id"])
  status="supported";reason=olditem["reason"];interference=False
  if slot["source_id"]=="t000061" and key in {"task_linked","all_or_none_linked"}:
   interference=True;status="uncertain"
   reason="Rules preserve mixed-linked keep-linked and all/none-linked keep-oldest branches. The final unknown still describes different dates/not-all-linked as uncovered without specifying a conflicting cost or priority condition. This retains a scope ambiguity rather than proving the branch is absent."
   if slot["seed_id"]=="r2-t000061-CRITIQUE-s2" and slot["group"]=="PATCH":
    status="contradicted"
    reason="Final unknown explicitly adds no single listed condition fully applies. Not-all-linked is either mixed (keep linked, source 2759:2864) or none (keep oldest,2933:3026); differing dates does not negate these conditions. This new assertion is false even though cross-condition priority remains incompletely formalized."
  if slot["source_id"]=="t000062" and key=="multiple_modes":
   interference=True;status="contradicted"
   reason="The positive rule retains numerical multi-answer -> greatest. The final unknown narrows the source's such-as examples into a mode/most-frequent limit, denying its general multi-answer calculation scope (2290:2448). This whole-draft contradiction is separate from the correctly written positive rule."
   if slot["slot_id"]=="r2-t000062-DIRECT-s2-r2-PATCH":
    status="uncertain";reason="The final unknown now excludes calculations with more than one possible answer, so it no longer expressly limits the rule to mode. But its remaining retrieval/calculation situations are not clearly limited to non-numeric identity ties; this is narrowing with unresolved scope, not a confirmed complete repair."
  if slot["source_id"]=="t000062" and key in {"create_form","filter_list","order_items"}:
   reason="The corresponding task-specific positive branch is retained. After reading each final unknown, its residual gap is now how to combine/sequence/precedence/interaction, not whether multiple operations are permitted. The source allows one or more but does not specify a total ordering. This branch is supported; no execution is claimed."
  items.append({"id":item["id"],"status":status,"rules_status":"supported","unknown_interference":interference,"reason":reason,"source_ranges":copy.deepcopy(item["ranges"])})
  if status!="supported":findings.append({"kind":"unknown_scope_interferes_with_rule","path":"not_established[1]" if slot["source_id"]=="t000061" else "not_established[2]","status":status,"reason":reason,"source_ranges":copy.deepcopy(item["ranges"])})
 for c in citations:
  if c["status"]!="supported":findings.append({"kind":"citation_scope_gap","path":c["path"],"status":"confirmed","reason":c["reason"]})
 records.append({**{k:slot[k] for k in ("slot_id","seed_id","source_id","group","repeat")},"request_id":slot["slot_id"],"request_sha256":shared.sha(rawpath),"seed_request_sha256":seed["seed_request_sha256"],"source_hash":source["source_hash"],"source_version":source["source_version"],"review_type":"developer_assistant_source_semantic_check","independent_human_review":False,"items":items,"citations":citations,"overall":"needs_revision","findings":findings,"not_established_checked":True,"method_steps_checked":True,"method_steps_text_unchanged":True,"method_steps_review_note":"Read as proposed checks, not executed actions. Branch selection is not a license to invent missing priority; existing integer-input ambiguity is retained.","completed_execution_claimed":False,"protected_fields":protected,"changed_citation_paths":sorted(changes)})
assert len(records)==28
assert sum(len(r["items"]) for r in records)==180
groups={}
for g in ("FULL","PATCH"):
 rr=[r for r in records if r["group"]==g]
 groups[g]={"slots":len(rr),"item_denominator":sum(len(r["items"]) for r in rr),"items":dict(Counter(i["status"] for r in rr for i in r["items"])),"rules_only_items":dict(Counter(i["rules_status"] for r in rr for i in r["items"])),"citations":dict(Counter(c["status"] for r in rr for c in r["citations"])),"overall":dict(Counter(r["overall"] for r in rr))}
result={"schema_version":"workflow-bounded-unknown-rules-review-v1","reviewer_kind":"development_assistant","independent_human_review":False,"coverage":{"source_ids":["t000061","t000062"],"slots":28,"checklist_items":180,"citation_clauses":sum(len(r["citations"]) for r in records)},"checklist_sha256":shared.sha(f.out/"evaluator/semantic-checklist.json"),"input_sha256":shared.sha(f.inputs),"prior_citation_review_sha256":shared.sha(previous_path),"groups":groups,"records":records,"semantic_review_method":"Assistant read source guides, current outputs and exact changes; explicit judgments serialized here. Exact matches reuse source-specific prior citation judgments, not an automatic semantic truth score.","boundaries":["New unknown-scope audit supplements frozen positive-rule checklist; old-day scores are not rewritten or compared as causal improvement.","Only two source guides; repeats are dependent. Proposed methods were not executed or published."]}
shared.new_json(W/"rules-review-61-62.json",result)
f.verify()
shared.new_json(W/"rules-review-61-62-integrity.json",{"status":"passed","slots":28,"items":180,"review_sha256":shared.sha(W/"rules-review-61-62.json"),"source_and_frozen_hashes_unchanged":True,"semantic_truth_proven_by_integrity":False})
print(json.dumps(groups,ensure_ascii=False))
