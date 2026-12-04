"""Rebuild the dated ALCE-inspired review from claim text and its exact cited source excerpts."""
import hashlib
import json
from pathlib import Path

from enterprise_agent.paper_reproduction_model import file_hash, write_new

ROOT = Path(__file__).resolve().parents[1]
REL = Path("memory_research/mr-v11/20261204-reference-capacity-v1")
# Each observed reference position is judged after reading the cited passages.
# "single" fully supports this claim alone. "needed" supplies a missing clause.
# "extra" neither suffices alone nor removes support when left out.
ASSESSMENTS = {
    "t000018": (["extra","single"], ["needed","needed"]),
    "t000024": (["needed","needed"], ["needed","needed"]),
    "t000061": (["single"], ["single","extra"]),
    "t000062": (["single"], ["single","extra"]),
    "t000091": (["single","extra"], ["single","extra"]),
}
NOTES = {
    "t000018":"CAP6 第二段已给目标、预算及字段；CAP24 声明还包含项目标签，须合看两段。",
    "t000024":"组归属及 required hashtag 的操作范围来自不同句子。",
    "t000061":"保留有关联记录的句子已充分。列表序号本身不会支持动作。",
    "t000062":"含标签的句子已经给出导航和筛选；另一句只是菜单入口。",
    "t000091":"Among 句已给集合和最多、最少。目的简介没有给出这两个比较。",
}


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def main():
    raw = ROOT/"runtime"/REL
    public = ROOT/"artifacts"/REL
    seeds = read(raw/"formation-inputs.json")["seeds"]
    records, summary = [], {}
    for group_index, group in enumerate(("CAP6","CAP24")):
        useful = total = 0
        scores = []
        for seed in seeds:
            path = raw/"mr-v8/requests"/("qa-"+seed["seed_id"]+"-r1-"+group+"-q0.json")
            claim = json.loads(read(path)["text"])["known"][0]
            source = seed["source_id"]
            refs = {r["ref_id"]:r for r in seed["refs"]}
            checks = []
            for addr, verdict in zip(claim["refs"], ASSESSMENTS[source][group_index], strict=True):
                ref = refs[addr]
                if hashlib.sha256(ref["text"].encode()).hexdigest() != ref["text_sha256"]:
                    raise ValueError("Original passage digest mismatch")
                checks.append({"id":addr, "single_sufficient":verdict=="single",
                               # In these ten audited claims, every individually sufficient passage was unique.
                               "removing_breaks_support":verdict in {"needed","single"},
                               "contribution":verdict, "char_start":ref["char_start"], "char_end":ref["char_end"],
                               "source_version":ref["source_version"],"text_sha256":ref["text_sha256"]})
            useful += sum(c["contribution"]!="extra" for c in checks)
            total += len(checks)
            scores.append(sum(c["contribution"]!="extra" for c in checks)/len(checks))
            records.append({"source":source,"group":group,"request_id":path.stem,"request_sha256":file_hash(path),
                            "known_claim_index":0,"claim_sha256":hashlib.sha256(claim["statement"].encode()).hexdigest(),
                            "jointly_supported":True,"checks":checks,"reason":NOTES[source]})
        summary[group]={"claims":len(scores),"jointly_supported":len(scores),"citations":total,"contributing":useful,
                        "noncontributing":total-useful,"mean_claim_precision":sum(scores)/len(scores)}
    write_new(public/"evaluator/citation-contribution.public.json",{"reviewer":"development_assistant",
        "method":"ALCE §3.3; assistant reading of original passages, no NLI model or official benchmark",
        "selection":"每份指南的第一个问题、第一次重复、第一条已知说法；两组共10条。事后固定位置描述性审计。",
        "summary":summary,"records":records})


if __name__=="__main__":
    main()

