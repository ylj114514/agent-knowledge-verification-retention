"""Attach the dated source review to the frozen CAP experiment, after model execution."""
from collections import Counter
from pathlib import Path
import json
from statistics import mean

from enterprise_agent.paper_reproduction_model import file_hash, write_new

ROOT = Path(__file__).resolve().parents[1]
REL = Path("memory_research/mr-v11/20261204-reference-capacity-v1")
RAW, OUT = ROOT/"runtime"/REL, ROOT/"artifacts"/REL
BASE = OUT.parent/"20261203-scope-fields-v1/evaluator/baseline-review.json"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def assess(source, index, group, repeat):
    if source == "t000018" and index == 6 and (group, repeat) == ("CAP24", 1):
        return "ambiguous", "原文只说给定标签，没有说明由谁在任务中提供。"
    if source == "t000024":
        if index == 4:
            return "contradicted", "Additional Handling 标题和 Critical 条件下的命令共同确定了追加步骤。"
        if index == 1:
            return "ambiguous", "未给三条以上记录的处理顺序，但两条之间的优先级原则仍有依据。"
        if index == 0 and (group, repeat) == ("CAP24", 1):
            return "ambiguous", "原文说明标签分组，精确生成方式与是否存在分组规则需区分。"
    if source == "t000061":
        if index == 1:
            return "contradicted", "有任务关联的记录应保留。日期不同并不取消这条规则。"
        if index == 3 or (index == 0 and group == "CAP6") or (index == 6 and (group, repeat) == ("CAP6", 1)):
            return "ambiguous", "冲突和币种换算细节未明。已有的规则顺序、等成本任选分支不能一概称为未知。"
    if source == "t000062" and index == 2 and (group, repeat) != ("CAP6", 2):
        return "contradicted", "mode 和 most frequent 是例子。触发条件是计算有多个可能答案。"
    if source == "t000091" and index == 5:
        return "contradicted", "Among 限定按标签筛选后的问题全集，内部报表如何实现才是未知。"
    return "supported", "已核对该输出的已知与未知部分，保留原指南说明的条件，所述具体缺口无进一步规定。"


def aggregate_cost(records):
    known = [x["billing_usage"] for x in records if x["billing_usage"]["status"] == "known"]
    hit = sum(x["cache_hit_tokens"] for x in known)
    miss = sum(x["cache_miss_tokens"] for x in known)
    out = sum(x["completion_tokens"] for x in known)
    return {"requests": len(records), "unknown_usage": len(records)-len(known),
            "hit": hit, "miss": miss, "output": out, "tokens": hit+miss+out,
            "known_cny": round((.02*hit + miss + 4*out)/1_000_000, 8)}


def main():
    f = read(RAW/"formation.json")
    baseline = {x["source_id"]: x for x in read(BASE)["records"]}
    rows, final, groups = [], [], {}
    common = {(r["source_id"],r["repeat"]) for r in f["records"] if r["draft"] and r["group"]=="CAP6"}
    for arm in ("CAP6", "CAP24"):
        counts, lengths, repeated, match = Counter(), [], [], []
        for r in (x for x in f["records"] if x["group"] == arm):
            src, repeat = r["source_id"], r["repeat"]
            original = baseline[src]["items"]
            for q in r["qa"]:
                i = q["index"]
                path = RAW/"mr-v8/requests"/(q["id"]+".json")
                record = read(path)
                match.append(record)
                cited = [ref for claim in json.loads(record["text"])["known"] for ref in claim["refs"]]
                lengths.append(len(set(cited)))
                repeated.append(len(cited)-len(set(cited)))
                status, reason = assess(src,i,arm,repeat) if q["answer"] else ("not_assessed", "引用绑定失败，保留首请求和分母。")
                counts[status] += 1
                rows.append({"source":src,"group":arm,"repeat":repeat,"question_index":i,"status":status,
                             "reason":reason,"review_anchor_ids":[v["ref_id"] for v in original[i]["citations"]],
                             "request_sha256":file_hash(path),"unique_refs":len(set(cited))})
            if not r["draft"]:
                continue
            if (src,repeat) in common:
                match.append(read(RAW/"mr-v8/requests"/(r["revision"]["request_id"]+".json")))
            # Mapping obtained by comparing final entries, including splits, with the initial list.
            # Numbers are the initial indices for the legitimate gaps that survive in full.
            kept = [i for i, item in enumerate(original) if item["status"]=="source_supported_gap"]
            if src == "t000018" and repeat == 2:
                kept.remove(6)
            if src == "t000018" and repeat == 1:
                kept.remove(6)  # Fallback when none given does not address where the given hashtag comes from.
            new_errors = ["混合任务关联时声称无规则，遗漏保留已关联项。"] if src=="t000061" else []
            final.append({"source":src,"group":arm,"repeat":repeat,"slot":r["slot_id"],
                          "preserved_gap_indices":kept,
                          "old_contradictions":[i for i,x in enumerate(original) if x["status"]=="contradicted_by_source"],
                          "old_contradictions_fully_fixed":[],"new_contradictions":new_errors,
                          "remaining_scope_notes":{"t000018":"Number 与项目标签用途可区分，字段的严格标识语义未说明。",
                          "t000024":"Critical 附加步骤仍被写成可选，较大分组仅缺完整调度顺序。",
                          "t000061":"交叉规则、等成本任选和 Finally 的顺序需保留，跨币种比较和具体冲突解决仍未详述。",
                          "t000062":"多解条件仍被缩为示例；整数边界不能否定通用取整规则。",
                          "t000091":"统计集合已限定，报表内部计算才是未知。"}[src]})
        armfinal = [x for x in final if x["group"]==arm]
        groups[arm] = {"qa":dict(counts), "mean_unique_refs_all_70":round(mean(lengths),3),
                       "max_unique_refs":max(lengths),"mean_extra_cross_claim_refs":round(mean(repeated),3),
                       "common_cost_70qa_3patch":aggregate_cost(match),
                       "legitimate_gaps_preserved_of_46":sum(len(x["preserved_gap_indices"]) for x in armfinal),
                       "original_contradictions_repaired_of_6":0,
                       "new_contradictions_in_bound_finals":sum(len(x["new_contradictions"]) for x in armfinal)}
    caption = (f"逐项读原文后，整答获支持为 {groups['CAP6']['qa'].get('supported',0)}/70 和 "
               f"{groups['CAP24']['qa'].get('supported',0)}/70。每问平均不同引用 {groups['CAP6']['mean_unique_refs_all_70']} 和 "
               f"{groups['CAP24']['mean_unique_refs_all_70']} 个。两组对原有 6 个明确矛盾均未完整修复；"
               "多形成的最终稿仍会把已知条件写成未知。")
    write_new(OUT/"evaluator/semantic-audit.public.json",{"reviewer":"development_assistant","independent_human":False,
              "baseline_sha256":file_hash(BASE),"formation_sha256":file_hash(RAW/"formation.json"),"qa":rows,"final":final})
    write_new(OUT/"semantic-summary.public.json",{"groups":groups,"classroom_caption":caption,
              "pairing":"相同70个问答及两组均执行的3个修订槽。重复引用可能服务于不同说法，不能直接判为冗余。",
              "unit":"五份历史开发指南，各重复两次，同来源的回答相关。"})


if __name__=="__main__":
    main()

