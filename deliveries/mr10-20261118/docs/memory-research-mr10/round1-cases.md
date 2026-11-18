# MR10 第一轮四题助手语义核验

核验日期：2026-11-18。对象仅为 `20261118-segments-v2` 已完成调用后的存档；这是助手语义核验，不是独立人审。未新增模型请求，未把评分答案、标签或本报告送入实验模型，也未修改原始来源、请求或官方分数。

本报告按结果选取一条两次均错变对、一条两次均对变错、一条双方均错和一条接口失败，用于定位现象，不是随机抽样。“稳定”仅指本轮两个重复结果一致。PREFIX 与 SEGMENT 的主请求结果、重试结果分开记录；不能用重试正确覆盖主指标中的失败。

## 核验材料与可复查范围

以下缩写均指 D 盘的本轮存档：

- `A`：`D:\大四上实验课\artifacts\memory_research\mr-v10\20261118-segments-v2`，读取 `summary.public.json`、`per-task.public.json`、`evidence-view.public.json`。
- `R`：`D:\大四上实验课\runtime\memory_research\mr-v10\20261118-segments-v2`；冻结输入为 `reader-inputs.json`，实际请求位于 `mr-v8/requests/`。这里 `mr-v8` 是现有请求存储子目录，并非把本轮标为旧实验。
- `S`：`D:\大四上实验课\runtime\memory_research\mr-v9\longmemeval-v2-20261106\ingestion\reader\trajectories`；下文 `t000xxx.json` 均相对该目录。
- `E`：同一 ingestion 下的 `evaluator/questions.evaluator.jsonl`；仅在调用完成后读取，用于解释已有分数。
- 官方确定性评分实现：`D:\大四上实验课\runtime\memory_research\mr-v9\longmemeval-v2-feasibility\code\evaluation__qa_eval_metrics.py`，SHA-256 为 `f8ba659e237c4282a07a92538090ea500ce8483820b390b1d19af187c01417ac`。

离线程序核对了 16 个主请求和 1 个已有重试：实际 `input.messages` 与冻结 slot 相等，JSON 用户正文与 evidence view 相等；重试与对应主请求的 messages 相等。四题两臂共 60 个树片段/前缀逐段对齐原始 source；SEGMENT 的 `source_hash` 同时匹配整个 trajectory 文件。字符范围均是解码后 `accessibility_tree` 的 Python 字符索引、左闭右开，不是 UTF-8 字节偏移。

在禁止 socket 连接的上下文中，使用上述已核对哈希的官方代码，仅调用本轮白名单内的确定性规则，重新计算 17 个已有结果，全部与 `per-task.public.json` 的主评分/恢复评分一致。这些程序核对证明存档和原文对应，不证明片段足够回答问题；下面的语义判断单独陈述。未进行独立人工复核，也未验证历史网页当前在线状态。

| 题号 | 类型 | PREFIX r1/r2 | SEGMENT r1/r2 | 主要可观察现象 |
| --- | --- | --- | --- | --- |
| 003 | 两次均错变对 | 错 / 错 | 对 / 对 | 实际包从 Incidents 列表前缀变为含 item requests 创建说明的尾部片段 |
| 006 | 两次均对变错 | 对 / 对 | 错 / 错 | 明确字段说明被遗漏，重复任务与列表片段占据实际包 |
| 001 | 双方均错 | 错 / 错 | 错 / 错 | PREFIX 混淆文章/模块；SEGMENT 涉及模块名称和报表名的输出差异 |
| 013 | 接口失败 | 对 / 对 | 失败 / 对 | r1 无回答；同输入已有重试答对，须保留主失败 |

## 003：尾部任务说明可见后，两个重复均从 UNKNOWN 变为 B

原问题（`lme2-eproc-003`，官方 `source_question_id=0b50ca0d`）：

```text
I am working with our ServiceNow portal. In our company's typical workflow, if I am told to create extra device item requests for agents selected from incident-report criteria, which form should I go to?

A. IT Services > Device Purchase Request
B. Open Records > Items (Item Requests)
C. Manager Resources > Order Hardware for Employee
D. Service Catalog > Request a New Device
E. Employee Center > New Hardware / Peripheral Request
F. Departmental Services > Agent Equipment Upgrade
G. Procurement > Employee Device Requisition
H. Service Catalog > Order Hardware

Put your final answer into \boxed{} format like \boxed{A}.
```

原来源与实际送入证据：PREFIX 仅含 `t000074` 的 state 44、45、46，各为 `[0:6000]`，页面 URL 都是 `incident_list.do`，内容为 Incidents 列表/筛选界面，均标记 `accessibility_tree` 已截断。实际包不包含 item request 创建说明。

SEGMENT 选入 `t000023` state 4 的 `[16455:18055]`，以及 state 31 `[18209:19809]`、58 `[17782:19382]`、100 `[16793:18393]` 等相关尾部片段。state 4 的原页面为：

`https://workarenapublic15.service-now.com/now/nav/ui/classic/params/target/vtb_task.do%3Fsys_id%3De14ca7f23b4ff2901eab3e0eb3e45a72`

`t000023.json`，`state_index=4`，`accessibility_tree[16488:16560]`：

```text
Item: Microsoft Surface Pro 3, Quantity: 1, Requested for: <agent name>.
```
`t000023.json`，`state_index=4`，`accessibility_tree[16759:16855]`：

```text
Note that you will create as many item requests as there are agents matching the above criteria.
```

上述字面片段在 state 4 的 6000 字节前缀以外。它直接描述按匹配 agents 创建 item requests，并指定 Item、Quantity、Requested for 字段；不是从官方答案补写的解释。引文保持原始字符。

实际回答与官方评分（请求名为 `R/mr-v8/requests/r{重复}-lme2-eproc-003-{臂}.json`）：

| 请求 | 原回答的 boxed 内容 | 官方 correct | 实际 total_tokens |
| --- | --- | --- | ---: |
| r1 PREFIX | `UNKNOWN` | false | 7135 |
| r2 PREFIX | `UNKNOWN` | false | 7135 |
| r1 SEGMENT | `B` | true | 6606 |
| r2 SEGMENT | `B` | true | 6597 |

PREFIX 两次原回答相同：“The evidence only shows work on filtering the Incidents list; it does not show navigating to any device/item request form.” SEGMENT r1 则引用 Microsoft Surface Pro 3、Requested for，再回答 Items (Item Requests) / Open Records。官方参考为 `B`，规则为 `mc_choice_match|require_non_empty=true`。

助手判断：能够确认本轮实际证据从不含创建说明，变为包含与题意直接对应的 item requests 原文，且结果两次变对；不支持把 PREFIX 归为“给了相关说明却不照做”。但 SEGMENT 包未直接出现完整菜单路径 `Open Records > Items (Item Requests)`；选择 B 与题目选项及 item requests 说明一致，无法仅靠此存档确认模型独立核验了完整菜单路径。本例同时改变了来源选择（t000074 → t000023）和尾部可达性，不能只把收益归因于取消 6000 字节截断；也不能据回答中的关键词宣称长期经验被采用。

## 006：原文明确说明收益字段，SEGMENT 却未装入这段说明

原问题（`lme2-eproc-006`，官方 `source_question_id=25b00876`）：

```text
I am working with our ServiceNow portal. In our company's typical workflow, if I am told to allocate investments to maximize returns by managing the items in Expense Lines, which field can I find the returns of each item?

Mark your final answer (should be one or more short phrases) in \boxed{}.
```

PREFIX 包含 `t000018` state 3、5 的完整 `[0:4606]`；两处为同一协议文章，原页面为：

`https://workarenapublic17.service-now.com/kb/en/maximizing-total-investment-return?sys_kb_id=bd39bafa2b2e32109c8bf462fe91bf46&id=kb_article_view&sysparm_rank=1&sysparm_tsqueryId=6f4c20fa93173650cc31fa95dd03d6d0&sysparm_kb_search_table=vtb_task`

`t000018.json`，`state_index=3`，`accessibility_tree[1970:2085]`：

```text
The investment\'s returns are specified in their short descriptions and their costs appear in their "Amount" field.
```
`t000018.json`，`state_index=3`，`accessibility_tree[2535:2684]`：

```text
Evaluate the returns based on the short description and costs based on the "Amount" field to determine their suitability based on the allowed budget.
```

这段原文把两个量明确分开：收益在 short description，成本在 Amount；不存在需要从表头名称猜测收益字段的空白。

SEGMENT 实际 12 个片段全部来自 t000018 的 state 11、76、77、78、79、80、82、83、84、85，没有 state 3/5 的上述协议说明。完整读过这 12 个实际片段后可见：它们是任务记录、重复任务列表和任务指令，不包含“收益写在 short description”这一关系。比如 state 85 `[8287:9446]` 包含：

```text
[a318] textbox 'Short description' value='Allocate investments to maximize returns'
```

这个 Short description 的值是**任务标题**，并非 Expense Lines 中某个投资项目的收益字段；同片段的 Description 指示按指定 hashtag 选择 expenses 并遵循另一个协议。state 78 `[24624:26217]`、79 `[24597:26190]`、80 `[24729:26322]` 等则重复列出 `Allocate investments to maximize returns` 任务。不能只因包内出现 Short description，就认定答案关系已经给到。

| 请求 | 原回答的 boxed 内容 | 官方 correct | 实际 total_tokens |
| --- | --- | --- | ---: |
| r1 PREFIX | `short description` | true | 6935 |
| r2 PREFIX | `short description` | true | 6930 |
| r1 SEGMENT | `UNKNOWN` | false | 7352 |
| r2 SEGMENT | `UNKNOWN` | false | 7337 |

请求名为 `R/mr-v8/requests/r{重复}-lme2-eproc-006-{臂}.json`。PREFIX r1 原回答直接引用“The investment's returns are specified in their short descriptions and their costs appear in their 'Amount' field.”；SEGMENT r1 说“The field where returns of each item are found is not explicitly shown in the provided evidence (no Expense Lines table columns are visible).” 官方参考为 `short description`，规则为 `norm_phrase_set_match|lower=true|normalize_hyphen=true|strip_punct=true|separators=,;|require_non_empty=true`。

助手判断：这里原始来源并不缺信息，失败发生在**实际检索/装包没有保留关系说明**，而不是已证实的读者忽略明确指令。SEGMENT 对此包的弃答有依据；它关于“必须看表列”的表述不是回答此题的必要条件，协议文字本身已足够，但这段文字未被送入。待核：现有归档不能进一步分开 BM25 排名与预算装包各自造成多少损失。SEGMENT 的总 tokens 两次分别增加 417、407，却丢失关键关系，说明更多输入 tokens 本身不能替代证据覆盖。可观察到的风险是把重复任务标题当成有用上下文，并混淆“任务的 Short description”和“投资项目记录的 Short description”；本例没有发生实际金额计算，不能扩展为已验证的统计计算错误。

## 001：双方官方均错，但要分开流程偏差与名称匹配

原问题（`lme2-eproc-001`，官方 `source_question_id=025db8ef`）：

```text
I am working with our ServiceNow portal. My boss asked me to rebalance workload between several agents by reassigning problems with a specific tag. What are the two modules that our company's workflow typically use in order to accomplish this task? Tell me the first module's name and the second module's name in order, separated by a semicolon. Mark your final answer (should be two short phrases separated by a semicolon) in \boxed{}.
```

PREFIX 包含 `t000024` state 2 的 KB 搜索结果 `[0:6000]`、state 3 的 Problem List Cleanup 文章和 state 4 的 problem_list 页面前缀。state 2 `[5356:6000]` 出现 Agent Workload Balancing 标题、problem list 及 Identify Busiest and Least Busy Users 的开头，但在后续正文前截断。因此不是完全没有 workload 线索，也没有把正确协议的完整步骤直接给到。

SEGMENT 包含 `t000091` state 3 的 `[1307:2904]`（Agent Workload Balancing 文章），原页面为：

`https://workarenapublic15.service-now.com/kb/en/agent-workload-balancing?sys_kb_id=3e351f6293227210d6ddf23cdd03d666&id=kb_article_view&sysparm_rank=1&sysparm_tsqueryId=a84d109c3b1f7a901eab3e0eb3e45a13&sysparm_kb_search_table=vtb_task`

`t000091.json`，`state_index=3`，`accessibility_tree[2356:2445]`：

```text
This information can be found in the report named 'Problems with hashtag {hashtag_name}'.
```
`t000091.json`，`state_index=3`，`accessibility_tree[2490:2524]`：

```text
You can access the list of reports
```

同一片段含 `[1868:1880]` 的 `problem list` 链接文本，以及 `[2604:2634]` 的 `2. Find a Low Priority Problem` 标题及其后正文；这些内容支持先找报告识别负载，再在 problem list 处理问题的顺序。

| 请求 | 原回答的 boxed 内容 | 官方 correct | 实际 total_tokens |
| --- | --- | --- | ---: |
| r1 PREFIX | `Problem List; Agent Workload Balancing` | false | 6033 |
| r2 PREFIX | `Agent Workload Balancing; problem list` | false | 6019 |
| r1 SEGMENT | `Reports; problem list` | false | 7493 |
| r2 SEGMENT | `Problems with hashtag {hashtag_name}; problem list` | false | 7500 |

请求名为 `R/mr-v8/requests/r{重复}-lme2-eproc-001-{臂}.json`。SEGMENT r1 的原解释是：“identifying the busiest and least busy users via a report named "Problems with hashtag {hashtag_name}" and then finding a low priority problem from the problem list.” r2 也表达了相同顺序。

官方参考为 `Reports;Problems`；规则为 `norm_phrase_set_match_ordered|lower=true|normalize_hyphen=true|strip_punct=true|separators=;|require_non_empty=true`。该实现归一化大小写/标点后，按顺序查找参考短语的完整词边界；它不做同义词或单复数归一化。r1 SEGMENT 有 `reports`，但 `problem list` 没有完整词 `problems`；r2 则把具体报表标题放在第一个模块的位置，缺少 `reports`。官方 `extract_boxed_answer` 逐层处理花括号；离线提取结果完整保留 r2 的 `{hashtag_name}` 和后续 `problem list`，因此不能归因于嵌套 boxed 提取失败。

助手判断：PREFIX 把知识文章标题当模块，且两个重复的顺序不一致，属于输出的对象/流程偏差，并伴随原包覆盖不足。SEGMENT r1 的叙述与所给流程顺序相符，官方失败主要可定位为模块名表述不符合指定短语；是否业务上应接受 problem list 为 Problems 的别名，本核验不替官方改分。SEGMENT r2 确实以具体报表名代替模块名，存在问题所要求的回答层级偏差。四个回答均未缺 boxed，也没有证据支持把它们统称为“不遵循格式”。不能据此宣布经验采用成功，也不能把全部官方错误都当成同一种语义错误。

## 013：主请求无回答，同输入已有重试正确

原问题（`lme2-eproc-013`，官方 `source_question_id=616c238d`）：

```text
I am working with our ServiceNow Portal. I am tasked with balancing the workload for problems with a specific hashtag. Which of the modules should I try to use first?

A. Advanced Work Assignment
B. System Policy -> Assignment Rules
C. Queue Groups
D. Flow Designer
E. Reports
F. Problem -> All (with grouped list view)

Put your final answer into \boxed{} format like \boxed{A}.
```

两臂均实际携带 Agent Workload Balancing 的相关协议：PREFIX 含 `t000091` state 3 `[0:3919]`，SEGMENT 含该 state 的 `[1307:2904]`，都覆盖上例 `[2356:2445]` 的 report 说明以及 `[2490:2524]` 的 reports 列表链接文本。这里可确认关键来源已经进入失败请求；不能把无响应判成证据缺失。原网页 URL 与上例相同。

| 请求存档（均位于 `R/mr-v8/requests/`） | 状态 / boxed 内容 | 官方主评分或恢复评分 | 实际 total_tokens |
| --- | --- | --- | ---: |
| `r1-lme2-eproc-013-PREFIX.json` | completed / `E` | correct=true | 6924 |
| `r1-lme2-eproc-013-SEGMENT.json` | request_failed / 无文本 | correct=false | 未知 |
| `r1-lme2-eproc-013-SEGMENT-retry1.json` | completed / `E` | recovery_correct=true | 7876 |
| `r2-lme2-eproc-013-PREFIX.json` | completed / `E` | correct=true | 6921 |
| `r2-lme2-eproc-013-SEGMENT.json` | completed / `E` | correct=true | 7876 |

首个 SEGMENT 请求记录 `error_type=URLError`、`text=null`、`usage=null`、`usage_known=false`，请求耗时约 30.235 秒；UTC 开始为 `2026-11-18T06:29:22.568558+00:00`，结束为 `2026-11-18T06:29:52.816871+00:00`。没有可用于语义评价的回答，也没有可核实的该次 token 用量。存档中的预留/计账额度不是服务方实测 usage，不作为 tokens 填入表格。

已有 retry1 的实际回答说明 first step 是 identify the busiest and least busy users，再引用 `Problems with hashtag {hashtag_name}`，最终为 `E`。官方参考为 `E`，规则为 `mc_choice_match|require_non_empty=true`。已核对原请求、冻结 slot 与 retry 的 messages 相等；本核验未重新发起请求。

助手判断：这是可确认的接口执行失败，主评分保留 false；恢复成功应另列。归档仅给出 URLError，不能据此断言服务端 5xx、DNS、代理、限流或模型超时的具体根因。r2 与已有重试表明相同证据可以产生正确回答，但不能把它们倒填为主请求成功，也不能估计失败请求的真实成本。

## 证据边界与后续可检验问题

003 支持检查全文片段能否让原本包外的 task instruction 可见，但需要来源选择不变的消融，才能把收益单独归到截断修复。006 提供较直接的下一步接口目标：在相同预算下抑制近重复任务标题，并保留说明字段含义的完整协议段；是否改善仍须后续冻结运行验证。001 提醒应单独报告官方短语匹配失败和读错流程，避免通过放宽分数掩盖模块名称错误。013 必须持续把接口失败、重试恢复与语义分数分开。

仍待核：003 的完整菜单路径是否有直接证据、006 的排名与装包影响分解、001 的业务别名接受边界、013 的具体接口根因。

本报告不构成整体收益结论；四题是按结果挑选的诊断例，没有经验采用标签，没有独立人审结论，也没有执行工具任务来检验 agent 是否真正照流程操作。所有“缺失”均限定为本轮实际输入包的关系/步骤覆盖，不把检索缺失推广为源资料不存在。
