# ev-v1 真实开发记录与案例分析

本报告读取 formation-runs-v1、development-v1、development-v2 和三组 candidate-validation 的已保存真实记录，分析截止口径为 [candidate-validation.public.json](../../artifacts/public_benchmark/ev-v1/candidate-validation.public.json) 中的累计账本。两轮开发使用同一批 12 道题；额外六次候选补查对应其中 4 道原题，没有增加独立开发样本，也没有形成新的未见测试成绩。

已经观察到：共同基线 G0 在两轮开发均为 12/12；文字反思 G1 也为 12/12；结构经验 G2 第一轮为 2/12，改为单份编码后第二轮为 8/12。三条候选得到“开发兼容”的保留决定，全部候选相对复用基线的错变对仍为 0。开发兼容说明在规定的少量开发曝光中未出现配对退步并满足步骤观察门槛，不能据此宣称正确率提高。最终冻结测试的成绩不在本报告中。

## 可以直接复核的文件

数字以逐题文件为依据，阶段汇总便于回看；旧版本和失败均保留。

|材料|提供的证据|
|---|---|
|[analysis.public.json](../../artifacts/public_benchmark/ev-v1/analysis.public.json)|形成及两轮开发的固定分母、真实运行资格、四格、区间、成本、实际输入和错误统计|
|[formation-runs-v1/summary](../../artifacts/public_benchmark/ev-v1/formation-runs-v1/summary.public.json)|12 道形成题的真实 G0 结果与记录|
|[formation-v2](../../artifacts/public_benchmark/ev-v1/formation-v2/experiences.public.json)、[formation-v3](../../artifacts/public_benchmark/ev-v1/formation-v3/experiences.public.json)|原生成输出、旧拒绝、新程序复核；v3 没有新增模型请求|
|[development-v1/summary](../../artifacts/public_benchmark/ev-v1/development-v1/summary.public.json)、[development-v2/summary](../../artifacts/public_benchmark/ev-v1/development-v2/summary.public.json)|两轮同题四组对照；不能拼成 24 道独立开发题|
|[candidate-validation-plan](../../artifacts/public_benchmark/ev-v1/candidate-validation-plan.public.json)|每卡前两道词法适用且原表不同的开发题；选择不读取官方对错；基线复用且非同步|
|[candidate-validation](../../artifacts/public_benchmark/ev-v1/candidate-validation.public.json)|额外六次真实执行与当时累计预算|
|[candidate-selection](../../artifacts/public_benchmark/ev-v1/development-v2-candidate-selection.public.json)|按原任务去重后的三条兼容保留、一条观察到损害而拒绝|
|[approval](../../artifacts/public_benchmark/ev-v1/approval.public.json)|后续用户只批准后三条；课程实验发布与效果判断分别记录|

真实结果要求 result.mode=live_agent、正整数 model_calls 和 score.actual_live_execution=true；本报告没有把 contract_test 或离线程序测试计入模型成绩。官方二分类正确与引用语义支持是两个检查，当前 citation_semantic_support 仍需独立复核。分析方法见 [analysis-protocol](analysis-protocol.md)。

## 形成了什么经验，程序审查改了什么

12 道形成题均答对，36 次模型请求、31 次工具调用、91,111 个已报告 token，累计单题耗时 60.922 秒。训练/形成题用于提取方法，不能据此填写正式测试准确率。原表身份、CSV 哈希和标签隔离按已登记的数据协议保留。

四条方法来自四道实际形成任务。它们的主题和当前开发证据如下；ID 用于精确定位，简称只为阅读方便。

|简称与完整 ID|实际模型形成的主题|第二轮常规开发曝光|补查后决定|
|---|---|---:|---|
|C0：knowledge_a603f57d0f374b409480be87dcf821a8|先识别复合比分和实体/列，再比较|11 道，0 改善、4 退步|reject_observed_harm；没有进入 G2 保留池|
|C1：knowledge_1120c8ae0b7a4e78a5a37930c724483e|列绑定、精确/部分匹配及条件行证据|0 道|两道去重开发题，0 改善、0 退步；retain_dev_compatible|
|C2：knowledge_b719944726ee414db13e5e826fbfa14e|过滤计数与“只有一个”等排他性说法|1 道|两道去重开发题，0 改善、0 退步；retain_dev_compatible|
|C3：knowledge_6ff9b035298b4fec81921f74ef301e5b|过滤计数、选中行与报告一致性|0 道|两道去重开发题，0 改善、0 退步；retain_dev_compatible|

四条均有真实 raw 反思和后续结构化请求。按 v3 proposal 引用的生成文件路径去重，是 8 个真实完成请求、47,961 token、26.468 秒；其中 C0 的 raw 来自早期 formation/generation-0-raw，后来复用原输出。v3 proposal 引用的这 8 个文件 SHA-256 均与保存字段一致。复用旧输出不算一次新的模型调用。

最初辅助形成上限下，完整反馈过长使多数请求没有发出。formation-v2 在同案例上调整辅助生成接口的预留上限，核验 Agent 单题预算没有改变。v2 四个输出全部被旧程序审查拒绝：C0/C2 为 invalid_reflection_schema；C1 有 scoring_metadata_text 和 unverified_grounding_event_ids；C3 为 unverified_grounding_event_ids。形成 v3 针对步骤例外的可选字段、否定语境的标签词检查和公开最终报告事件引用兼容性修正，再审核同一份输出，四条通过程序检查；model_output_changed=false、new_model_calls=0。

因此，v2 的零通过变为 v3 的四条草稿，是程序检查规则变化。它没有展示模型重新生成了更好的方法，也没有提高任何逐题准确率。四条方法仍需检验迁移范围；模型反思中的“不适用条件”并非已经完成的语义审核。

## 两轮开发的固定分母结果

每轮四组各 12 次真实 Agent 执行。预算中止、完成但答错均留在 12 的分母中。两轮没有运行 B_NOVAL 开发组，本报告不给该组开发分数。

|轮次|组|正确数/固定题数|取得有效二分类预测|预算中止|完成但答错|
|---|---|---:|---:|---:|---:|
|development-v1|G0|12/12|12|0|0|
|development-v1|G1|12/12|12|0|0|
|development-v1|G2|2/12|3|9|1|
|development-v1|A_NOSELECT|3/12|4|8|1|
|development-v2|G0|12/12|12|0|0|
|development-v2|G1|12/12|12|0|0|
|development-v2|G2|8/12|8|4|0|
|development-v2|A_NOSELECT|6/12|6|6|0|

第一轮 G1→G2 四格为“两组都对 2、都错 0、G1 错而 G2 对 0、G1 对而 G2 错 10”。第二轮为“都对 8、都错 0、改善 0、退步 4”。实际结果显示开发阶段的结构经验组更容易无法完成最终报告，尚未超过共同基线或文字反思组。

第二轮 G1→G2 的差值为 -4/12；固定 seed=20261006、10,000 次配对 bootstrap 区间为 [-7/12,-1/12]，exact McNemar p=0.125。第一轮相应退步 10 道，p=0.001953125。两种统计方法的假设与构造不同，小样本结果不能被挑选成想要的结论；这些未校正、多次开发比较属于探索性分析。p 不显著不等于两组等效，第一轮较小的 p 也不证明所有结构经验都会造成损害。

G0/G1 全对存在天花板：这批 12 题没有可以被经验“救回来”的基线错误，错变对为 0 不足以单独判定所有经验无用；观察到的退步仍需完整保留。12/12 的 Wilson 95% 区间约为 [0.758,1.000]，不是总体正确率已达 100% 的证明。G0/G1 的配对 bootstrap [0,0] 只反映这 12 道已选题没有差异，不能作为总体等效证据。样本为完整小表、单一基础模型、单次执行，也限制向真实企业年报任务推广。

## 案例一：工具比较失败，任务最后答对

形成题为“geelong scored 1.03 more points than its away opponent richmond”，原表 2-10746200-16.html.csv。

[formation 2-G0](../../artifacts/public_benchmark/ev-v1/formation-runs-v1/records/2-G0.json) 中，事件 9 读到完整原表；事件 16 对第 4、6 行 away team score 做 compare，返回 invalid_tool_input，明确提示单元格不是无歧义数字。原始比分类似“15.13 (103)”与“10.14 (74)”，工具拒绝把它们直接当普通小数。随后事件 18、20 读取行证据。最终报告为 refuted，与官方标签一致，3 次模型请求、4 次工具调用、7,460 token。

原表第 4 行的 Geelong 对手是 Carlton，第 6 行 Richmond 对手是 Essendon。最终报告利用这些实体关系否定原句；它没有伪造一次成功的数值比较。日志支持“工具参数/单元格格式不满足计算条件，Agent 后续继续查原行并给出正确二分类”，也支持需要保留复合数值的语境。日志不支持“该次工具错误导致任务答错”，因为本题最终正确；也不支持“C0 已经修复跨表类似错误”，因为这次成功发生在经验形成之前。

## 案例二：长经验包让最后报告被预算门拦住

开发题 2-10809157-17.html.csv 的说法是 Hawthorn 在 Glenferrie Oval 对 North Melbourne 得到“22.12 (144)”。原表第 2 行可直接核对。

第一轮 [0-G2](../../artifacts/public_benchmark/ev-v1/development-v1/records/0-G2.json) 真实收到 C0，包约 6,601 字符。事件 10 完整读表，事件 17 读对应行，工具均成功。第三次请求之前，事件 19 的预算记录为：已报告 token=7,325，下一次保守预留=14,860，两者合计 22,185，超过共同上限 20,000，admitted=false。结果为 budget_exhausted，report=null，按固定分母算未答对。

第二轮 [0-G2](../../artifacts/public_benchmark/ev-v1/development-v2/records/0-G2.json) 采用 single_copy_structured_v2，包约 3,877 字符。末次请求前的记录为 6,165+12,120=18,285，admitted=true。Agent 用同一原行给出 entailed，与官方标签一致；实际总 token=9,215。

两个配置中的基础 Agent 源码哈希相同，模型、工具、RAG、单题预算和 profile 相同；编码记录与实际包显示主要改动为去掉 text 与独立 steps 中重复传送的步骤/条件。日志直接支持“第一轮末次调用因预留超限没有发送，缩短包后本次末次调用获准”。7,325 没有达到 20,000 并不矛盾：门检查的是已用量加下一请求的保守预留，预留按 existing_character_upper_reservation_v1 估计，不是供应商精确 token 预测。

这类记录说明工程可执行性受到上下文长度影响。第二轮 G2 2/12→8/12 是同题开发和编码修订的观察，不能把它宣传为在新的未见题上提高了 50 个百分点，也不能把所有失败都归因于重复编码。

## 案例三：已经读到正确事实，最后标签却与解释矛盾

开发题 1-17085981-2.html.csv 的说法是 Petrik Sander 在 2009 年 4 月辞职。原表第 11 行给出 outgoing manager=Petrik Sander、date of vacancy=5 May 2009；第 8 行 14 April 2009 对应另一个人。

第一轮 [3-G2](../../artifacts/public_benchmark/ev-v1/development-v1/records/3-G2.json) 完整读表后，最终解释已经写清“May 2009，而非 April”，还指出 April 那一行是另一个人，却保存 prediction=entailed。因此它是完成但答错的一题，2 次模型请求、1 次工具调用、6,808 token。

这里可直接定位为公开报告内的二分类标签与解释不一致；原表已经读取，解释也定位到正确日期。日志没有支持“资料检索不到”这个原因。现有程序来源检查没有把解释的含义转成确定性的标签一致性保证，语义检查缺口需独立记录。不能仅凭一次同时提供 C0 就断言 C0 造成该矛盾。

同题 [第一轮 3-G0](../../artifacts/public_benchmark/ev-v1/development-v1/records/3-G0.json) 还按 outgoing manager 精确过滤，得到第 11 行并给出 refuted。第二轮 [3-G2](../../artifacts/public_benchmark/ev-v1/development-v2/records/3-G2.json) 读了第 11、4 行，但末次预留为 6,419+13,650=20,069，超过上限而中止。第二轮没有最终预测，不能把它写成“该语义矛盾已经被经验纠正”。两轮失败类型分别保留。

## 案例四：相同经验输入，消融组仍出现不同轨迹

第二轮 [10-G2](../../artifacts/public_benchmark/ev-v1/development-v2/records/10-G2.json) 与 [10-A_NOSELECT](../../artifacts/public_benchmark/ev-v1/development-v2/records/10-A_NOSELECT.json) 都核验“Glenferrie Oval 比 Western Oval 少 50 位观众”，原表 2-10788451-11.html.csv。

提供回执、包哈希和随后 model_input 显示两组实际收到完全相同的 C0 方法包。G2 完整读表后直接 compare 第 1、2 行 crowd，返回 14,900、14,150，difference=750、relation=gt；它的末次请求获准，给出正确的 refuted。A_NOSELECT 额外读了两次行证据，再调用同样的 compare 并得到相同数值，工具都成功；末次 6,321+13,883=20,204 被拦，没有最终报告。

日志支持两组的额外读取、上下文增长和预算状态不同。该题没有选择器造成的方法输入差异，不能把 G2 的成功归因于条件选择。即使温度为零，一次执行的轨迹也不保证相同；当前日志无法独立确定提供方不确定性或其他具体原因。

全轮 A/G2 实际方法变化只有 1/12，另 11/12 相同。唯一变化是排他性说法题 2-15502952-15.html.csv：G2 提供 C2，A 提供 C0，数量均为一条。第一轮该题 G2 预算中止而 A 正确；第二轮 G2 正确而 A 预算中止。可以报告这一个实际干预案例及其各轮轨迹，无法把 A/G2 的整体正确数差解释为选择器的可靠因果效应。B/G2 的最终消融须依据实际新记录再判断，本报告没有补填该对照。

## 案例五：读到混合单元格后，数值工具错误仍需复核

开发题 1-27734577-8.html.csv 要核验 Atlanta Hawks 一月最低上座数为 11,472。location attendance 将场馆名和观众数放在同一单元格。

第二轮 [7-G0](../../artifacts/public_benchmark/ev-v1/development-v2/records/7-G0.json) 的 min 调用在事件 16 返回 invalid_tool_input；最终报告明确说明使用完整原表的直接检查，给出正确 entailed。[7-G2](../../artifacts/public_benchmark/ev-v1/development-v2/records/7-G2.json) 收到 C0 后仍对同列执行 min，在事件 17 得到相同明确错误，随后末次预留超限中止。

实际证据显示提供该经验后仍出现同种混合单元格计算错误。它可以登记为同题复发/未观察到避免，但语义是否真正采用该经验待复核。按本研究“跨不同原表、相同 operation+明确 error code”的独立重复定义，该 min 错误只在同一原表出现；两轮重跑和不同组的多次调用不能算新的独立错误题。各阶段该模式的独立重复数为 0 也不表示错误被消除。C0 形成时的 compare 与这里的 min 是不同 operation，不能混为同一结构错误模式。

## 六次候选补查具体支持什么

规则先保存于 candidate-validation-plan，再执行；每条候选取固定开发清单中前两道词法适用、原表不同的任务，不根据正确与否换题。G0 复用 development-v2 的旧结果，模型和共同配置相同，基线没有在补查时同步重跑。

|候选|实际补查文件与原表|结果|观察到具体步骤的数量|
|---|---|---|---|
|C1|[validation-1/0](../../artifacts/public_benchmark/ev-v1/candidate-validation-1/records/0-G2.json)：2-10809157-17；[validation-1/1](../../artifacts/public_benchmark/ev-v1/candidate-validation-1/records/1-G2.json)：2-11025881-3|2/2，与复用 G0 均一致|1、2，至少两步的题数为 1|
|C2|[validation-2/5](../../artifacts/public_benchmark/ev-v1/candidate-validation-2/records/5-G2.json)：2-15502952-15；[validation-2/6](../../artifacts/public_benchmark/ev-v1/candidate-validation-2/records/6-G2.json)：2-10289926-15|2/2，与复用 G0 均一致|2、2，至少两步的题数为 2|
|C3|[validation-3/0](../../artifacts/public_benchmark/ev-v1/candidate-validation-3/records/0-G2.json)：2-10809157-17；[validation-3/1](../../artifacts/public_benchmark/ev-v1/candidate-validation-3/records/1-G2.json)：2-11025881-3|2/2，与复用 G0 均一致|1、2，至少两步的题数为 1|

C1/C3 复用同两张原表，六次执行总共覆盖 4 道原开发题。C2 的第 5 题在第二轮常规开发已经曝光，因此该卡常规加补查共有三次运行、两个不同原任务；去重后仍为两道，不能当三道独立题。每卡两个不同原表与形成表分离，只说明有少量跨表曝光，没有完成独立未见测试。

六份记录均有真实提供回执和实际请求，可观察步骤均为 partial_observable_steps。比如 C2 有六个要求步骤，两题仅观察到 read_full_table 和 bind_columns；aggregate、compare 与 check_report_consistency 等没有完整动作证据。答对并不证明完整执行了这条方法，更不证明方法造成答对。C3 的“count”题材包含 general 触发，能够被提供给直接比分事实核验题；词法适用与方法真正适用仍是待证问题。

补查后 C1/C2/C3 满足原门槛“至少两道去重适用开发题、至少一题观察到两个具体步骤、没有配对损害”，故保留为 retain_dev_compatible；没有放宽门槛。C0 原 11 道曝光的 4 道退步保留，继续拒绝。所有候选错变对为 0，兼容性保留不能写成增益。

## 成本：单次阶段与累计账本分开看

下表从实际结果计数器、provider usage 和记录耗时汇总；模型调用与已保存 model_input 数在形成/两轮开发中一致。耗时为每次运行保存的 elapsed_seconds 之和，不能直接当用户端等待时间、收费账单或并行墙钟时间。费用没有核验价格，保持 unknown/null。

|阶段/组|Agent 次数|模型请求|工具调用|已报告 token|运行耗时合计（秒）|
|---|---:|---:|---:|---:|---:|
|形成 G0|12|36|31|91,111|60.922|
|反思及结构生成（含复用的 raw 原请求）|0|8|0|47,961|26.468|
|dev-v1 G0|12|36|31|87,946|56.031|
|dev-v1 G1|12|36|34|107,290|56.641|
|dev-v1 G2|12|24|27|87,995|39.780|
|dev-v1 A|12|24|25|87,688|43.468|
|dev-v2 G0|12|36|29|87,673|59.688|
|dev-v2 G1|12|36|29|104,875|58.843|
|dev-v2 G2|12|32|30|102,197|50.736|
|dev-v2 A|12|30|34|96,065|49.093|
|candidate-validation-1|2|6|4|17,481|9.375|
|candidate-validation-2|2|6|6|19,304|9.125|
|candidate-validation-3|2|6|4|17,071|8.109|
|上述记录累计|114|316|284|954,657|528.279|

六次补查本身的成本是 18 次模型请求、14 次工具调用、53,856 token、26.609 秒。candidate-validation.public.json 中的 114 Agent /316 calls /954,657 tokens 是到该回执时的整个实验累计，不能写成补查六次单独消耗。账本 reservation 中的 578 calls 与 2,572,000 tokens 是预留量，不是实际用量；completed=95 与 budget_exhausted=27 的 reservation 状态合计 122，还包含 8 次辅助形成请求，不能说 122 次 Agent。

G1 正确数持平，token 比 G0 第一轮多约 22.0%，第二轮多约 19.6%。第二轮 G2 token 比 G0 多约 16.6%，仍有 4 次无法产出报告。第一轮 G2 请求少、耗时短有大量提前中止的原因，不能写成等质量的效率提高。上述百分比只比较同轮固定 12 题，不含候选形成、人审和测试后续成本。

## 已支持的判断与下一步待证问题

现有日志足以支持：模型形成了真实有来源的反思；程序审查与模型成果需要分开；经验包真的进入了请求；重复结构编码和保守预留门在多个失败中直接可见；某些完成报告存在预测/解释矛盾；有限开发筛选排除了观察到损害的候选并保留三条兼容候选。这些是已发生的工程与开发观察。

尚需新的证据才能回答：三条保留经验能否在冻结的原定新表上改善正确率；是否避免跨原表相同结构错误；词法触发中的 general 是否造成过宽提供；模型是否完整且语义正确地采用方法；旧知识更新后如何复核。当前 TabFact 开发对照没有验证企业年报中的时效更新，也没有自动判定语义重复错误下降。可以把上下文压缩、标签/解释一致性检查和选择器语义核对登记为下一研究版本的假设，冻结测试期间保持现行配置和经验，不能边看最终答案边改。

后续 approval.public.json 已记录用户只批准 C1/C2/C3，三条在独立 ev-v1 实验库 published/version=2，审核时间为 2026-10-06 02:32:58–59 UTC；C0 保持草稿。该授权允许限定范围的课程实验使用，不是独立专家复核或效果保证。最终结果应另读实际 final-v1 配置、冻结、逐题记录和对应分析；本报告保留开发截止的全部成功、失败及成本，不把计划 50 道或消融子集数量填成已经完成的成绩。
