# rn-v1 PPT提纲：10页，约7分钟

这是内容与展示提纲，不是生成好的pptx。每页只展示能由现有文件或实际记录支持的内容。企业比较报告不作为研究主标题，模拟数据、程序演示与独立人审状态放在图表旁，不隐藏在结尾备注。

## 第1页：研究对象与本轮问题（约30秒）

标题：供Agent使用的知识库核验与知识沉淀机制。

正文：检查内容怎样对应原文；检查方法怎样受审核、跨任务迁移；检查来源更正怎样影响已有知识。企业年报是测试场景。保留原A/B/V/K、QA-v1/QA-v2、原数据和索引，只增量完善。

展示：[本轮规范](D:/大四上实验课/SPEC-research-next.md)、[基线记录](D:/大四上实验课/artifacts/research_next/rn-v1/baseline.json)。配一张原页面保留历史入口、新增“研究结果与人工复核”入口的截图。

讲解：第三阶段已经证明机制能够运行，本轮重新检查并补齐公平评测，不直接重复“记忆有效”的结论。

## 第2页：已有架构与本轮增量（约35秒）

图：原资料 → 带版本和位置的片段 → BM25/BGE/RRF → V原文核验 → 候选知识 → 程序执行审核 → 已发布卡片 → K受控读取 → 再核对当前原文。旁边单列“SQLite版本/审核/依赖/使用记录”和“评估器专用标签”。

技术：Python、LangGraph单Agent、SQLite、Streamlit；局部模块复用，未新增多Agent或GraphRAG。

展示：[新研究页面](D:/大四上实验课/src/enterprise_agent/research_ui.py)、[共用实验指令](D:/大四上实验课/prompts/system_verification_experiment.txt)、[K能力增补指令](D:/大四上实验课/prompts/system_knowledge_experiment_addendum.txt)。

讲解：大模型选择下一步工具；程序控制证据、计算、权限、状态、版本和预算。正式检索不返回草稿和待复核知识。

## 第3页：真实PDF、表格单元格与人工待核（约50秒）

左图：[海尔2024研发投入表](D:/大四上实验课/artifacts/research_next/rn-v1/corpus/images/haier_2024-p44.png)。右图：[研发费用附注](D:/大四上实验课/artifacts/research_next/rn-v1/corpus/images/haier_2024-p201.png)。标出10,733,830,471.53元与10,740,112,353.47元，各自指标不同。

表：行指标、列所属年、单位、金额、页行、来源哈希、程序检查、开发助手检查、独立人审。实际规模：6份真实年报、8页、10条重点事实、16个单元格观察。

展示：[事实侧车](D:/大四上实验课/artifacts/research_next/rn-v1/corpus/facts.public.json)、[待核清单](D:/大四上实验课/artifacts/research_next/rn-v1/corpus/human-review-todo.public.json)、[解析差异](D:/大四上实验课/artifacts/research_next/rn-v1/corpus/source-differences.public.json)。

讲解：金额相同也不能证明研发投入等于研发费用。4页出现水平空白差异，非填充字符和数字一致；不把布局差异直接判作金额错误。10条独立人审仍pending。

## 第4页：开发侧RAG比较与风险定位（约40秒）

图表：BM25完整Recall@5=13/14，BGE=9/14，RRF=14/14。注明“7个开发任务、3组底层事实、14个初步支持区间、独立人审待完成”。

展示：[开发检索实际结果](D:/大四上实验课/artifacts/research_next/rn-v1/retrieval/summary.public.json)、[逐题检索](D:/大四上实验课/artifacts/research_next/rn-v1/retrieval/cases.public.json)、[独立冻结配置](D:/大四上实验课/artifacts/research_next/rn-v1/retrieval/rag-config.frozen.json)。

讲解：分子要求同源同页行区间完整覆盖，排名不代表可信。开发1663片段中317超过512token，但每个目标支持区间都有不丢全部目标的候选，不能断言截断解释全部失败。保留原索引；V/K同配，不把检索改进与记忆效果混在一起。

## 第5页：跨企业方法迁移的真实规则缺口（约50秒）

图：虚构A形成方法，B任务只选B文档。修改前“存储层返回、工具层报错”；修改后“两层一致返回”。

展示：[before](D:/大四上实验课/artifacts/research_next/rn-v1/transfer/before.json)、[after](D:/大四上实验课/artifacts/research_next/rn-v1/transfer/after.json)。标出 `consistent=false→true`。

并列反例：示例依赖illustrative允许经审核的通用方法迁移；事实/必需依赖仍受当前任务范围约束；用户不能读示例来源时不返回受限原文或来源信息；不适用卡片被排除，不破坏其他合法结果。

测试证据：[权限与不适用测试](D:/大四上实验课/tests/test_knowledge_transfer.py)、[实际JUnit](D:/大四上实验课/artifacts/research_next/rn-v1/transfer/critical-tests-v2.xml)。

讲解：这是实际复现出的规则不一致，使用明确模拟合同案例验证修复；不是迁移正确率提升成绩。

## 第6页：知识形成、审核与“正确采用”的要求（约45秒）

图：模拟单位错例 → 核验记录 → 方法v1草稿 → 程序演示审批 → v2发布 → 冻结数据库快照。

展示：[训练实际记录](D:/大四上实验课/artifacts/research_next/rn-v1/training/training.public.json)、[方法执行合同](D:/大四上实验课/artifacts/research_next/rn-v1/training/contracts.templates.json)。实际0模型调用、4工具调用，正确单位supported，错误单位contradicted；不是模型自主学习。

讲解：方法卡保存步骤、适用范围、例外和原文依据。独立审核pending，真实事实不会通过模拟审批。新评分要观察读取后的当前原文、目标单位、报告期、准确指标行和条件；任意calculate/check_claim或模型自称采用都不够。旧used_verified含义保留，不改写为因果效果。

## 第7页：新数据与公平V/K实验（约45秒）

表：主任务21个=训练4/开发7/测试10；真实18、模拟3；另有模拟来源更新2。按底层事实、计算关系、改写组检查划分，原42题只作历史回归。

图：同任务、资料、索引、模型参数、公共工具、基础规则、预算 → V/K；K仅增加受管理知识读取说明。新会话、每次初始数据库快照一致，测试不按评分更新卡片。

展示：[划分审计](D:/大四上实验课/data/research_next/rn-v1/split-audit.json)、[最终测试冻结](D:/大四上实验课/artifacts/research_next/rn-v1/freeze-test-v2.public.json)、[实际配对配置](D:/大四上实验课/artifacts/research_next/rn-v1/experiment-live-v1/configuration.json)。

讲解：格力是本轮方法形成对象留出，但旧项目已用过这些资料，不能称模型绝对未见。任务是待核claims，不是答案；支持标签仅评估器读。新任务没有算术题，该指标分母为0。

## 第8页：真实在线结果——未观察到自主记忆读取（约65秒）

| 任务 | V | K | 工具次数V/K | 记忆查询 | 正式结果 |
|---|---|---|---:|---|---|
| 格力2023人为错误单位claim | needs_human_review | needs_human_review | 8/8 | K为0 | 均pending |
| 虚构澄光缺失金额claim | insufficient_evidence | insufficient_evidence | 6/6 | K为0 | 均pending |

展示：[实际主测试汇总](D:/大四上实验课/artifacts/research_next/rn-v1/experiment-live-v1/summary.public.json)、[逐题原文和工具事件](D:/大四上实验课/artifacts/research_next/rn-v1/experiment-live-v1/pairs.public.json)。

讲解：两对均调用真实接口，各重复1次；合计23模型调用、28工具调用、227,796报告token。金额成本无经核验价格，未计算。格力运行实际做了单位转换，但程序因布局差异保留待核；澄光没有把缺失说成零。K均未调用search_knowledge，因此不能说正确处理是记忆带来的，也不能把未查询解释为没有适用卡片。剩余测试尚未跑，波动未测。

不要用“2/2初步状态匹配”写成“100%正式正确率”，也不要把completed计作通过。

## 第9页：来源更正与新年度分别测试（约50秒）

时间线：2025-03-15旧源0.18亿元 → 2025-04-01模拟更正 → 相关卡v3待复核且正式检索排除 → 复核修订v5、0.20亿元；2023历史事实仍保留。

第二例：仅新增年度资料，不触发旧历史事实无差别失效。每例都从同一初始快照重置，不提前供给未来材料。

展示：[updates-v3汇总](D:/大四上实验课/artifacts/research_next/rn-v1/updates-v3/summary.public.json)、[版本与依赖时间线](D:/大四上实验课/artifacts/research_next/rn-v1/updates-v3/cases.public.json)、[修订沿革](D:/大四上实验课/artifacts/research_next/rn-v1/updates-v3/lineage.public.json)。

讲解：16项候选检查中14项适用，14项通过，另2项不适用不计通过；2个模拟工具案例、0模型调用，真实企业更正尚未运行。首次运行目录接入失败、后续v2修复、v3评分覆盖修订均保留，不能把评分修正称模型提升。

## 第10页：验收边界与下一步（约30秒）

已支持：规则一致性修复、来源和版本追踪、程序审批状态控制、隔离配对执行、模拟更新机制，以及真实接口小样本运行。展示 [最终JUnit](D:/大四上实验课/artifacts/research_next/rn-v1/tests-final.junit.xml)，实际355项通过；明确这验证工程合同，不是355道财务知识全部正确。

未支持：记忆提高正确率、完整自主复用、独立人审完成、真实更正稳健性、财务算术新任务表现、重复运行波动。真实10条事实、标签和方法适用性均有待人工审核事项。

下一步：先完成独立复核；补充独立算术任务版本；冻结共同配置和方法，增加中性任务与重复次数；按任务配对报告正确使用、误用、过期使用、调用和成本，即使无提升或变差也照实报告。

最后一行：机制实现与行为观察可以验收；效果改善仍是待检验的问题。
