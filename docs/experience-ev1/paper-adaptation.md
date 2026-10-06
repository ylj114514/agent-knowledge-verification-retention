# ev-v1：Reflexion与反馈修订的原方法、适配及证据边界

核验日期：2026-10-06。本文依据固定原文PDF、作者官方源码和本轮[SPEC](../../SPEC-experience-ev1.md)，没有借用作者成绩，也没有预填本项目新分数。旧pb-v2的V7/8、K6/8和失败完整保留；其开发助手手写候选不属于模型自主反思。

## 固定来源与实际阅读

|材料|固定版本|本次读取位置（PDF页，从1开始）|实现固定点|
|---|---|---|---|
|[Reflexion](https://arxiv.org/abs/2303.11366v4)|v4，2023-10-10，19页|§3与Algorithm 1：3–5；HotpotQA反馈：6；局限：9；反思提示：15–16|[noahshinn/reflexion](https://github.com/noahshinn/reflexion/tree/218cf0ef1df84b05ce379dd4a8e47f17766733a0)，218cf0ef1df84b05ce379dd4a8e47f17766733a0|
|[STACKFEED](https://arxiv.org/abs/2410.10584v2)|v2，2025-11-01，19页|§3–4：3–4；配置：5；状态搜索：11；反馈及聚合提示：16–19|原文、ACL Anthology与[微软作者页面](https://www.microsoft.com/en-us/research/publication/stackfeed/)未链接可核实官方实现；不把同名无关repo当作者代码|
|[LongMemEval](https://arxiv.org/abs/2410.10813v2)|v2，2025-03-04，28页|任务与评测：4–5；记忆框架：7–8；评分提示：20–21；实现说明：23–24|[xiaowu0162/LongMemEval](https://github.com/xiaowu0162/LongMemEval/tree/9e0b455f4ef0e2ab8f2e582289761153549043fc)，9e0b455f4ef0e2ab8f2e582289761153549043fc|

2410.10584确实是STACKFEED。论文中的旧Reflexion地址`noahshinn024/reflexion`本次返回404；通过作者现有仓库`noahshinn/reflexion`核实，未使用第三方复刻代替官方实现。原文下载、SHA-256、字节数、源码URL、方法页和读取范围在[papers manifest](../../artifacts/public_benchmark/ev-v1/papers/manifest.public.json)。原PDF只存本地，不进入GitHub。方法部分逐页提取核对；Reflexion第4页、STACKFEED第3页、LongMemEval第7页另经渲染检查图、公式及页码。没有运行论文参考模型。

## Reflexion原方法与源码

原文Algorithm 1标题是“Reinforcement via self-reflection”。Actor先执行任务；Evaluator给反馈；模型据任务轨迹形成文字反思，放入有限记忆，再影响下一次尝试。通常针对同一个任务重试，改变上下文而非模型权重；记忆一般仅保留1–3条。反馈可以来自环境、启发式检查或测试。反思是否有用依赖反馈质量，并无保证成功的结论。[§3固定原文](https://arxiv.org/html/2303.11366v4#S3)

实际官方实现的检查点如下。行号按本次下载的固定UTF-8原始文件从1开始计数，不使用网页压缩后的行号。

|源码|本次核对的行为|与本项目的关系|
|---|---|---|
|[hotpotqa_runs/agents.py](https://github.com/noahshinn/reflexion/blob/218cf0ef1df84b05ce379dd4a8e47f17766733a0/hotpotqa_runs/agents.py#L264)|ReactReflectAgent.run，292–296：失败后先reflect，再重新执行；reflect，298–314：保存文字或上一轨迹；319–332：反思输入为问题和旧轨迹，下一Actor输入加入reflections|可借鉴“实际执行→反馈→模型文字→后续输入”；本项目不能照搬其gold反馈通道|
|同一agents.py，249–250与207–213|is_correct用EM(answer,key)；最终观察写入CORRECT/INCORRECT|原代码没有把key直接放进反思提示，但反馈是用gold判断得来的；不满足本轮禁用gold-derived评分反馈的要求|
|[hotpotqa_runs/prompts.py](https://github.com/noahshinn/reflexion/blob/218cf0ef1df84b05ce379dd4a8e47f17766733a0/hotpotqa_runs/prompts.py#L117)，117–126|给失败轨迹后，请模型提出短诊断和下一次计划|本项目不强称失败；无可核验错误时只记录“可疑/未确认”，避免模型围绕虚构失败编原因|
|[alfworld_runs/generate_reflections.py](https://github.com/noahshinn/reflexion/blob/218cf0ef1df84b05ce379dd4a8e47f17766733a0/alfworld_runs/generate_reflections.py#L12)，12–27与29–47|针对相同环境任务生成新计划；未成功环境才更新memory，送入最近三条旧计划|支持“原论文同任务重试”的解释；不是作者已验证跨表、跨企业迁移的证据|
|[programming_runs/reflexion.py](https://github.com/noahshinn/reflexion/blob/218cf0ef1df84b05ce379dd4a8e47f17766733a0/programming_runs/reflexion.py#L43)，43–85|内部测试反馈→self_reflection→下一实现；隐藏测试由exe.evaluate另调用|借鉴可执行反馈，而不执行任意模型代码。本项目只开放现有命名、受限表格操作|

本轮G1必须叫**Reflexion适配基线**，不是完整复现。它保留模型形成反思文字，再提供给后续任务这一过程，但有两项明确改变：由同任务重试改为不同原表的新任务迁移；不向形成模型提供官方标签、由标签得到的对错分数或gold派生解释。单核验Agent继续使用；形成反思是同一基础模型的单独请求角色，不新增产品多Agent协作系统。

## 本项目的label-free反馈与隔离

这里的label-free指形成模型没有读到官方评分标签，不表示形成过程没有证据。形成输入只允许当前公开任务原句、完整原表、模型实际公开报告、工具参数/返回结果、执行错误和真实授权审核意见。列名不存在、操作参数非法、工具实际比较结果与报告矛盾等可以形成有依据的问题。范围或语义错误若程序无法确定，就保存疑点，不能仅因评估端判错而编造错误原因。

官方正确数可以用于评估端分析及开发选择，但不能把“这题官方为反驳”“该回答判错”“正确支持行为是……”这样的评分派生内容改名为feedback再给形成模型。反思生成器不得读取evaluator文件。当前原表本来可读取；从原表获得的事实与gold评分不同，但形成后写入迁移经验时仍要检查对象专属数值、最终答案及来源题细节，避免把答案变成跨任务提示。

每次生成保存实际输入、输入hash、源任务及运行ID、可核验反馈位置、输出、生成方式、响应模型身份、usage、耗时和错误。`model_generated`必须对应真实接口调用；开发助手编辑过的文字记录为`assistant_edited`，手写内容仅能另列人工设计基线。模型“我发现了错误”或“我验证成功”不作为事实证据。

## G1、G2与审核边界

G1保存同源实际模型文字反思，只有基础内容检查及真实授权审核；固定提供策略，不新增任务条件选择或开发验证筛选。G2从同一文字反思经真实模型请求转为具体步骤、必要条件、例外、依赖，再在与形成表隔离的开发表上验证。不能只给G2修公共工具或强化公共系统规则。

开发期间可以以**unpublished experimental candidate**形式提供草稿，记录“这是受控实验候选，不是已确认知识”，供公开开发任务检验。它不进入KnowledgeStore正式已发布检索，不改变原卡ACL，也不代表已审核。最终G1/G2及消融只能使用按实际授权程序发布的固定经验池；未收到新卡批准时保留pending，禁止用旧卡授权替新卡签字。程序验证、开发助手检查、课程项目实际审核、独立专家语义复核分别登记。

|比较|唯一新增处理|不可随比较改变|
|---|---|---|
|G0→G1|低优先级提供基础审核后的模型文字|公共模型、RAG、工具、任务、规则及单题预算|
|G1→G2|条件化表达、适用选择、独立开发验证这一组合|事实核验责任；G1不是可被跳过权限/来源检查的特权通道|
|G2→A_NOSELECT|去掉新增任务条件选择；固定同数量经验|正式状态、ACL、来源完整性及基本适用要求|
|G2→B_NOVAL|不应用新增开发验证筛选|同一基础审核池、适用选择、ACL及来源检查|

G1/G2主对照检验的是整个经验处理组合；不是结构表达、选择和筛选三个部件已各自因果分离。消融包或后续执行完全相同，要报告未形成有效干预。最终测试不在线修改经验；未发布、无匹配及无法可靠判断语义分别保留状态。

## STACKFEED：借鉴反馈责任定位与修订

STACKFEED把资料配置当搜索状态：集中critic根据外部反馈定位责任文档、聚合问题，文档actor执行“Edit Chunk”“Add Chunk”“Delete Chunk”，MCTS比较候选资料状态。研究对象主要是修订RAG资料，而非反思卡检索；其正确性依赖外部反馈，不能仅靠批评模型认定。固定原文§4与附录A.1、A.7提供流程和提示。[原方法](https://arxiv.org/html/2410.10584v2#S4)

本项目只借鉴：先把真实问题绑定原文/工具和来源版本；合并有依据的重复问题；生成针对问题的候选建议；保存修订原因和开发验证结果。原始资料不可变，改进保存为新版本或候选卡。现有RAG未被提前认定为错误；检索失败、读取错误、计算错误与经验误用分别定位。**没有实现MCTS、文档级多actor、COMA梯度训练、作者整套prompt或原基准成绩。**作者页面和论文中未找到可核实官方repo，故实现版本字段为null并说明，不能用猜测填commit。

## LongMemEval：只作为范围与隔离参考

LongMemEval将记忆过程分为“indexing, retrieval, reading”，分别研究存储内容、检索条件和阅读。它的官方任务涵盖跨会话信息、时间、更新、拒答；oracle已给相关历史，不是完整检索测试。TabFact本轮只能检验表格说法和方法迁移，不能顺带声称已验证事实更新。[§3–4固定原文](https://arxiv.org/html/2410.10813v2#S4)

官方[run_generation.py](https://github.com/xiaowu0162/LongMemEval/blob/9e0b455f4ef0e2ab8f2e582289761153549043fc/src/generation/run_generation.py#L177)177–191在生成prompt前移除`has_answer`；但358行会打印answer，不能直接把作者生成日志喂给本项目反思。将来接入应另做白名单：模型只读取历史`role/content`、合法ID和时间、问题，不读取`answer`、`answer_session_ids`、`has_answer`或评分结果。

官方[evaluate_qa.py](https://github.com/xiaowu0162/LongMemEval/blob/9e0b455f4ef0e2ab8f2e582289761153549043fc/src/evaluation/evaluate_qa.py#L24)24–48为不同任务定义答案比较提示；100–119评估端给评分模型参考答案。该judge是评分器，不是执行Agent或反思模型。官方[eval_utils.py](https://github.com/xiaowu0162/LongMemEval/blob/9e0b455f4ef0e2ab8f2e582289761153549043fc/src/retrieval/eval_utils.py#L24)24–30分别返回找任一/全部支持项和NDCG；不能把Recall_any改名为所有事实已正确使用。

本轮未运行LongMemEval、未使用oracle作为TabFact成绩，也未使用它为审批/权限工程检查背书。

## 与现有工程的对应及可声称范围

已有`agent.py`执行模型与受限工具循环，`benchmark_tools.py`提供原表及确定性操作，`context_projection.py`保存实际模型视图；`knowledge_store.py`和`knowledge_tools.py`维持发布状态、ACL、来源依赖；`knowledge_usage_v3.py`分开查询、提供及操作观察。本轮新增实现与真实状态由验收报告登记：

|本轮模块|职责|完成证据|
|---|---|---|
|experience_data.py|官方表分组、固定选样、模型与标签隔离|实际manifest、标签隔离检查及原ID映射|
|experience_methods.py|模型文字/条件步骤、内容检查、选择及采用|实际生成输出、内容检查、合同与来源日志|
|experience_input.py|共同Agent的低优先级辅助包白名单|每组实际送入模型的包与hash|
|experience_experiment.py|独立预算、形成、开发、审核、冻结与最终对照|真实请求和逐题结果；未执行不能填分数|
|experience_ui.py|原应用中展示过程、状态、证据和比较|实际页面验收；页面本身不证明有效|

以上文件在本说明撰写时处于增量实施阶段，表中是职责与所需证据，不是已运行声明。代码是否完成、实际请求数、已发布池及最终分数以本轮验收记录为准。

本轮方案预登记形成12、开发12、正式测试50个独立公开表任务；数量不是已完成成绩。预算和公平参数以SPEC及独立账本为准。形成、开发选择、实际审核、检索、模型输入、具体执行、答案正确和重复错误各有独立记录。完整执行步骤不证明语义正确；一次答对不证明因果；没有独立语义复核时保留待核。开发收益、公开受限测试效果、旧题回归、评分器改变、模拟工程检查不得合成一个“知识库准确率提升”。

最终结论应依据实际逐题配对结果回答：条件选择是否真正改变输入；开发筛选是否排除有害经验；在哪些任务正确数/重复错误/成本改变；还有哪些未审核、无干预或未证明。没有数据时，结论应写未验证，不能用论文作者的成功代替本项目结果。
