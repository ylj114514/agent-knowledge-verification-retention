"""Fill report drafts from frozen-run public results; refuse overwrites."""
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = Path(r"D:\大四上实验课")
OUT = PROJECT / "artifacts/memory_research/mr-v11/20261201-factored-check-v1"


def load(name):
    return json.loads((OUT / name).read_text(encoding="utf-8"))


comparison = load("comparison.public.json")
cost = load("formation.public.cost.json")
paired = load("paired-cost.public.json")
audit = load("source-audit.public.json")
groups = comparison["metrics"]["groups"]
assert comparison["metrics"]["actual_requests"] == 165
assert comparison["metrics"]["known_tokens"] == 892437
assert comparison["common_completed_pairs"] == 8
assert groups["DRAFT"]["qa_supported"] == {"n": 34, "d": 70}
assert groups["BLIND"]["qa_supported"] == {"n": 50, "d": 70}
assert groups["DRAFT"]["repair"] == {"n": 0, "d": 6}
assert groups["BLIND"]["repair"] == {"n": 1, "d": 6}
assert groups["DRAFT"]["new_contradictions"] == 1
assert groups["BLIND"]["new_contradictions"] == 2
assert cost["cost"]["unknown_requests"] == 2
assert audit["all_frozen_files_match"] and audit["root_databases_unchanged"] == 5
assert audit["evaluator_content_in_model_input"] is False
assert paired["groups"]["DRAFT"]["tokens"] == 375448
assert paired["groups"]["BLIND"]["tokens"] == 305972
cheaper = sum(r["groups"]["BLIND"]["cost"]["normalized_peak_cny"] < r["groups"]["DRAFT"]["cost"]["normalized_peak_cny"] for r in paired["records"])
shorter = sum(r["groups"]["BLIND"]["tokens"] < r["groups"]["DRAFT"]["tokens"] for r in paired["records"])
assert (cheaper, shorter) == (5, 8)

semantic_table = """35/35 个规划问题经助手逐原文核对为中性且与原问题范围对应。这不使后续回答自动正确。整份 QA 按所有陈述核查，主答案正确但附加错误也保留。

|固定分母指标|DRAFT|BLIND|说明|
|---|---:|---:|---|
|整份 QA 得到来源支持|34/70（48.6%）|50/70（71.4%）|候选形成子步骤，不是 Agent 任务正确率|
|QA 范围歧义|18/70|13/70|不能计通过|
|QA 明确矛盾|16/70|7/70|包括额外断言冲突|
|QA 无法评分|2/70|0/70|首请求网络失败|
|原明确矛盾完整修复|0/6|1/6|DRAFT实际可核5/6，BLIND6/6；缺输出不计通过|
|错误陈述撤回/删除|0|0|单列，不冒作显式完整修复|
|原合理未知保留且未引入范围问题|35/46|46/46|DRAFT缺输出涉及10条合理未知，另1条扩展成歧义|
|原项映射未评分|14/70|0/70|两个未生成最终稿的槽，共8+6条原项|
|新增明确矛盾|1处|2处|包括原歧义恶化及新增加的最终项，不能只查原错误|

最终原项映射总状态分别为：DRAFT 37合理未知、13歧义、6明确矛盾、14未评分；BLIND 52合理未知、14歧义、4明确矛盾。这里的“合理未知”总数还包括原歧义被收窄的项，因此不等于上表只跟踪原23条合理未知的保留数。新增最终项另审，不通过改变数组长度调整原项分母。"""

paired_table = """|两组共同完成的8对内|DRAFT|BLIND|
|---|---:|---:|
|原明确矛盾完整修复|0/5|1/5|
|原合理未知保持且无范围问题|35/36|36/36|

这5次原错误配对中：两组均修复0次、仅DRAFT修复0次、仅BLIND修复1次、两组均未完整修复4次。唯一完整修复来自 t91 第2次，其他失败完整保留。"""

semantic_interpretation = """BLIND 在本批核查回答上获得较多整答支持，也出现一次有依据的范围收窄，但没有稳定修复原错误：t24 的 Additional 关系仍被四份最终稿否认；t62 的通用多答案条件仍有误读或歧义；BLIND 新增明确矛盾还比 DRAFT 多1处。QA支持率的描述性差异不能直接推广为长期经验使新任务正确率提高。网络故障导致的覆盖差异，已经与这类语义差异分开。"""

paired_cost = """在两组都完成的8对中，每组均为64次首请求（56次QA＋8次PATCH），没有用结果正确性筛选配对；共享规划费用0.032582元另列。

|共同完成子集成本|DRAFT|BLIND|本批差异|
|---|---:|---:|---|
|已知token|375,448|305,972|减少69,476，约18.5%|
|按实际缓存估算费用（元）|0.16794756|0.12560196|合计约减少25.2%|
|输出token|18,683|19,991|BLIND输出反而增加1,308|

8/8对的总token下降，但只有5/8对估算费用下降，另外3对上升；实际缓存分布影响费用。这个子集排除了两个主链缺失的配对及诊断费用，所以必须与上方全轮账本同时展示，不能替代全轮消耗或宣称今后固定节省25.2%。减少输入草稿能解释输入开销的一部分变化，不能解释或证明所有语义结果。"""

audit_result = """本轮165次实际请求已与账本、intent和response对齐；全部冻结文件哈希一致，旧冻结保留；35种问题的组间输入检查确认只有原稿可见性差别；789处被接收的QA引用定位通过。评估内容未进入模型输入，5份根数据库哈希不变。上述是程序审计，来源语义是否支持整份回答仍由独立记录的助手核查判断。"""

conclusion = """本轮支持三项有限结论：第一，现有系统能够执行按问题隔离上下文、只修订未知字段、保留来源与失败的候选形成流程；第二，本批共同完成子集观察到较低总token和费用合计，同时费用并非逐对都下降；第三，观察到一次明确范围修复，但多数原错误未完全修复，且出现新增错误。因此保留这一方案作为可研究的输入隔离部件，尚不作为默认可靠纠错或已验证的长期知识发布策略。"""

global_findings = """全量结果为：整份QA支持 DRAFT 34/70、BLIND 50/70；原明确错误完整修复0/6与1/6；新增明确矛盾1处与2处。两组共同完成的8对中修复为0/5与1/5。DRAFT固定合理未知保留35/46、BLIND46/46中的主要差别来自两份未生成最终稿；在共同完成子集内为35/36与36/36。这些数字属于5份历史开发指南的候选内容核查，不能称新任务或官方端到端准确率。

已核对的35个共同问题均中性且范围对齐，因此本轮并未观察到规划问题的明显预设错误；但这不说明规划者对原稿完全独立，也不能由此排除模型自身范围理解不足。"""

cost_and_next = """全轮165次请求，892,437已知token；按当日空闲价估算已知部分0.37960568元，另有2次首失败用量未知。共同规划、140次主QA、18次实际PATCH及2次诊断成本全部计入；不能把未知记零，也不能只报告PATCH成本。

在8对共同完成子集中，两组各64请求，DRAFT375,448 token、BLIND305,972 token（约减少18.5%）；估费分别0.16794756元和0.12560196元（合计约减少25.2%）。但仅5/8对估费下降，3/8反升，BLIND输出token还从18,683增加到19,991。因而支持的是本批输入隔离降低了总token的观察，不是稳定的每题省钱或推理效率优势。缓存差异、共同完成筛选和5独立来源限制都应保留。

这些结果不能支撑盲目增加更多反思轮。当前证据更指向把已给出的范围与真正未写的细节分开，并防止最后PATCH重新写回被答复纠正的宽泛否定。下一版若验证这种修改，须在新冻结方案中进行，不能事后改本批回答或评分。"""

replacements = {
    "{{SEMANTIC_TABLE}}": semantic_table,
    "{{PAIRED_TABLE}}": paired_table,
    "{{SEMANTIC_INTERPRETATION}}": semantic_interpretation,
    "{{PAIRED_COST}}": paired_cost,
    "{{AUDIT_RESULT}}": audit_result,
    "{{FINAL_CONCLUSION}}": conclusion,
    "{{GLOBAL_FINDINGS}}": global_findings,
    "{{COST_AND_NEXT}}": cost_and_next,
}
targets = []
for base in ("results-20261201", "failure-analysis-20261201"):
    text = (HERE / (base + ".draft.md")).read_text(encoding="utf-8")
    text = "\n".join(line for line in text.splitlines() if not line.startswith("> 结项草稿")) + "\n"
    for key, value in replacements.items():
        text = text.replace(key, value)
    assert "{{" not in text and "}}" not in text
    for destination in [HERE / (base + ".md"), PROJECT / "docs/memory-research-mr11" / (base + ".md")]:
        if destination.exists():
            raise FileExistsError(destination)
        targets.append((destination, text))
for destination, text in targets:
    destination.write_text(text, encoding="utf-8")
    print(destination)
    print(hashlib.sha256(destination.read_bytes()).hexdigest())
receipt = {
    "model_calls": 0,
    "scope": "Two non-frozen report documents; historical inputs and scores unchanged",
    "source_hashes": {name: hashlib.sha256((OUT / name).read_bytes()).hexdigest() for name in ["comparison.public.json", "paired-cost.public.json", "formation.public.cost.json", "source-audit.public.json"]},
    "reports": [{"path": str(p), "sha256": hashlib.sha256(p.read_bytes()).hexdigest()} for p, _ in targets],
}
(HERE / "reports-delivery.public.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
