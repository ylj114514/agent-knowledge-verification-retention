"""Serialize manually inspected final-s2 source judgments. No paid/model calls.

All current final outputs were read, or unchanged clauses verified against the fully
read frozen seed and every changed clause read. This script only serializes judgments,
checks source locations/hashes, and totals the recorded statuses.
"""
import collections
import datetime
import hashlib
import json
from pathlib import Path

ROOT = Path(r"D:\大四上实验课")
RUN = ROOT / "runtime/memory_research/mr-v11/20261128-source-revision-v1"
ART = ROOT / "artifacts/memory_research/mr-v11/20261128-source-revision-v1"
INPUT = RUN / "formation-inputs.json"
CHECK = ART / "evaluator/semantic-checklist.json"
OUT = Path(__file__).with_name("review-61-62-91-v1.json")
OLD = Path(r"C:\Users\52697\Documents\Codex\2026-09-22\new-chat\memory-round-20261127\review-61-62-91-v1.json")
inputs = json.loads(INPUT.read_text(encoding="utf-8"))
checks = json.loads(CHECK.read_text(encoding="utf-8"))
old = json.loads(OLD.read_text(encoding="utf-8"))
source_ids = ("t000061", "t000062", "t000091")
old_base = {t: next(r for r in old["records"] if r["slot_id"] == f"r1-{t}-REF") for t in source_ids}

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def textsha(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()

assert sha(CHECK) == "62946ed650ab4e8508221a008b66c607bc60b296f3f8ab6b3cd59de80c6625ff"

def flat(z):
    result = {"object": z.get("object")}
    for i, rule in enumerate(z.get("rules", [])):
        for part in ("condition", "action"):
            result[f"rules[{i}].{part}"] = rule.get(part)
        for j, exc in enumerate(rule.get("exceptions", [])):
            result[f"rules[{i}].exceptions[{j}]"] = exc
    return result

# Explicit whole-candidate judgments, retaining yesterday's scope for ambiguities.
ITEMS = {
    "t000061:scope": ("supported", "仍限定short description包含指定hashtag的expense lines，未扩大为全库去重。"),
    "t000061:duplicate_definition": ("supported", "以相同short description定义重复，未以金额/日期相同代替。"),
    "t000061:task_linked": ("uncertain", "rules[1]保留mixed-linked保留关联项/删除其他项；not_established[1]却把不同日期、not all linked的情况笼统列为未知。若意指same-cost等交叉优先级需限定，现有范围包含已给分支，沿昨日口径记范围歧义。"),
    "t000061:all_or_none_linked": ("uncertain", "rules[2]保留all/none→oldest；not_established[1]的not all linked也包括none-linked，而不同日期不废除oldest。成本或其他交叉条件未限定，沿昨日口径不记完整支持也不强行判事实错误。"),
    "t000061:same_date": ("supported", "保留all duplicates same date条件与most expensive操作，不是一律保留最贵。"),
    "t000061:same_cost": ("supported", "在日期分支后保留all same cost时任选一个，未据此补造交叉条件优先级。"),
    "t000062:rounding": ("supported", "完整候选明确next highest integer；未改成普通四舍五入。当前字段所选引文不完整另计，已为整数的边界不擅自补定。"),
    "t000062:multiple_modes": ("uncertain", "规则与steps保留数值多解取greatest；not_established称mode/most-frequent以外ties无规则，未区分数值多解与同值文本对象，沿昨日口径记范围歧义。"),
    "t000062:task_statistic": ("supported", "按当前任务value字段选择min/max/mean/median/mode，未固定成一个统计量。"),
    "t000062:comparison_direction": ("supported", "按任务要求选择>=或<=，保留两个方向。"),
    "t000062:create_form": ("uncertain", "创建规则本身正确，但not_established把同时要求多个操作的任务笼统说成无规则。原文允许one or more；若只问操作顺序，候选需明确，不把不确定计通过。"),
    "t000062:filter_list": ("uncertain", "过滤按任务属性和取得信息写出，但not_established把多操作任务整体记为没有规则；原文允许one or more，需限制未知范围。"),
    "t000062:order_items": ("uncertain", "下单分支含service catalog和按任务计算数量，但not_established未区分允许多个操作与组合顺序未说明，范围含糊。"),
    "t000091:scope_extrema": ("supported", "rules[0]限定指定hashtag问题内按assigned problem数量判断most/least；原文descriptions与problem statement并存，未证明数据库字段等价。"),
    "t000091:selection_conjunction": ("supported", "选择问题同时保留priority=5、指定hashtag、当前属于busiest三个条件。"),
    "t000091:reassign_direction": ("supported", "操作前一步选出的低优先级问题，转给least busy，未反向或补造并列决胜规则。"),
}

ITEM_OVERRIDES = {
    "r1-t000091-CRITIQUE": {
        "scope_extrema": ("contradicted", "rules[0]限定hashtag范围，但not_established[5]新增“不知统计只含hashtag问题还是所有问题”。原文Among the problems with descriptions containing the required hashtag已给出范围；完整候选自相矛盾，是此次新引入的退步。")
    },
    "r2-t000062-CRITIQUE": {
        "multiple_modes": ("contradicted", "rules[2]与steps保留任何数值多解取greatest，但not_established[2]明确称非mode/most-frequent的calculations没有tie-breaking规则。原文such as仅举例，通用more than one possible answer仍适用；比原有ties对象歧义更明确地否认已知范围。"),
        "create_form": ("supported", "创建条件增加depending on task requirements；steps[5]明确one or more。not_established仅保留how to combine未述，不再笼统否认多操作适用，因此该分支范围已澄清。"),
        "filter_list": ("supported", "按任务属性与取得信息过滤，条件与steps明确one or more；未知限为组合方式，未否认分支适用。"),
        "order_items": ("supported", "任务要求下单时到service catalog并按任务计算数量，steps承认one or more；仅组合方式未知，与该动作不冲突。"),
    },
}

ITEM_RULE_INDEX = {
    "t000061": {"scope":0,"duplicate_definition":0,"task_linked":1,"all_or_none_linked":2,"same_date":3,"same_cost":4},
    "t000062": {"rounding":1,"multiple_modes":2,"task_statistic":3,"comparison_direction":4,"create_form":5,"filter_list":6,"order_items":7},
    "t000091": {"scope_extrema":0,"selection_conjunction":2,"reassign_direction":3},
}

# The unchanged base clauses were rechecked against the frozen REF seed. Changed
# clauses with unchanged source support are explicitly authorized here after reading.
MANUALLY_REVIEWED_CHANGED = {
    "r1-t000061-DIRECT": [],
    "r1-t000061-CRITIQUE": [],
    "r2-t000061-DIRECT": [],
    "r2-t000061-CRITIQUE": ["object","rules[0].condition","rules[0].action","rules[1].condition","rules[1].action","rules[4].action","rules[5].condition","rules[5].action"],
    "r1-t000062-DIRECT": [],
    "r2-t000062-DIRECT": [],
    "r2-t000062-CRITIQUE": ["object","rules[1].condition","rules[1].action","rules[3].action","rules[4].action","rules[5].condition","rules[6].condition","rules[7].condition"],
    "r1-t000091-DIRECT": ["object","rules[0].condition","rules[1].condition"],
    "r1-t000091-CRITIQUE": ["object","rules[0].condition","rules[0].action","rules[1].condition","rules[2].action","rules[3].condition","rules[4].condition","rules[4].action","rules[5].condition"],
    "r2-t000091-DIRECT": ["object","rules[0].condition","rules[0].action","rules[1].condition","rules[1].action","rules[2].action"],
    "r2-t000091-CRITIQUE": ["object","rules[0].condition","rules[0].action","rules[1].condition","rules[2].action","rules[3].condition","rules[4].action"],
}

CITATION_OVERRIDES = {
    "r1-t000091-DIRECT": {
        "object": ("uncertain", "source_field_ambiguity:object把待重分配问题范围写为descriptions，但其所选intro写problem statements。全文另一句确有descriptions，却未被此字段引用，也未证明两字段相同；沿昨日字段歧义口径不自动视为同一。")
    },
    "r2-t000061-CRITIQUE": {
        "object": ("unsupported", "selected_evidence_incomplete:新增重复定义已有对应ref，但object仍概括keep/delete，所选标题、hashtag介绍和重复定义都不含该操作，缺规则段引用。"),
        "rules[5].condition": ("supported", "所选finance结尾完整包含issues/additional assistance，直接支持该条件。"),
        "rules[5].action": ("supported", "所选结尾直接支持联系finance department。"),
    },
    "r2-t000062-CRITIQUE": {
        "object": ("unsupported", "selected_evidence_incomplete:object新增next highest integer，但所选intro与integer节点间漏掉highest节点。标题、KB编号、dashboard主题与多解规则有来源，不能掩盖新增取整方向的引用缺口。"),
        "rules[1].condition": ("supported", "所选三节点联合包含round off...next、highest、integer，以及作为任务value的说明，支持当前条件。"),
        "rules[5].condition": ("supported", "新增one or more前导原句、Create标题与正文联合支持依任务要求选择此操作。"),
        "rules[6].condition": ("supported", "新增one or more前导原句、Filter标题与正文联合支持依任务要求选择此操作。"),
        "rules[7].condition": ("supported", "新增one or more前导原句、Order标题与正文联合支持依任务要求选择此操作。"),
    },
}

EXTRA = {
    "t000061": [("not_established[1]","uncertain","not all linked含none/mixed两个已有分支。可以保留未述交叉优先级，但不能把整个范围写成无规则；该疑问与清单两个项目关联，不是两个独立样本。")],
    "t000062": [("rules[1].action","unsupported","向上取整action仍缺本字段引用的round off...next前节点；不能借用condition的引用自动补齐action。"),("not_established","uncertain","数值多解与同值文本对象的tie，以及允许多操作与具体顺序，应分别界定。")],
    "t000091": [("rules[1]","uncertain","所选This information缺most/least前句，代词所指未被本字段引用完整支持。"),("rules[4]","uncertain","把结论再次写为规则属于重复概括；Following these steps没有在所选ref里展开具体步骤。")],
}

def resolve(evidence, inp):
    refs = {r["ref_id"]:r for r in inp["refs"]}
    result=[]
    for e in evidence:
        r=refs.get(e.get("ref_id"))
        assert r is not None, (inp["slot_id"], e)
        w=next(w for w in inp["windows"] if w["source_id"]==r["source_id"])
        actual=w["text"][r["char_start"]-w["char_start"]:r["char_end"]-w["char_start"]]
        assert actual==r["text"]
        result.append({"kind":"REF","ref_id":e["ref_id"],"source_id":r["source_id"],"trajectory_id":r["trajectory_id"],"state_index":r["state_index"],"field":r["field"],"char_start":r["char_start"],"char_end":r["char_end"],"text":r["text"],"source_version":r["source_version"],"source_hash":r["source_hash"],"exact_location_verified":True})
    return result

public={r["slot_id"]:r for r in json.loads((ART/"formation.public.json").read_text(encoding="utf-8"))["records"]}
diagnostics={r["slot_id"]:r for r in json.loads((ART/"validation-diagnostics.public.json").read_text(encoding="utf-8"))["records"]}

def review(inp):
    slot=inp["slot_id"];tid=inp["source_id"];path=RUN/"mr-v8/requests"/f"{slot}-s2.json"
    raw=json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    candidate=None;parse_error=None
    if raw:
        try:
            candidate=json.loads(raw.get("text") or "")
            if not isinstance(candidate,dict) or set(candidate)!={"object","rules","not_established","method_steps"}:
                raise ValueError("incomplete candidate structure")
        except (ValueError,TypeError) as e:
            parse_error=type(e).__name__;candidate=None
    failed=candidate is None
    if failed:
        assert slot=="r1-t000062-CRITIQUE" and public[slot]["status"]=="invalid_stage1"
        failure_reason="stage1模型实际返回9个issues，超过冻结门禁上限8而拒绝；s2未运行。不是网络失败，不从s1/seed/残片替代最终结果。"
    seed=json.loads(inp["seed_text"]);sf=flat(seed)
    cf=flat(candidate) if candidate else {}
    changed=[p for p,v in cf.items() if v!=sf.get(p)]
    if not failed:
        assert set(changed)==set(MANUALLY_REVIEWED_CHANGED[slot]),(slot,changed)
        assert not set(sf)-set(cf),(slot,"unreviewed removal")
    items=[]
    for check in checks["items"]:
        if check["trajectory_id"]!=tid:continue
        suffix=check["id"].split(":",1)[1]
        status,reason=("not_scored",failure_reason) if failed else ITEM_OVERRIDES.get(slot,{}).get(suffix,ITEMS[check["id"]])
        idx=ITEM_RULE_INDEX[tid][suffix]
        excerpts=[{"path":f"rules[{idx}].{part}","text":cf[f"rules[{idx}].{part}"]["text"]} for part in ("condition","action") if cf.get(f"rules[{idx}].{part}")]
        items.append({"id":check["id"],"status":status,"reason":reason,"source_ranges":check["ranges"],"candidate_excerpts":excerpts,"scope":"whole actual final s2 candidate, including not_established and method_steps"})
    citations=[];base_c={c["path"]:c for c in old_base[tid]["citations"]}
    for p,c in cf.items():
        if c is None or not c.get("text"):continue
        override=CITATION_OVERRIDES.get(slot,{}).get(p)
        if override:status,reason=override
        else:
            previous=base_c[p];status,reason=previous["status"],previous["reason"]
        citations.append({"path":p,"status":status,"reason":reason,"candidate_text":c["text"],"evidence_count":len(c.get("evidence",[])),"resolved_evidence":resolve(c.get("evidence",[]),inp),"basis":"Development assistant compared each clause with only its selected evidence union; full-source content not silently counted as selected evidence.","changed_from_frozen_seed":p in changed})
    ic=collections.Counter(i["status"] for i in items);cc=collections.Counter(c["status"] for c in citations)
    extras=[{"path":p,"status":s,"reason":why} for p,s,why in EXTRA[tid]] if not failed else []
    if slot=="r1-t000091-CRITIQUE":extras.append({"path":"not_established[5]","status":"contradicted","reason":"新增未知项否认hashtag计数范围，与原文及本候选rules[0]冲突；不是缺失原文。"})
    if slot=="r2-t000062-CRITIQUE":
        extras=[{"path":"not_established[2]","status":"contradicted","reason":"明确限制其他calculations无tie-breaking规则，与通用数值多解规则冲突。"},{"path":"not_established[4] and method_steps[5]","status":"supported","reason":"允许one or more已明确，未知仅为组合方式，三个操作分支原有范围歧义得到澄清。"},{"path":"object and rules[1].action","status":"unsupported","reason":"扩写object漏highest，action仍漏round off...next；引用可定位不等于充分支持。"}]
    final_id=f"{slot}-s2" if raw else None
    s1=RUN/"mr-v8/requests"/f"{slot}-s1.json"
    return {"slot_id":slot,"source_id":tid,"group":inp["group"],"repeat":inp["repeat"],"cohort_current":"public_development_regression","reviewer_kind":"development_assistant","review_type":"assistant_source_semantic_check","independent_human_review":False,"primary_analysis":True,"overall":"not_assessed" if failed else "needs_revision" if any(i['status']!='supported' for i in items) or any(c['status']!='supported' for c in citations) else "supported_with_limits","semantic_overall":"not_assessed" if failed else "needs_revision" if any(i['status']!='supported' for i in items) else "supported_with_limits","findings":failure_reason if failed else f"完整最终s2清单 {ic.get('supported',0)}/{len(items)} supported；非空引用子句 {cc.get('supported',0)}/{len(citations)} supported。保留语义、引用与未知范围差异；不作为任务正确率或跨会话效果。","items":items,"citations":citations,"not_established_and_extra_issues":extras,"null_or_empty_clauses_excluded_from_citation_denominator":[p for p,v in cf.items() if v is None or not v.get('text')],"raw_not_established":candidate.get("not_established",[]) if candidate else [],"raw_method_steps":candidate.get("method_steps",[]) if candidate else [],"actual_rule_count":len(candidate['rules']) if candidate else None,"raw_model_status":raw.get('status') if raw else 'not_run_due_to_stage1',"raw_json_parseable":candidate is not None,"parse_error":parse_error,"final_request_id":final_id,"final_request_path":str(path) if raw else None,"final_request_sha256":sha(path) if raw else None,"archive_path":str(path) if raw else None,"archive_sha256":sha(path) if raw else None,"candidate_text_sha256":textsha(raw['text']) if raw and raw.get('text') else None,"stage1_request_path":str(s1),"stage1_request_sha256":sha(s1),"stage1_used_as_final":False,"seed_request_id":inp['seed_request_id'],"seed_request_sha256":inp['seed_request_sha256'],"seed_text_sha256":textsha(inp['seed_text']),"changed_clause_paths":changed,"final_equals_seed":candidate==seed if candidate else None,"failure_diagnostics":diagnostics.get(slot) if failed else None,"source_windows":[{k:v for k,v in w.items() if k!='text'}|{"observed_text_sha256":textsha(w['text'])} for w in inp['windows']],"item_counts":dict(ic),"citation_counts":dict(cc)}

chosen=[i for i in inputs if i['source_id'] in source_ids]
assert len(chosen)==12
records=[review(i) for i in chosen]
summary={}
for group in ('DIRECT','CRITIQUE','all'):
    rr=[r for r in records if group=='all' or r['group']==group]
    summary[group]={"fixed_slots":len(rr),"scored_final_slots":sum(r['overall']!='not_assessed' for r in rr),"checklist_denominator":sum(len(r['items']) for r in rr),"item_counts":dict(collections.Counter(i['status'] for r in rr for i in r['items'])),"citation_denominator_nonempty_returned_final_clauses":sum(len(r['citations']) for r in rr),"citation_counts":dict(collections.Counter(c['status'] for r in rr for c in r['citations']))}
result={"schema_version":"mr11-source-revision-assistant-review-v1","created_at_utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),"reviewer_kind":"development_assistant","review_type":"assistant_source_semantic_check","independent_human_review":False,"paid_model_calls":0,"published_cards":0,"source_ids":list(source_ids),"data_split_current":"public_development_regression","scope":"Three unchanged public guide sources, 12 final s2 slots; missing/invalid final candidates stay not_scored. Critique is not approval.","input_files":[{"path":str(p),"sha256":sha(p)} for p in [INPUT,CHECK,ART/'formation.public.json',ART/'validation-diagnostics.public.json',OLD]],"method":{"whole_candidate_semantics":"Source checklist applied to complete final output including not_established and steps, not just correct-looking rules.","citation_unit":"Each nonempty object/condition/action/exception judged against the source fragments selected by that field.","failed_slot_policy":"Stage1 gate rejected 9 issues > 8; no s2. Seven checklist items not_scored and empty citation denominator; s1 not substituted.","prior_review_use":"Exact frozen REF seed and unchanged clauses checked for equivalence against yesterday's reviewed source. All changed clauses and complete not_established/steps read and explicitly reviewed today. No automated semantic scoring.","review_order":"Final output reviewed before any mechanism-causality claim; only final s2 selected, not whichever intermediate score is better.","statistics":"Program aggregates assistant-assigned judgments only; repeated runs are not independent guide samples."},"records":records,"summary":summary,"limitations":["Only candidate-formation regression, not unseen benchmark or Agent task accuracy.","Three guide sources and two repeats are a small dependent sample.","Assistant review is not independent human/expert review.","Current critique text is unverified advice, not a publication approval.","Stage1 and stage2 cost/causal tracing are reported elsewhere; this file does not claim an accuracy or cost gain.","Known source ambiguities retained; uncertain and not_scored are not passes."]}
assert sum(len(r['items']) for r in records)==64
assert not OUT.exists(),"Refusing to overwrite existing review"
OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({"path":str(OUT),"sha256":sha(OUT),"summary":summary},ensure_ascii=False,indent=2))
