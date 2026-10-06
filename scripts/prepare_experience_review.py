"""Build a review packet from immutable actual model and development artifacts."""
import json
from pathlib import Path

from enterprise_agent.research_experiment import write_new


def main():
    root = Path(__file__).resolve().parents[1]
    directory = root / "artifacts/public_benchmark/ev-v1"
    formation = json.loads((directory / "formation-v3/experiences.public.json").read_text(encoding="utf-8"))
    decisions = json.loads((directory / "development-selection.public.json").read_text(encoding="utf-8"))
    by_id = {row["knowledge_id"]: row for row in decisions["decisions"]}
    summaries = [
        "复合比分不能直接当普通数比较；先读完整表、定位双方与角色、检查是否同场，再确认比分格式。工具拒绝只说明输入不明确，不证明说法错误。",
        "条件必须绑定到对应表头；区分精确匹配与包含匹配，检查全部匹配行及不同行，再核对报告引用。",
        "计数或‘只有/全部’说法先明确范围与列，检查全部匹配行；计数不能替代对其他行和例外的检查。",
        "先读表题与完整表，条件只作用于指定列；确定性计数后核对选中行、遗漏或重复及引用。",
    ]
    lines = [
        "# ev-v1 新经验的具体审核材料", "",
        "这是审核请求，不是审核通过记录。以下英文正文和步骤来自真实模型输出；中文只是开发助手说明。",
        "官方标签没有进入形成模型。程序检查证明格式、来源和隔离通过，不证明方法全面、语义正确或有效。",
        "本轮已经实际执行114次Agent、316次模型请求，报告token为954657；尚未执行最终测试。", "",
        "## 请求的授权范围", "",
        "只向本轮独立实验知识库发布，不修改原项目正式知识库。四条均限制于TabFact核验、现有读取权限和当前来源版本。",
        "第一条在开发对照中出现4次由正确变失败（预算不足），不进入G2；如批准，仅用于G1原始反思基线和B_NOVAL去掉开发筛选的消融。",
        "另外三条各在两个独立开发表上得到正确答案，与复用的G0一致，未观察到增益。它们可进入G2，条件选择仍可能过宽；语义采用仍需复核。",
        "批准表示课程项目负责人允许这些有明确风险与范围的实验输入，不表示独立专家审核完成或正确率提高。",
        "也可只批准后三条；届时若开发筛选消融没有实际输入差异，必须报告无有效干预。", "",
        "## 开发证据", "",
        "固定12题：第二轮G0=12/12、G1=12/12、G2=8/12、A_NOSELECT=6/12。额外六次只是原开发题的覆盖补查，不是新测试。",
        "完整输出：candidate-validation.public.json、development-selection.public.json、development-v2/records。", "",
    ]
    cards = []
    for index, exp in enumerate(formation["experiences"]):
        card = exp["card"]
        decision = by_id[card["knowledge_id"]]
        cards.append({"knowledge_id": card["knowledge_id"], "title": card["title"],
                      "summary_by_development_assistant": summaries[index], "decision": decision,
                      "actual_generation_record": exp["actual_generation_record"],
                      "source_check": exp["source_check"], "reflection": exp["reflection"],
                      "publication": "pending_actual_human_action"})
        lines += [f"## {index + 1}. {card['title']}", "", f"知识ID：`{card['knowledge_id']}`", "",
                  summaries[index], "", f"形成任务：`{exp['formation_sample_id']}`", "",
                  f"原文：[官方CSV]({exp['source_check']['source_url']})；表头：{exp['source_check']['headers']}", "",
                  f"独立开发题数：{decision['applicable_development_tasks']}；错变对：{decision['wrong_to_correct']}；"
                  f"对变错或失败：{decision['correct_to_wrong']}；有至少两个具体步骤观察的任务：{decision['tasks_with_two_observed_method_steps']}。", "",
                  f"程序选择：`{decision['decision']}`。该选择不替代真实审核。", "",
                  "实际模型原始反思：", "", exp["reflection"]["raw_reflection"], "",
                  "实际模型方法正文：", "", card["body"], "", "具体步骤：", ""]
        for step in exp["reflection"]["steps"]:
            lines.append(f"- `{step['action']}`：{step['instruction']}")
            for exception in step.get("exceptions", []):
                lines.append(f"  例外：{exception}")
        lines += ["", "适用触发：" + ", ".join(exp["reflection"]["trigger_types"]), "", "总体例外：", ""]
        lines += ["- " + text for text in exp["reflection"]["exceptions"]]
        lines += ["", f"实际生成与来源日志：`{exp['actual_generation_record']}`", ""]
    write_new(directory / "human-review-request.public.json", {"cards": cards, "status": "pending_actual_human_action",
        "scope": "isolated ev-v1 experimental knowledge database only", "expert_review": "not_completed"})
    output = root / "docs/experience-ev1/human-review-request.md"
    if output.exists():
        raise FileExistsError("Preserve previous review request")
    output.write_text("\n".join(lines), encoding="utf-8")
    print(str(output))


if __name__ == "__main__":
    main()
