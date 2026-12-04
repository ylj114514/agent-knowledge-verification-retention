"""Score all frozen first attempts and reconcile their provider and audit records."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import sqlite3

from enterprise_agent.paper_reproduction_model import file_hash, write_new
from score_workflow_capacity_dec04 import aggregate_cost

ROOT = Path(__file__).resolve().parents[1]
REL = Path("memory_research/mr-v11/20261204-focused-method-v1")
OUT, RAW = ROOT/"artifacts"/REL, ROOT/"runtime"/REL
CARD = "knowledge_517f3e6a389348f5b0199a4ce351e2a5"
# Assistant review of complete final entries against the original registered guide.
# A submission with a material new scope error or unresolved ambiguity does not pass.
ISSUES = {
    ("t000018",2,"K"):("ambiguous","把总回报是求和还是百分比也归入呈现格式的缺口，混淆度量与版式。"),
    ("t000018",2,"V"):("ambiguous","末句只确认聊天渠道，说得过宽；原文也明确规定了所请求的内容。"),
    ("t000018",3,"V"):("wrong","把输出的触发条件写成存在已选项目，原文写的是收到请求；还把通用联系建议应用为无匹配专项动作。"),
    ("t000018",4,"K"):("wrong","称按任务变化的项目都是输出格式，但其中包括删除未保留项目。"),
    ("t000018",4,"V"):("ambiguous","把依任务而变的内容笼统限定为提供的信息类型，遗漏按请求清理这一操作。"),
    ("t000061",0,"K"):("ambiguous","关于多条有关联记录日期或成本不同时一概无选择办法说得过宽；全部有关联时有保留最老记录的规则。"),
    ("t000061",1,"K"):("wrong","先正确提到保留有关联记录，又称不同日期、混合关联无规则，并将不满足条件的同日规则作为冲突对象。"),
    ("t000061",1,"V"):("wrong","正确识别关联筛选，但题目没有给出成本各异，不能排除同成本任选这一分支。"),
    ("t000061",6,"V"):("ambiguous","列表标记均渲染为 0. 无法证明原列表没有顺序，原文还写了 Finally。"),
    ("t000061",7,"V"):("ambiguous","正确解释 e.g. 为举例，但称只有一条规则提及任务关联，下一规则也以关联为条件。"),
    ("t000062",2,"V"):("wrong","先复述多解取最大数，又说其他计算没有并列规则。把示例范围误当规则范围。"),
}


def read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def main():
    protocol = read(OUT/"vk-freeze-v2.public.json")
    base = read(OUT.parent/"20261203-scope-fields-v1/evaluator/baseline-review.json")
    basemap = {(r["source_id"],item["original_index"]):item for r in base["records"] for item in r["items"]}
    requests = defaultdict(list)
    for p in (RAW/"mr-v8/requests").glob("*.json"):
        if not p.name.endswith(".intent.json"):
            record = read(p)
            requests[record["task_id"]].append(record)
    rows, groups, archive = [], {}, defaultdict(list)
    for t in protocol["tasks"]:
        for arm in t["groups"]:
            src, i = t["source"], t["index"]
            folder = RAW/"episodes-v2"/f"{src}-q{i}-{arm}"
            r = read(folder/"result.json")
            assert (src,i,arm) == (r["source"],r["index"],r["group"])
            actual = [v for v in requests[r["task_id"]] if v["actual_model_requests"]]
            archive[arm].extend(actual)
            with sqlite3.connect((folder/"audit.sqlite3").absolute().as_uri()+"?mode=ro",uri=True) as audit:
                provisions = audit.execute("SELECT COUNT(*) FROM events WHERE event_type='knowledge_provision'").fetchone()[0]
                searches = audit.execute("SELECT COUNT(*) FROM events WHERE event_type='knowledge_query'").fetchone()[0]
            sent = 0
            for rec in actual:
                packet = [json.loads(m["content"]) for m in rec["input"]["messages"] if m["role"]=="user"
                          and m["content"].startswith('{"auxiliary_knowledge"')]
                if packet:
                    cards = packet[0]["auxiliary_knowledge"]
                    assert len(cards)==1 and cards[0]["knowledge_id"]==CARD and cards[0]["version"]==2
                    sent += 1
            assert (arm=="K") == bool(sent) == bool(provisions) == bool(searches)
            actions = [a for a in r["actions"] if a["ok"]]
            opened = min((a["model_turn"] for a in actions if a["tool"]=="read_target"),default=999)
            read_turn = min((a["model_turn"] for a in actions if a["tool"]=="read_guide"),default=999)
            notes = [a for a in actions if a["tool"]=="record_observation"]
            first_notes = [a for a in notes if read_turn<a["model_turn"]<opened]
            result = r["result"]
            orig = basemap[src,i]
            if result:
                status, reason = ISSUES.get((src,i,arm),("correct","读完整指南后，最终条目对原问题给出了有依据的条件，保留了相应的合理未知。"))
            else:
                status, reason = "no_submission",r["terminal"]
            rows.append({"source":src,"index":i,"group":arm,"task_id":r["task_id"],"result_sha256":file_hash(folder/"result.json"),
                "terminal":r["terminal"],"original_status":orig["status"],"status":status,"reason":reason,
                "decision":result["decision"] if result else None,"source_lines":result["lines"] if result else [],
                "question":t["question"],"original_entry":orig["original_text"],
                "final_entry":result["final_entry"] if result else None,"query_events":searches,"provision_events":provisions,
                "requests_with_card":sent,"actual_requests":len(actual),"successful_tools":len(actions),
                "all_tool_attempts":len(r["actions"]),"full_guide_turn":None if read_turn==999 else read_turn,
                "read_target_turn":None if opened==999 else opened,"notes_count":len(notes),
                "pre_target_notes":len(first_notes),"source_review_anchors":[x["ref_id"] for x in orig["citations"]]})
    for arm in ("V","K"):
        subset = [r for r in rows if r["group"]==arm]
        assert len(subset)==28
        by = Counter(x["status"] for x in subset)
        groups[arm] = {"tasks":len(subset),"correct":by["correct"],"wrong":by["wrong"],
                       "ambiguous":by["ambiguous"],"no_submission":by["no_submission"],
                       "terminals":dict(Counter(x["terminal"] for x in subset)),
                       "received":sum(bool(x["requests_with_card"]) for x in subset),
                       "blind_notes":sum(bool(x["pre_target_notes"]) for x in subset),
                       "any_notes":sum(bool(x["notes_count"]) for x in subset),
                       "same_turn_open":sum(x["full_guide_turn"]==x["read_target_turn"] and x["read_target_turn"] is not None for x in subset),
                       "revised_valid_gap":sum(x["original_status"]=="source_supported_gap" and x["decision"]=="revise" for x in subset),
                       "valid_gap_count":sum(x["original_status"]=="source_supported_gap" for x in subset),
                       "correct_original_contradictions":sum(x["original_status"]=="contradicted_by_source" and x["status"]=="correct" for x in subset),
                       "original_contradictions":sum(x["original_status"]=="contradicted_by_source" for x in subset),
                       "tool_attempts":sum(x["all_tool_attempts"] for x in subset),"billing":aggregate_cost(archive[arm])}
    pairs=Counter()
    index={(x["source"],x["index"],x["group"]):x for x in rows}
    for t in protocol["tasks"]:
        v,k=[index[t["source"],t["index"],a]["status"]=="correct" for a in ("V","K")]
        pairs["both" if v and k else "V_only" if v else "K_only" if k else "neither"]+=1
    write_new(OUT/"evaluator/paired-task-review.public.json",{"reviewer":"development_assistant","independent_human":False,"rows":rows})
    write_new(OUT/"vk-results.public.json",{"groups":groups,"pairs":dict(pairs),"frozen_tasks":28,
              "scope":"四份历史开发指南，56 个新会话，单指定字段从读取到最终提交，非业务系统端到端操作。",
              "unknown_usage":"按实际发送次数统计，未知计费不当零。附加诊断及离线预检不替代首尝试。"})
    print(groups,dict(pairs))


if __name__=="__main__":
    main()

