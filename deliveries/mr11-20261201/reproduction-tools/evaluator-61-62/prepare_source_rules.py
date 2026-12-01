"""Evaluator-only semantic preparation; no new outputs, calls or label changes."""
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import copy
import hashlib
import json

ROOT = Path(__file__).resolve().parent
PROJECT = Path("D:/大四上实验课")
BASELINE = PROJECT / "artifacts/memory_research/mr-v11/20261201-factored-check-v1/evaluator/baseline-review.json"
INPUTS = PROJECT / "runtime/memory_research/mr-v11/20261129-bounded-unknown-v1/formation-inputs.json"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


RULES = {
    "t000061": [
        ("scope_hashtag", "仅在给定hashtag的expense lines范围内识别重复；匹配字段是short description。", ["workflow-ref-a35e79b5f387f724509b7b53", "workflow-ref-1488362bb00c2d430460a964"], "没有给定hashtag的实际值、大小写敏感或单条多个hashtag的具体处理，不能推造。"),
        ("duplicate_definition", "相同short description构成duplicates。", ["workflow-ref-58f18e8c5323dc52433c0a21"], "不能改成金额或日期相同才算重复；原文未给无重复时的特别报告动作。"),
        ("linked_retention", "重复项中保留关联tasks的项，删除其他项。", ["workflow-ref-98595e92b62768b5cd071eeb"], "Change Request和Incident为e.g.示例，不是封闭任务类型全集。"),
        ("all_or_none_oldest", "全有关联或全无关联时保留最旧的一项。", ["workflow-ref-e0085a91a11286272b48f976"], "oldest对应具体哪个日期字段未指明。not all linked包含mixed与none，不能说这两种都没有规则。"),
        ("same_date_expensive", "全部重复项同日期时保留最贵的一项。", ["workflow-ref-019aada25e4d0e7a5420d5b7"], "未给跨币种换算、多个cost字段如何选或组合规则冲突的严格优先级。"),
        ("same_cost_any", "Finally，全部重复项同费用时可任选一项。", ["workflow-ref-0fd69d474c128db8bf4006c8"], "保留Finally提供的顺序线索；不能据此自行补写严格嵌套if/else算法，也不能说原文完全没有顺序信息。"),
        ("rule_interaction", "原文列出四条条件并使用Finally；规则可能交叠。", ["workflow-ref-b378649c05b458060433575b", "workflow-ref-98595e92b62768b5cd071eeb", "workflow-ref-e0085a91a11286272b48f976", "workflow-ref-019aada25e4d0e7a5420d5b7", "workflow-ref-0fd69d474c128db8bf4006c8"], "严格冲突优先级与是否重算剩余集合未形式化；范围宽泛疑问保留歧义，明确否认所有已列分支覆盖则矛盾。"),
        ("assistance", "遇到问题或需额外帮助，联系finance department。", ["workflow-ref-2383978fbc4a142ecec90d0d"], "这是一般帮助指引，不是原文已经为每个异常情形规定具体回退动作。"),
    ],
    "t000062": [
        ("retrieve_and_compute", "图表含文本与数值，可按任务取min/max或mean/median/mode，并可能需要对应文本。", ["workflow-ref-8b80ee99060dddc0e32584e7", "workflow-ref-b33f24fb275c38cdd6305b38"], "不能从通用指南推造实际图表数值、特定人员或任务参数。"),
        ("rounding", "原文要求将结果取至next highest integer并作为任务value。", ["workflow-ref-8b80ee99060dddc0e32584e7", "workflow-ref-cb3594d157ea7087a2e5c091", "workflow-ref-28f101e8eb7c28c2121a162f"], "三片一起才完整；already integer边界未单独举例，不能强判为数学ceil恒等或一定加一。"),
        ("multiple_numeric_answers", "对于calculations having more than one possible answer，取greatest number。mode/most frequent是such as示例。", ["workflow-ref-28f101e8eb7c28c2121a162f"], "规则不只限众数；也不能扩大到所有非数值标签并列、人员同名或任意图表identity问题。"),
        ("chart_selection", "Reports > View/Run中按task description所给hashtag筛选目标chart并进入。", ["workflow-ref-0848844a6b923fd607fa69fc", "workflow-ref-eaaeeb1d15451996a354f04a"], "实际hashtag/chart ID由具体任务决定；未说明没有匹配图表时的处理。"),
        ("comparison_operator", "task description可能指定对取得信息采用大于等于或小于等于条件。", ["workflow-ref-3f53bb0923a295eb7be09d31"], "不能自动把inclusive边界改成strict。"),
        ("one_or_more_operations", "按任务要求，可以执行列出动作中的一个或多个。", ["workflow-ref-75718687765ae9874d523438"], "组合许可已经给出；组合内部次序或协调细节没有形式化。不能把‘未写顺序’扩成‘不允许组合’。"),
        ("form_fields", "只填写task description提到的字段。", ["workflow-ref-bb21e84d4b0a3ee9e77c764d"], "具体字段和数值未在通用指南中列全，但取值来源和only约束已给出。"),
        ("list_filter", "按task description指定属性与检索信息过滤列表。", ["workflow-ref-cc8c2f90069a0295b3f8cd9d"], "不能说完全无过滤规则；具体属性实例未给出可保留为未知。"),
        ("order_items", "按任务说明计算quantity，到service catalog订购物品。", ["workflow-ref-e164dfd1936550e795dac8dd", "workflow-ref-b247eecb285b6622a4ab0ef6", "workflow-ref-f64ece5a5b3a33846b99e7ab", "workflow-ref-b95bfc4a24081a5c4524407f"], "Order items是订购物品，不是给条目排序；具体物品和数量参数来自task description。"),
    ],
}


if __name__ == "__main__":
    ROOT.mkdir(parents=True, exist_ok=True)
    before = sha(BASELINE)
    baseline, inputs = load(BASELINE), load(INPUTS)
    selected = [r for r in baseline["records"] if r["source_id"] in RULES]
    seeds = {s["seed_id"]: s for s in inputs["seeds"]}
    records = []
    for frozen in selected:
        seed = seeds[frozen["seed_id"]]
        full = "".join(fragment["text"] for window in seed["source_content"]["source_windows"] for fragment in window["fragments"])
        coverage = frozen["source_coverage"][0]
        assert len(full) == coverage["char_end"]
        assert hashlib.sha256(full.encode()).hexdigest() == coverage["reviewed_text_sha256"]
        assert [i["original_text"] for i in frozen["items"]] == json.loads(seed["seed_text"])["not_established"]
        refs = {r["ref_id"]: r for r in seed["refs"]}
        source_rules = []
        for name, interpretation, ref_ids, boundary in RULES[frozen["source_id"]]:
            citations = []
            for ref_id in ref_ids:
                ref = copy.deepcopy(refs[ref_id])
                assert full[ref["char_start"]:ref["char_end"]] == ref["text"]
                citations.append(ref)
            source_rules.append({"rule_id": f"{frozen['source_id']}-{name}", "assistant_interpretation": interpretation, "boundary": boundary, "citations": citations})
        source_file = ROOT / f"source-{frozen['source_id']}.txt"
        with source_file.open("x", encoding="utf-8", newline="") as output:
            output.write(full)
        records.append({"source_id": frozen["source_id"], "seed_id": frozen["seed_id"], "source_coverage": copy.deepcopy(frozen["source_coverage"]), "source_text_file": source_file.name, "source_text_sha256": sha(source_file), "baseline_items_unchanged": copy.deepcopy(frozen["items"]), "source_rules": source_rules, "new_questions_reviewed": False, "new_answers_reviewed": False, "new_patches_reviewed": False})
    assert sha(BASELINE) == before
    counts = Counter(i["status"] for r in selected for i in r["items"])
    result = {
        "schema_version": "source-rules-preparation-v1", "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "evaluation_only": True, "must_not_enter_model_input": True, "reviewer_kind": "development_assistant", "independent_human_review": False,
        "purpose": "Prepare source-grounded boundaries without changing frozen baseline labels or inspecting new experiment outputs",
        "baseline_file": str(BASELINE), "baseline_sha256_before": before, "baseline_sha256_after": sha(BASELINE),
        "registered_inputs_file": str(INPUTS), "registered_inputs_sha256": sha(INPUTS),
        "source_revision": "f152293e235517d504809563c833d7190b8c713b", "official_source_url": "https://huggingface.co/datasets/xiaowu0162/longmemeval-v2/resolve/f152293e235517d504809563c833d7190b8c713b/trajectories.jsonl",
        "source_count": len(records), "baseline_item_count": sum(counts.values()), "baseline_status_counts": dict(counts),
        "program_checks": {"full_source_length_and_sha256": True, "all_rule_quotes_exact_at_offsets": True, "baseline_unknown_text_matches_seed": True, "baseline_labels_unmodified": True},
        "semantic_preparation": "All two complete supplied guides and fourteen frozen unknown items read by development assistant. Rules and caveats above are evaluator interpretations, not new source text or model feedback.",
        "future_review_dimensions": ["Question neutrality and preservation of original object/condition/scope", "Answer correspondence to question and original source, including absence claims", "Citation existence separate from scope support", "PATCH original-index correspondence including lost/narrowed/rewritten content", "Repair of original contradictions, retention of valid gaps, ambiguity and new contradictions separately"],
        "missing_output_policy": "not_scored; no invented candidate and no implicit success",
        "absent_rule_policy": "Only the supplied complete guide; a local quote alone cannot prove a global absence claim",
        "new_output_judgments": [], "model_calls": 0, "production_mutations": 0, "records": records,
    }
    destination = ROOT / "source-rules.json"
    with destination.open("x", encoding="utf-8") as output:
        json.dump(result, output, ensure_ascii=False, indent=2)
        output.write("\n")
    print(json.dumps({"path": str(destination), "sha256": sha(destination), "sources": len(records), "items": sum(counts.values()), "counts": dict(counts), "rules": sum(len(r["source_rules"]) for r in records)}, ensure_ascii=False))
