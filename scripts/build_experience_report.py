"""Read completed saved results, verify their provenance and write a new report."""
import hashlib
import json
from collections import Counter
from pathlib import Path


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save_new(path, content):
    with path.open("x", encoding="utf-8") as output:
        if isinstance(content, str):
            output.write(content)
        else:
            json.dump(content, output, ensure_ascii=False, indent=2)


def main():
    root = Path(__file__).resolve().parents[1]
    directory = root / "artifacts/public_benchmark/ev-v1"
    frozen = load(directory / "freeze.public.json")
    changed = [row["path"] for row in frozen["artifacts"]
               if hashlib.sha256(Path(row["path"]).read_bytes()).hexdigest() != row["sha256"]]
    if changed:
        raise ValueError("Frozen files changed; do not silently treat new code as the tested version")
    final = load(directory / "final-v1/summary.public.json")
    records = [load(path) for path in (directory / "final-v1/records").glob("*.json")]
    config = final["configuration"]
    expected = {(g, sample) for g, ids in config["group_task_ids"].items() for sample in ids}
    actual = {(row["group"], row["sample_id"]) for row in records}
    if len(records) != 206 or actual != expected or len(actual) != len(records):
        raise ValueError("Final records do not equal the fixed schedule")
    if any(row["result"].get("mode") != "live_agent" or not row["score"].get("actual_live_execution") for row in records):
        raise ValueError("Non-live record in final results")
    results = load(directory / "analysis-final.public.json")["final-v1"]
    main_results, ablation = results["main_fifty"], results["ablation_subset"]
    observable = {}
    flat = []
    for group in config["groups"]:
        selected = [row for row in records if row["group"] == group]
        observable[group] = {"denominator": len(selected),
            "query_states": dict(Counter(row["selection"]["state"] for row in selected)),
            "provided_input_states": (main_results if group in main_results["by_group"] else ablation)["by_group"][group]["experience_input_states"],
            "semantic_use": "pending_independent_review",
            "whole_method_correctly_used": None,
            "no_model_self_claimed_adoption": True}
        for row in selected:
            uses = row.get("experience_execution", [])
            flat.append({"sample_id": row["sample_id"], "group": group,
                "prediction": (row["result"].get("report") or {}).get("prediction"),
                "official_binary_correct": row["score"]["official_binary_correct"],
                "status": row["result"]["status"], "model_calls": row["result"]["model_calls"],
                "tool_calls": row["result"]["tool_calls"],
                "tokens": row["result"].get("token_usage", {}).get("total_tokens"),
                "query_state": row["selection"]["state"],
                "knowledge_id": [use["knowledge_id"] for use in uses],
                "observable_use": [use["outcome"] for use in uses],
                "semantic_use": "pending_independent_review"})
    save_new(directory / "observability.public.json", observable)
    save_new(directory / "final-task-table.public.json", flat)
    baseline = load(directory / "baseline.public.json")
    preservation = {"unchanged": [], "explicit_ppt_removals": [], "unexpected": []}
    for row in baseline["preserved_files"]:
        target = root / row["path"]
        if not target.exists() and target.suffix.lower() in {".ppt", ".pptx"}:
            preservation["explicit_ppt_removals"].append(row["path"])
        elif target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == row["sha256"]:
            preservation["unchanged"].append(row["path"])
        else:
            preservation["unexpected"].append(row["path"])
    if preservation["unexpected"]:
        raise ValueError("Unexpected protected baseline changes")
    save_new(directory / "post-final-preservation.public.json", preservation)
    receipt = {"completed_final_agent_runs": len(records), "independent_test_tasks": 50,
        "frozen_files_verified": len(frozen["artifacts"]), "freeze_id": frozen["freeze_id"],
        "all_scheduled_records_present": True, "all_final_records_live": True,
        "baseline_unchanged_files": len(preservation["unchanged"]),
        "baseline_explicit_ppt_removals": len(preservation["explicit_ppt_removals"]),
        "budget": final["budget"], "independent_semantic_review": "pending",
        "monetary_cost": None, "source_checkpoint": "c30027a",
        "scorer": config["label_boundary"], "no_post_test_model_calls": True}
    save_new(directory / "acceptance.public.json", receipt)
    lines = ["# ev-v1 真实实验验收与结论", "",
        "日期：2026-10-06。研究主体是供Agent使用的知识库核验和受管理经验沉淀。", "",
        "本轮完成真实形成、两轮有限开发、覆盖补查、用户批准、冻结和新公开任务对照。最终结果不支持本版条件经验提高正确率；全部失败、未采用和待核保留。", "",
        "## 本轮实际改动", "",
        "复用原单Agent、RAG、SQLite KnowledgeStore与Streamlit。新增官方数据分组协议、真实label-free反思生成、同源条件步骤、程序内容检查、开发筛选、受审核快照预取、实际输入和具体步骤观察、版本化预算/冻结/配对分析。原A/B/V/K及pb-v2 V7/8、K6/8保留。", "",
        "形成v1/v2/v3及全部拒绝保留；v3只修程序检查兼容，不改模型输出。开发v1发现结构化经验重复输入；v2单份编码在相同12题上使G2由2/12恢复到8/12，但基线仍12/12。这个工程恢复不证明沉淀效用。", "",
        "只有后三条实际获用户批准、程序发布为v2；首条有害开发候选仍草稿。G1最终池与开发四草稿池不同，不能直接用两阶段成绩声称Agent提升。", "",
        "## 最终公开任务协议", "",
        "TabFact官方仓库commit `2ab782ba42b5808076ac91fec846473aa5315a79`，seed20261006。训练12/开发12/新测试50来自官方划分；每表一题，完整小表1–30行、1–15列，排除旧21表，按表/哈希/标题分组。每组主实验50题；消融各固定28题。类别配额仅评分端处理，标签不进入模型、反馈、选择器或语料。", "",
        "这是官方测试划分中的受限、均衡、完整小表子集，不是完整TabFact榜单。模型`deepseek-flash`、temperature0、thinking disabled；记录接口及响应名称，不能据此锁定提供商内部权重。单题5模型/18工具/20000保守token/900输出/120秒，所有组相同。", "",
        "新会话、相同初始快照；按任务交错正反组顺序。程序预取不是Agent自主检索；最终没有发布/改卡。冻结178个文件字节哈希全部复核未变；源代码检查点`c30027a`。", "",
        "## 固定50题主对照", "", "|组|正确/分母|正确率|有效二分类预测|预算中止|真实请求|工具|报告token|任务耗时合计(秒)|", "|---|---|---|---|---|---|---|---|---|"]
    for group, stats in main_results["by_group"].items():
        cost = stats["cost"]
        lines.append(f"|{group}|{stats['correct']}/50|{stats['accuracy']:.0%}|{stats['live_prediction_coverage']}/50|"
            f"{stats['statuses'].get('budget_exhausted', 0)}|{cost['model_calls_counter_sum']}|{cost['tool_calls_counter_sum']}|"
            f"{cost['complete_token_total']:,}|{cost['complete_elapsed_seconds']:.3f}|")
    lines += ["", "G0无经验；G1为模型原始反思；G2为已批准、开发兼容、按条件选出的步骤经验。分母不排除失败和拒答；运行completed不等于答案正确。有效预测是entailed/refuted，insufficient_evidence在TabFact二分类中不是正确。", "",
        "|配对方向|错变对|对变错/失败|均对|均错|差值(百分点)|配对bootstrap95%|exact McNemar p|", "|---|---|---|---|---|---|---|---|"]
    for key, pair in main_results["paired"].items():
        counts, ci = pair["counts"], pair["paired_bootstrap_95"]
        lines.append(f"|{key}|{counts['wrong_to_correct']}|{counts['correct_to_wrong']}|{counts['both_correct']}|"
            f"{counts['both_wrong']}|{pair['accuracy_difference'] * 100:.1f}|"
            f"[{ci['lower'] * 100:.2f}, {ci['upper'] * 100:.2f}]|{pair['exact_mcnemar']['p_value']:.6f}|")
    lines += ["", "差值为后组减前组，以同一任务配对；10,000次bootstrap、seed20261006。检验未经多比较校正、单轮小子集，不能宣称显著优势、等效或普遍有害。G2相对G1仅1题变对、5题变坏，未支持研究假设的正向收益。", "",
        "## 固定28题消融", "", "|组|正确/分母|预算中止|真实请求|报告token|", "|---|---|---|---|---|"]
    for group, stats in ablation["by_group"].items():
        lines.append(f"|{group}|{stats['correct']}/28|{stats['statuses'].get('budget_exhausted', 0)}|"
                     f"{stats['cost']['model_calls_counter_sum']}|{stats['cost']['complete_token_total']:,}|")
    for group, stats in ablation["ablations"].items():
        lines += ["", f"{group}实际方法输入变化：{stats['effective_intervention_pairs']}/28；状态：{stats['states']}。"]
    lines += ["", "A只有5/28题形成实际方法输入差异，不能把全28题的一题差异全部归因于选择器。B的批准基础池等于G2保留池，0/28有效干预；这次运行不检验开发筛选效果。不同随机轨迹也可导致同输入的逐题差别。消融28题不与主50题混成总平均。", "",
        "## 经验读取与正确采用", "",
        "G1/G2各50题均保存程序查询、经验ID/版本、实际提供回执和后续模型输入；全部50份模型输入能验证实际收到经验。G0的50份输入确认没有经验且selection记录未查询。A/B各28份也有实际输入。", "",
        "G1文字的采用语义仍待核；G2的50题是部分具体步骤可观察，完整方法正确采用没有被证明，不能将50次提供写成50次成功复用。check_report_consistency始终要求语义复核，不靠任意工具调用或模型自述判通过。官方二分类评分覆盖150/150主任务；引用支持、完整方法语义、语义重复错误未评分，不计通过。", "",
        "原通用summary中的knowledge_states字段沿用历史B/K聚合，在ev-v1可能显示not_enabled，不能用它判断本轮经验读取。新协议以selection、actual_events、experience_input_states和observability.public.json为准，旧历史字段不改写为新含义。", "",
        "## 重复错误与原因", "",
        "结构重复定义为同operation+明确error code跨不同原表；这只证明工具错误形式重复，不证明相同语义原因。"]
    for group, stats in main_results["by_group"].items():
        errors = stats["structural_tool_errors"]
        lines.append(f"- {group}：{errors['raw_coded_error_events']}个明确错误事件，"
                     f"{errors['patterns_repeated_across_independent_tables']}种跨表同码模式，"
                     f"{errors['additional_independent_table_occurrences']}次额外原表出现。")
    lines += ["", "没有证据证明语义重复错误减少。预算拦截不是已执行工具错误；未知适用分母与语义误用不靠关键词补分。具体原文和事件复核见final-cases.md。", "",
        "日志支持的问题包括：结构经验输入增加后保守预算门无法发出下一次请求；复合数字/比分列被确定性工具拒绝；有的答案标签与解释矛盾；有的正确标签伴随错误行条件解释。条件general过宽、词法触发与方法需求不符是待验证机制假设，不能把所有失败都归为同一原因。", "",
        "## 成本与审核", "",
        "形成前12次Agent+8次实际辅助请求：139,072 token。两轮开发各48 Agent：370,919/390,810 token。六次固定候选补查：53,856 token。最终206 Agent：1,766,143 token。累计320 Agent、910真实模型请求、2,720,800报告token；全局预留1608请求、6,692,000 token，不释放失败额度。实际用量均已报告，金额未核实为null。", "",
        "用户实际批准后三条的文本依据、来源检查、程序版本、审核理由和快照保留。审核耗时没有独立计时，不能按零人工成本处理。专家审核未完成；开发助手对案例的原文检查单独标记，不伪造审核签字。三个方法各两题开发兼容，天花板和覆盖有限，不能当全面质量保证。", "",
        "## 实际验收与尚未证明", "",
        "已运行：全套离线690通过、1跳过、1依赖警告（full-15.xml）；跳过源于Windows不允许测试符号链接；Ruff通过；真实公开形成/开发/正式共320 Agent；官方标签隔离、映射、固定清单与冻结178哈希校验；旧保护文件501不变、10个明确PPT删除、0意外变化。", "",
        "按用户指令删除87个PPT/PPTX及2个含PPT分享ZIP，路径/哈希清单保留；原资料、旧索引、数据库快照、旧卡片、审计、文本讲稿和Git历史保留，没有重建应用。", "",
        "页面软件测试通过，原服务健康接口实际返回ok；本机内存不足导致内嵌浏览器崩溃、额外研究页启动OpenBLAS失败，视觉演示未验收。此失败有browser-validation.public.json，不能写成已现场完整演示。", "",
        "本轮TabFact是指定原表核验，不能证明自由RAG检索Recall、企业复杂PDF解析、事实时间更新或ACL/审批效果；旧企业检索与工程更新检查独立保留。LongMemEval未运行。语义引用与完整方法采用仍需独立复核；单次配对不证明个体答案变化是经验造成的。", "",
        "## 下一个开发版本的候选方向（本轮未实施/验证）", "",
        "压缩经验并逐步提供，先在新开发数据上检查预算覆盖；把方法条件细化到实际需要的筛选/计数/比较，不将general视为全面适用；对复合比分明确解析规则和原文依据；对最终标签与解释增加共同核验入口。共同工具或规则变化必须对全部组同步，不能算作G2独享记忆收益。", "",
        "这些是已记录问题支持的下一版方向，不是已证明有效方法；不得追着这50道最终题调分。旧题后续仅回归，新的效果结论需未参与优化的数据、新冻结版本和新授权预算。", "",
        "## 材料入口", "",
        "- [项目完整流程](project-flow.md)", "- [组员上手与复现](quickstart.md)",
        "- [论文原法与适配](paper-adaptation.md)", "- [开发原因分析](development-findings.md)",
        "- [真实最终案例](final-cases.md)", "- [课堂讲解脚本](classroom-demo.md)",
        "- [逐题总表](../../artifacts/public_benchmark/ev-v1/final-task-table.public.json)",
        "- [配对、区间与实际输入分析](../../artifacts/public_benchmark/ev-v1/analysis-final.public.json)",
        "- [全部最终原始记录](../../artifacts/public_benchmark/ev-v1/final-v1/records)", ""]
    save_new(root / "docs/experience-ev1/acceptance.md", "\n".join(lines))
    print(json.dumps({"final_records": len(records), "frozen_files_unchanged": len(frozen["artifacts"]),
                      "budget": receipt["budget"], "report": str(root / "docs/experience-ev1/acceptance.md")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
