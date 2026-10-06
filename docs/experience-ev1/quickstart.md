# ev-v1：组员上手与复现说明

本项目研究的是：原始证据有没有整理正确，Agent 有没有正确核验，以及从实际任务形成的经验怎样经过验证、审核并用于新任务。企业财务资料是保留的应用场景；本轮使用官方 TabFact 表格说法研究方法迁移，不把项目改成企业报告生成器。

本文对应 [本轮 SPEC](../../SPEC-experience-ev1.md)、[方法合同](method-contract.md)、[论文对应](paper-adaptation.md)。运行结果以 `artifacts/public_benchmark/ev-v1` 中实际保存的配置、逐题记录和汇总为准；本文中的 12/12/50、320 次等是固定协议与执行计划，不是预填成绩。

## 先看页面，不必重新跑模型

在 PowerShell 中进入原项目，使用已有环境：

```powershell
Set-Location -LiteralPath 'D:\大四上实验课'
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

浏览器打开 `http://127.0.0.1:8501`，选择第 12 页“经验形成与条件复用”。该研究页是只读回放，不会自动调用接口、批准卡片或读取私有数据库。其他页面仍保留来源目录、知识核验、RAG 质量、知识沉淀和历史实验入口。

新研究页展示完整原表和说法、真实反馈与草稿、开发决定、实际审核、冻结信息、逐题记录、配对结果与成本。记录按每页 20 条选择，一次只展开一条任务和一条实际事件。没有产物时页面写明未运行或待核，不展示预设正确率。

首次取得一个新代码副本时，按根目录 README 使用锁定依赖安装；已有 `.venv` 可用时直接复用，不重新安装整套系统：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock.txt
.\.venv\Scripts\python.exe -m pip install -e . --no-deps
```

## 两条信息路径要分清

模型执行端读取 `data/public_benchmark/ev-v1/tasks` 的原始说法，以及 `corpus/tables` 与登记的原始 CSV。每张表保留表头、全部单元格、源地址、原表 ID、上游提交和 SHA256。

评估端单独读取 `evaluator` 的官方二分类标签。模型、工具、经验选择和反思反馈都不读取这些标签。页面只展示执行结束后评估器保存的结果；这些结果不会通过研究页送回模型。

TabFact 的官方标签是 `1=entailed`、`0=refuted`。本轮保留官方英文说法和完整小表，不翻译、不删行、不改题。官方训练划分取 12 表，官方验证划分取 12 表，官方测试划分取 50 表，各自按预声明规则做类别均衡。旧 pb-v1/pb-v2 的 21 张表排除；每表只取一个原句，表哈希及规范化标题也检查跨阶段重复。语义相关的不同表事实不能因此宣称全部独立。

这是官方划分中的受限子集，不是完整 TabFact 排行榜成绩。企业资料、工程模拟和 TabFact 成绩分开解释。

## 比较组分别增加什么

|组别|当前任务的共同能力|额外提供的经验|
|---|---|---|
|G0|现有 V 单核验 Agent、RAG、表格读取与确定性操作|无跨任务经验|
|G1|与 G0 相同|实际模型形成的原始反思文字，按固定顺序最多一条|
|G2|与 G0 相同|同源条件化经验，按任务选择，并使用开发验证保留池|
|A_NOSELECT|与 G2 相同|移除新增任务条件选择；保持与 G2 相同数量，权限、来源与审核仍保留|
|B_NOVAL|与 G2 相同|不使用新增开发验证筛选，仍保留任务选择与基础审核|

当前策略是 `program_prefetch`：程序依据公开任务说法和表头选择经验，再作为普通辅助消息给 Agent。这不是 Agent 自主检索发现经验，也不把经验当系统指令或当前答案。Agent 仍须读当前原表。

开发阶段提供的经验明确是 **unpublished experimental candidate**，状态仍为草稿。开发试用不会修改正式发布状态。最终五组使用实际授权审核后的固定快照；旧版本方法卡的批准不能替新卡批准。程序检查、开发助手检查、实际课程审核、独立专家审核分别记录。

## 脚本按依赖顺序运行

先查看参数，不会调用模型：

```powershell
.\.venv\Scripts\python.exe scripts/prepare_experience_data.py --help
.\.venv\Scripts\python.exe scripts/run_experience_experiment.py --help
```

以下是阶段入口。每个写入阶段都拒绝覆盖既有输出；本机已经有的数据和运行记录应直接查看。不要删除旧目录重跑，也不要把换题、续跑旧账本当作独立新实验。

|顺序|入口|作用与前提|
|---|---|---|
|1|`prepare_experience_data.py`|首次建立固定来源和新划分；本轮资料已存在时不重跑|
|2|`run_experience_experiment.py formation-runs`|12 个训练 G0 真实执行，逐题新会话|
|3|`run_experience_experiment.py form`|依据真实训练日志，最多四组“模型文字→模型条件步骤”；最多八次额外生成请求|
|3 后|`run_experience_experiment.py revalidate`|以修正后的程序检查重评 v1/v2 原输出，另存 formation-v3；不新增模型调用|
|4|`run_experience_experiment.py development`|第一轮 12 个验证任务 × G0/G1 草稿/G2 草稿/A 草稿；原 48 条记录保留|
|4 后|`run_experience_experiment.py development --development-phase development-v2`|同 12 题四组，修正重复经验编码后的第二轮，另存新目录|
|4 补查|`run_experience_experiment.py validate-candidates`|对曝光不足的三张草稿各取两道原开发适用题，最多六次；G0复用旧基线|
|5|`run_experience_experiment.py decision --development-phase development-v2`|按第二轮记录开发保留、拒绝、无结论及理由；不发布|
|6|`run_experience_experiment.py approve`|真实审核者阅读具体卡片与开发依据后操作；必须登记 ID、审核人、理由和真实授权|
|7|`run_experience_experiment.py freeze`|审核通过后冻结代码、提示词、模型、资料、标签哈希、经验池与评分器|
|8|`run_experience_experiment.py final`|主对照 G0/G1/G2 各 50；A/B 各预定 28（14/14）；正式阶段不能依据评分修改经验|
|9|`run_experience_experiment.py analysis`|另存配对、成本、不确定性与待核分析；拒绝覆盖旧分析|

`approve` 的 CLI 需要 `--ids`、`--reviewer`、`--reason`、`--authorization` 和 `--human-confirmed`。这些字段记录实际审核行为，不是审核已经发生的自动证明。尚未获得针对新卡的真实批准时，保存待核材料，停止正式多组测试，不能填假姓名或照抄旧授权。

本轮形成 v1 的完整反馈超过初始保守输入预留，因此只有一个 raw 请求实际完成，零张卡。形成 v2 保留同四个案例，复用已完成的 raw，辅助生成预留改为 4 万 token；Agent 单题和全局额度没有增加。新的显式入口为：

```powershell
.\.venv\Scripts\python.exe scripts/run_experience_experiment.py form --formation-version formation-v2
```

这条命令也是一次性追加输出，本机已生成时不重跑。`formation-registry.public.json` 登记活动版本；页面可切回 v1 查看失败。历史 v2 四组生成均被内容/结构检查拒绝，当时为零卡；旧拒绝记录继续保留。随后 v3 复用原输出修正程序审查，产生四张草稿，不篡改旧生成。

程序检查进一步定位了可选步骤例外、否定语境里的标签词和公开最终报告事件等兼容问题，提供独立重评入口：

```powershell
.\.venv\Scripts\python.exe scripts/run_experience_experiment.py revalidate
```

它复用已存在的实际模型输出，保存 `formation-v3` 新审查和旧审查引用，声明 `model_output_changed=false`、`new_model_calls=0`。旧 v1/v2 拒绝不删除，v2/v3 的不可变 registry 也保留。重评通过数只能解释为程序审查规则修正，不能当作 Agent 正确率提高或模型自己重新学会了方法。此后开发验证和针对三张卡的真实课程审核已完成，独立专家及语义复核仍待核。

实际 v3 程序重评形成四张草稿、零拒绝，新模型调用为零，形成时尚未审核。后续用户已实际批准后三张并由程序发布为版本2；首卡仍是草稿。第一开发轮定位了结构化经验在 `text` 与 `steps` 的重复编码，以及多题无法在2万token上限内取得最后回答的问题。第二轮只改结构化输入为单份编码，公共Agent、评分、题目、模型与预算保持相同；两轮失败均保留。开发循环有限为两轮，不无限追分。

第二轮真实成绩已保存：G0/G1各12/12，G2为8/12，A为6/12。混合检索中四卡在G2实际曝光11、0、1、0题，原筛选没有保留卡；未曝光不能证明该卡无用。固定补查现已实际完成：后三张各在两道原开发适用题得到2/2，G0复用 dev-v2 同配置旧记录，三个候选的错变对都为0。六次补查涉及四道原开发题，重复题不算新增独立样本，不能说完成六道新测试。

补查后保留 `knowledge_1120…`、`knowledge_b719…`、`knowledge_6ff9…` 为 **retain_dev_compatible**。用户已针对三张实际批准，程序发布版本2；首卡 `knowledge_a603…` 有4道配对变坏且未获批准，任何最终组都不能读取。保留或发布不能声称提高正确率。独立专家和语义审核仍pending；冻结与全部206次最终真实执行已完成，完整ID和结果见selection、approval、freeze和final记录。

最终G1按固定顺序提供获批池第一张1120的raw反思；G2在获批的同三张条件化方法中选择。开发G1此前使用四张未发布草稿池，与最终三张获批池不同，不能把两阶段分数变化直接叫作优化。B_NOVAL的基础审核池与G2开发保留池恰好都是这三张，筛选消融没有形成有效池变化；保留原28题计划和实际重复观察，不能把分数差归因于开发筛选。

冻结ID为 `30ffb25ac74baf085ee395256bcbf22f0f55dda91c2cac114577f6dd7d633381`。正式期间未按评分修改源码、提示词、工具、预算或卡片；后续同题修复只算回归，新独立结论须新数据和授权版本。

最终主对照官方二分类结果：

|组别|正确/固定分母|有效预测覆盖|单题预算终止|模型请求|工具调用|已报告token|
|---|---|---|---|---|---|---|
|G0|42/50（84%）|46/50|1|150|126|380,488|
|G1|40/50（80%）|45/50|3|147|130|443,686|
|G2|36/50（72%）|39/50|10|140|130|444,003|

G2比G1低8个百分点，比G0低12个百分点，未证明经验处理提高正确率。失败与拒答留在50题分母内；提供经验、步骤执行和语义正确仍分开。

同28题子集G0/G1/G2分别24/28、23/28、21/28；A22/28、B21/28。A仅5/28题实际经验内容变化，23题无干预；B0/28变化，不能据成绩检验筛选效益。配对区间及失败分析见[研究更新](research-update.md)和 `analysis-final.public.json`。

本轮实际总账为320次Agent、910次模型请求、2,720,800个报告token；预留1608请求、6,692,000token。金额未知。以上是官方划分的受限小表单轮，不是全榜或全部企业知识库效果。

最终组别的任务清单从 `configuration.group_task_ids[group]` 读取。为了在原额度内完成六次补查，消融子集由30改为28，固定测试顺序中两类别各14，原30题计划保留、新计划在测试前登记。未安排的另外22题不是运行失败；A/B与G2在同一28题上配对，不与G2的50题总体均值直接混比。

已批准的池可以包含开发未保留但通过基础审核的卡，以供 G1/B 消融；G2/A 仅使用获批且开发保留的子集。若没有卡通过开发保留，必须报告该事实，不能临时改标准补出“有效经验”。

新一轮实验需要共同的新版本、明确预算和协议。执行器目前固定为 `ev-v1`，只给数据脚本更换 `--version` 并不能自动建立公平的新研究版本。

## 配置与预算

连接参数位于本机 `config/model.json`，密钥从配置指定的环境变量读取，本轮名称为 `ENTERPRISE_AGENT_API_KEY`。密钥不能写进代码、实验报告或 Git；CLI 会检查所配置的用户环境变量。页面回放不需要重新发送模型请求。

本轮独立硬上限为 **320 次 Agent、1800 次模型请求、700 万 token**。计划为形成12、两轮开发96、候选补查6、最终主对照150加消融56，共 **320次 Agent**；经验生成仍最多8次单独请求。没有增加全局额度。按320次 Agent各预留2万，加形成请求已预留29.2万，最大计划预留 **669.2万token**。旧310/318方案保留为历史计划；预算是上限，不保证都执行。

每个 Agent 的公共上限是 5 次模型请求、18 次工具调用、2 万 token、120 秒，输出上限 900 token，单请求 30 秒，不自动重试。形成 v1 每次生成预留 1.2 万 token，v2 因完整反馈大小改为 4 万；总实际形成请求仍最多八次，已完成 raw 被复用。失败预留不释放；未知用量保守计入账本，不按零收费。未核实价格时金额为 `null`。

```powershell
.\.venv\Scripts\python.exe scripts/run_experience_experiment.py budget
```

实际预算账本在 `runtime/public_benchmark/ev-v1/budget.sqlite3`；它不能被删除、重置或用旧耗尽账本替代。工具次数、token、时长和金额不同，均应单列。

## 文件在哪里

|位置|用途|
|---|---|
|`SPEC-experience-ev1.md`|本轮研究假设、协议、组别和停止条件|
|`docs/experience-ev1/paper-adaptation.md`|原论文、固定源码和本项目适配边界|
|`data/public_benchmark/ev-v1/manifest.json`|官方来源、版本、原始文件哈希与样本 ID|
|`artifacts/public_benchmark/ev-v1/data-selection.public.json`|固定抽样与旧表排除记录|
|`formation-runs-v1/records`|12 个形成任务的逐题真实记录|
|`formation/generation-*.public.json`|实际反馈输入、模型输出、用量与错误|
|`formation/experiences.public.json`|通过程序检查的草稿，以及被拒绝的生成记录|
|`formation-v2`、`formation-registry.public.json`|保留原形成失败，登记仅生成预留修正后的活动版本|
|`formation-v3`、`formation-registry-v2/v3.public.json`|原模型输出的独立程序重评，以及可追溯版本登记|
|`development-v1/records`|开发配对与动作记录|
|`development-v2/records`|同题重复编码修正后的开发轮，旧题仍属开发而非新测试|
|`development-v1-selection.public.json`、`development-v2-selection.public.json`|各轮决定、理由及结果独立保存|
|`candidate-validation-plan.public.json`、`candidate-validation-1/2/3`|固定候选覆盖补查及实际运行；非新未见任务|
|`development-selection-before-candidates.public.json`、`development-v2-candidate-selection.public.json`|补查前后决定，重复任务去重、全部变坏保留|
|`development-selection.public.json`|开发决定，不能代替发布|
|`approval.public.json`、`freeze.public.json`|真实审核与冻结；缺失意味着对应阶段尚未完成|
|`final-v1/records`、`summary.public.json`|实际最终测试；缺失或未运行不能写成成绩|

表中阶段目录都位于 `artifacts/public_benchmark/ev-v1`。运行 SQLite、模型私有配置、旧原始 PDF 和本轮论文 PDF 保留本地。对外分享公开代码与说明时，应依原项目导出规则排除这些文件。

## 怎么判断结果

先看固定分母和真实运行数量，再看正确数。`completed` 只说明程序结束，不说明答案正确；拒答、超时、失败和缺失不能从分母删掉。比较逐题“错变对、对变错、均对、均错”，同时查看实际输入和动作。输入没有变化的消融要写“未形成有效干预”。

主组固定分母各50，消融各28，候选补查各2；页面兼容旧版本共同 `task_ids`，新版本逐组读取预定清单，不把未计划任务计作缺失。补查没有同步G0记录时，页面明确 baseline_not_in_phase，不伪造配对重跑。

“提供了经验”“执行了完整步骤”“答案正确”“经验造成提升”是四种不同结论。语义采用、引用支持和重复语义错误需要原文与行为复核；pending 不能计为通过。小规模、分层小表、单轮实验不能证明所有企业知识库都会获益。

无模型的工程检查按 AGENTS.md 运行：

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check src tests app.py scripts
```

自动检查用受控样例验证权限、接口、版本和页面，不能计入 TabFact 真实能力成绩。新 JUnit 使用独立文件名，不覆盖历史记录。

冻结前工程检查实际为690 passed、1 skipped（Windows符号链接政策），Ruff通过，无模型请求。一次本地HTTP健康请求观察为ok；嵌入浏览器崩溃，隔离页面启动出现OpenBLAS内存分配错误，因此本轮完整浏览器视觉验收尚未完成。页面测试或健康请求不能证明现场演示一定成功；记录见 `pre-final-checks.public.json` 与 `browser-validation.public.json`。
