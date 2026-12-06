# 逐日论文与实施核查 · 2026 年 12 月 6 日

以 D 盘项目可追溯的本地 Git 历史、hb-v1 心跳记录、MR 项目协议、论文适配和验收产物交叉核对。逐行给出论文笔记与验收文件。项目产物可以证明曾做某项工作，论文下载、定时触发和正式部署各自需要单独证据。

在 10 月 5 日至 12 月 6 日的 63 个自然日中，下表为 38 个不同项目日期、40 项可配对追溯的工作。范围包括经验形成和使用，也包括检索、工具、成本和治理等配套改动。同日三轮只计一天，跨日工作注明完成时间。因此这些日期数不能作为“每天新检索并落地一篇”的达标天数。

| 日期 | 论文或阶段 | 实际采用及结果 | 验证类型 | 项目内依据 |
|---|---|---|---|---|
| 20261006 | 经验研究 EV1 | 建立版本化经验池与真实公共任务对照。 | 真实开发对照 | docs/experience-ev1/paper-adaptation.md<br>docs/experience-ev1/acceptance.md |
| 20261010 | PR2 记忆及检索论文 | 10 月 9 日有阅读审计，后续机制接入与运行归入 10 日。 | 跨日阅读和实施 | docs/paper-reproduction-pr2/memory-paper-audit.md<br>docs/paper-reproduction-pr2/final-results-and-acceptance.md |
| 20261012 | ACE（A-MEM 同日仅调研） | 局部修改限定卡片版本和字段差异，产生待审草稿。 | 知识管理工程 | docs/kb-integration-v2/papers.md<br>docs/kb-integration-v2/acceptance.md |
| 20261013 | CRITIC | 从真实工具拒绝信息构造恢复反馈。 | 真实开发诊断 | docs/heartbeat/hb-v1/20261013-01/paper-adaptation.md<br>docs/heartbeat/hb-v1/20261013-01/acceptance.md |
| 20261013 | CLIN | 从训练轨迹形成条件草稿，另开会话复用。两题正确数相同。 | 真实开发对照 | docs/heartbeat/hb-v1/20261013-02/paper-adaptation.md<br>docs/heartbeat/hb-v1/20261013-02/acceptance.md |
| 20261013 | AutoGuide 等 | 按当前使用情境消除重复提醒。两组均 2/2，候选总 token 增加 7.33%。 | 真实开发对照 | docs/heartbeat/hb-v1/20261013-03/paper-adaptation.md<br>docs/heartbeat/hb-v1/20261013-03/acceptance.md |
| 20261014 | MR4 条件经验与步骤 | 按真实动作和当前进度选择尚待执行的步骤。 | 真实开发对照 | docs/memory-research-mr4/paper-adaptation.md<br>docs/memory-research-mr4/acceptance.md |
| 20261015 | MR5 局部引用与方法执行 | 区分原文阅读与候选实现，实际完成度以续作验收为准。 | 受限开发实验 | docs/memory-research-mr5/resume-20261015/paper-adaptation.md<br>docs/memory-research-mr5/resume-20261015/acceptance.md |
| 20261016 | MR7 操作绑定 | 把论文阅读与已执行的绑定操作对照区分记录。 | 受限开发实验 | docs/memory-research-mr7/paper-adaptation.md<br>docs/memory-research-mr7/acceptance-20261016.md |
| 20261020 | RARR | 按已执行工具和原始来源检查事后归因。 | 离线回查 | docs/heartbeat/hb-v1/20261020-01/paper-adaptation.md<br>docs/heartbeat/hb-v1/20261020-01/README.md |
| 20261021 | ReAcTable | 将真实接口拒绝反馈给 Agent。本轮两组都没有长期经验卡。 | 公共工具真实诊断 | docs/heartbeat/hb-v1/20261021-01/paper-adaptation.md<br>docs/heartbeat/hb-v1/20261021-01/acceptance.md |
| 20261022 | Prompt Cache | 补齐真实请求的命中和未命中用量。 | 成本计量 | docs/heartbeat/hb-v1/20261022-01/paper-adaptation.md<br>docs/heartbeat/hb-v1/20261022-01/acceptance.md |
| 20261025 | ToolSandbox | 把报告的证据 ID、返回的原表行和来源版本交叉核验。 | 离线机制 | docs/heartbeat/hb-v1/20261025-01/paper-adaptation.md<br>docs/heartbeat/hb-v1/20261025-01/acceptance.md |
| 20261026 | AutoManual | 实现可选接口说明并做定向测试。全量测试超时，在线验收当天中断。 | 中断 | docs/heartbeat/hb-v1/20261026-01/paper-adaptation.md<br>docs/heartbeat/hb-v1/20261026-01/checkpoint-interrupted.md |
| 20261027 | Learning API Functionality from Demonstrations | 固定历史题比较调用前说明，记录实际参数和后续工具执行。 | 真实开发诊断 | docs/heartbeat/hb-v1/20261027-01/paper-adaptation.md<br>docs/heartbeat/hb-v1/20261027-01/acceptance.md |
| 20261028 | Late Chunking | 用分窗编码检查长片段覆盖，保留 5,086 个原片段，没有测得任务收益。 | 检索工程 | docs/heartbeat/hb-v1/20261028-01/paper-adaptation.md<br>docs/heartbeat/hb-v1/20261028-01/acceptance.md |
| 20261029 | SQUALL | 离线对齐问题对象、操作参数和表格位置。 | 离线机制 | docs/heartbeat/hb-v1/20261029-01/paper-adaptation.md<br>docs/heartbeat/hb-v1/20261029-01/acceptance.md |
| 20261030 | ReMe | 按任务情境选择既有经验，三组各20题为18、18、17，未观察到总体提升。 | 真实开发对照 | docs/memory-retention-20261030/method-and-protocol.md<br>docs/memory-retention-20261030/acceptance.md |
| 20261101 | ReasoningBank 等 | 比例词不能单独触发双行比较经验，检查误选与真实执行。 | 经验选择诊断 | docs/heartbeat/hb-v1/20261101-01/paper-adaptation.md<br>docs/heartbeat/hb-v1/20261101-01/acceptance.md |
| 20261103 | Agent Lightning | 让核查操作的输入、输出和范围进入可回查的记录。 | 轨迹回查 | docs/heartbeat/hb-v1/20261103-01/paper-adaptation.md<br>docs/heartbeat/hb-v1/20261103-01/acceptance.md |
| 20261104 | Faithful CoT | 绑定真实原表行，执行逐行比例运算。 | 真实开发诊断 | docs/heartbeat/hb-v1/20261104-01/paper-adaptation.md<br>docs/heartbeat/hb-v1/20261104-01/acceptance.md |
| 20261105 | Buffer of Thoughts | 复查模板要求的操作有没有对应到保存的真实行级结果。 | 历史轨迹核验 | docs/heartbeat/hb-v1/20261105-01/paper-adaptation.md<br>docs/heartbeat/hb-v1/20261105-01/acceptance.md |
| 20261106 | LongMemEval 等 · MR9 | 分别复验英语检索、经验提供与真实采用。当日检索新文献的记录不足。 | 既有研究延续 | docs/memory-research-mr9/protocol.md<br>docs/memory-research-mr9/results.md |
| 20261109 | StruQ | 最终读取请求前核查外部数据边界。 | 离线工程 | artifacts/heartbeat/hb-v1/20261109-01/paper-source/reading.md<br>artifacts/heartbeat/hb-v1/20261109-01/results.md |
| 20261110 | RAGChecker | 把当前读取与可核对的原始来源绑定。 | 离线工程 | artifacts/heartbeat/hb-v1/20261110-01/paper-source/reading.md<br>artifacts/heartbeat/hb-v1/20261110-01/results.md |
| 20261111 | Revoked but Still Authoritative | 再次发送前复查卡的读取资格。移除 30/30 过期重发，保留 36/36 合法对照。 | 离线治理 | artifacts/heartbeat/hb-v1/20261111-01/paper-source/reading.md<br>artifacts/heartbeat/hb-v1/20261111-01/results.md |
| 20261112 | Clockwork | 重新核查卡片后按剩余时间计算请求超时，保留失效轨迹。 | 离线治理 | artifacts/heartbeat/hb-v1/20261112-01/reading.md<br>artifacts/heartbeat/hb-v1/20261112-01/results.md |
| 20261118 | LongMemEval-V2、AutoGuide、CLIN | 完整原文片段、条件经验草稿及真实形成调用。 | 既有研究延续 | docs/memory-research-mr10/papers.md<br>docs/memory-research-mr11/results-20261118.md |
| 20261119 | CLIN 等 | 比较给不给格式示例，8 个真实形成槽。 | 真实草稿形成 | docs/memory-research-mr11/papers-20261119.md<br>docs/memory-research-mr11/results-20261119.md |
| 20261125 | AutoGuide、CLIN | 比较单条概括和多条规则，逐项核对条件与内容。 | 真实草稿形成 | docs/memory-research-mr11/papers-20261125.md<br>docs/memory-research-mr11/results-20261125.md |
| 20261126 | ALCE | 把证据编号还原为原文。20 个真实请求均完成，两组整份绑定均 0/10。 | 真实草稿形成 | docs/memory-research-mr11/papers-20261126.md<br>docs/memory-research-mr11/results-20261126.md |
| 20261127 | Grammar-Constrained Decoding | 明确字段格式后再对照，引用能绑定与语义获支持分别计数。 | 真实草稿形成 | docs/memory-research-mr11/papers-20261127.md<br>docs/memory-research-mr11/results-20261127.md |
| 20261128 | Self-Refine | 让反馈指向具体问题，再修订草稿。39 次请求，按原文另评改写结果。 | 真实草稿形成 | docs/memory-research-mr11/papers-20261128.md<br>docs/memory-research-mr11/results-20261128.md |
| 20261129 | RARR | 同一检查意见比较全文与局部修补。两组原有明确矛盾均修复 0/18。 | 真实草稿修订 | docs/memory-research-mr11/papers-20261129.md<br>docs/memory-research-mr11/results-20261129.md |
| 20261201 | CoVe | 同题同原文核查，分别给予和隐藏旧稿。整答获支持 34/70、50/70。 | 真实草稿核查 | docs/memory-research-mr11/papers-20261201.md<br>docs/memory-research-mr11/results-20261201.md |
| 20261202 | ExpeL | 实现来源绑定与草稿入库，12 月 3 日才完成验收。18 份有稿候选成功保存。 | 跨日实现及验收 | docs/memory-research-mr11/papers-20261202.md<br>docs/memory-research-mr11/results-20261202.md |
| 20261203 | FActScore | 分开列出已知说法与未知属性。格式和语义分开评分。 | 真实草稿核查 | docs/memory-research-mr11/papers-20261203.md<br>docs/memory-research-mr11/results-20261203.md |
| 20261204 | ALCE §3.3，延续 FActScore | 重新检索原文，新增逐条移除引用的检查。固定位置取 10 条真实说法，CAP6 有 2/8 处无贡献、CAP24 有 3/10 处。 | 真实输出的离线归因审核 | docs/memory-research-mr11/papers-20261204.md<br>artifacts/memory_research/mr-v11/20261204-reference-capacity-v1/evaluator/citation-contribution.public.json |
| 20261205 | LLMCompiler §3.2 | 先获得带引用笔记再核查旧字段，比较写笔记时提前或延后提供旧字段。两组各 19/28 项有原文支持，两处原有矛盾均未修复。 | 真实两阶段开发对照 | docs/memory-research-mr11/protocol-20261205.md<br>docs/memory-research-mr11/results-20261205.md |
| 20261206 | FEVER | 按原文判断将要保存的字段。两处明确矛盾均被退回，19 个正确字段误拦 4 个。 | 固定开发字段上的真实模型核查 | docs/memory-research-mr11/protocol-20261206.md<br>docs/memory-research-mr11/results-20261206.md |

当前未在该表建立论文与实施配对的日期为 10-05、10-07、10-08、10-09、10-11、10-17、10-18、10-19、10-23、10-24、10-31、11-02、11-07、11-08、11-13、11-14、11-15、11-16、11-17、11-20、11-21、11-22、11-23、11-24、11-30。其中也包括有其他工程、演示、实验或 Git 提交的日期。无法据此断言当日停工。9 月资料及早期论文综述作为背景保留，没有逐日实现证据的内容未补记。

能直接回答知识沉淀问题的例子包括 10 月 13 日 CLIN 的跨会话条件经验，10 月 30 日 ReMe 的经验选择，以及 12 月 1 日 CoVe 的旧稿干扰对照。10 月 22 日 Prompt Cache 完善的是计费，10 月 28 日的长片段编码完善的是检索，均不应算作已验证的沉淀收益。12 月 2 日的计划到 3 日补齐，不能记作 2 日验收完成。

12 月 1 日的 CoVe 笔记明确记录复用了 11 月 30 日保存的论文和代码，并在 12 月 1 日核对版本、完成对照。11 月 30 日因此有阅读材料的线索，仍缺当天实施与验收的配对。12 月 4 日的 ALCE 也已在 11 月 26 日研究过。这些记录能证明方法被用过，不能据此计算每天首次检索新论文的完成率。

定时任务每天北京时间 18:10 先检索一篇与已有失败直接相关的主论文，记录日期、检索词、链接、版本、借用步骤、实际改动与对照结果。未解决问题、被否决的方法、复用旧文与独立验证缺失均单独记录。完成研究记录后再更新课堂材料。
