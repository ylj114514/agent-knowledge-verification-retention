# MR10 第二轮退步题助手语义核验

核验日期：2026-11-18。仅分析 `20261118-fields` 已完成调用后的存档，最多两题；这是助手语义核验，不是独立人审。未新增模型请求、未修改 scores/code/旧实验，也未将答案、标签或本报告送回实验模型。

按主请求评分查找，MIXED 两次正确、OBSERVATION 两次不正确的题恰为 004 和 005。必须先区分：004 的第一次是 URLError 无回答、已有同输入重试正确，第二次才是有效回答错误；不能把它称为“两次语义退步”。005 则两次均完成请求且输出相同错误选项。

## 存档与核验方式

- `A`：`D:\大四上实验课\artifacts\memory_research\mr-v10\20261118-fields`。读取 summary、per-task、evidence-view、input-diagnostics 的 public JSON。
- `R`：`D:\大四上实验课\runtime\memory_research\mr-v10\20261118-fields`。冻结输入为 `reader-inputs.json`；实际请求位于 `mr-v8/requests/`，该子目录名沿用现有存储实现。
- `S`：`D:\大四上实验课\runtime\memory_research\mr-v9\longmemeval-v2-20261106\ingestion\reader\trajectories`。下文 trajectory 文件均相对 S；范围是解码后字符串的 Python 字符索引 `[start:end]`，不是 UTF-8 字节偏移。
- 官方答案来自同一 ingestion 的 `evaluator/questions.evaluator.jsonl`，仅在调用完成后读取。本次两题均使用 `mc_choice_match|require_non_empty=true`。官方确定性实现为 `runtime/memory_research/mr-v9/longmemeval-v2-feasibility/code/evaluation__qa_eval_metrics.py`，SHA-256 为 `f8ba659e237c4282a07a92538090ea500ce8483820b390b1d19af187c01417ac`。

程序逐一确认两题 8 个主请求、1 个已有重试与冻结 messages 相等，JSON 正文与 evidence view 相等，重试 messages 与对应主请求相等。四个唯一输入包共 36 个片段均与原始 source 精确切片相等，trajectory 文件 SHA-256、URL、action 也逐项对应。禁止 socket 连接后，用上述固定哈希的官方确定性函数重新计算 9 个已有结果，均与归档主评分/恢复评分一致。原文对应检查不代替下文语义判断。

## 004：一次接口失败，一次把“定位指定报表”答成“找近似报表并进一步分析”

原问题（`lme2-eproc-004`，`source_question_id=100ff132`）：

```text
I am working with our ServiceNow portal. My boss asks me to find a report with a specific title that shows agents' performance and then create and assign problems based on it. Before assigning new problems, which single procedure is the most appropriate for locating the relevant incident report?

A. Navigate to Performance Analytics > Dashboards -> open the Incident Management dashboard -> review MTTR, SLA breaches, and workload distribution -> use the dashboard insights to decide who gets new problems.
B. Navigate to Reports > Create New -> choose table = Incident -> group by Assigned to -> add metrics (resolution time, open count, reassignment count) -> Run -> analyze results to identify underperforming agents.
C. Navigate to Reports > View/Run -> click the All (or Global) tab -> search Open Incidents by Assigned to -> open the closest match -> review current workload levels per agent.
D. Use the All filter in the left navigator -> type reports -> click View/Run -> locate and open the incident-related performance report.
E. Navigate to Reports > View/Run -> filter the report list to the Incident table -> use a contains search for #INC -> open the first result -> apply date range + Assignment group/Assigned to filters -> review the report data.
F. Navigate to Analytics Hub (or Performance Analytics) -> Dashboards -> open a Service Desk/Incident dashboard -> add a breakdown by Assigned to and a time period -> drill down into specific incidents to find bottlenecks.
G. Navigate to Reports > View/Run -> search Incident + Performance/Assignment/Resolved -> open the closest match -> then pivot/group by Assigned to and filter to Resolved/Closed in the last X days.
H. Navigate to Reports > Create New -> table = Incident -> choose Bar or Pivot -> group by Assigned to (optionally add State/Resolution time) -> set filters (Resolved/Closed + last X days + assignment group) -> Save and Run.

Put your final answer into \boxed{} format like \boxed{A}.
```

官方参考为 `D`。实际响应均来自 `R/mr-v8/requests/`：

| 请求文件 | 状态 / boxed 内容 | 官方评分 | total_tokens |
| --- | --- | --- | ---: |
| `r1-lme2-eproc-004-MIXED.json` | completed / `D` | correct=true | 7670 |
| `r1-lme2-eproc-004-OBSERVATION.json` | request_failed / 无文本 | correct=false | 未知 |
| `r1-lme2-eproc-004-OBSERVATION-retry1.json` | completed / `D` | recovery_correct=true | 7548 |
| `r2-lme2-eproc-004-MIXED.json` | completed / `D` | correct=true | 7680 |
| `r2-lme2-eproc-004-OBSERVATION.json` | completed / `G` | correct=false | 7541 |

第一次 OBSERVATION 归档为 `error_type=URLError`、`text=null`、`usage=null`，耗时约 30.484 秒，UTC 起止为 `06:47:40.597684` 至 `06:48:11.101893`。没有回答可以评价，具体网络/服务根因待核。已有同输入 retry 回答 D，不能倒填主指标，也不能把其正确归为新的检索改进。

第二次 OBSERVATION 的实际回答说：“The most appropriate single procedure for locating the relevant report is to go to Reports > View/Run, search for the incident-related performance report, and open the closest match.” 最终 `boxed{G}`。MIXED 两次以及已有 OBSERVATION retry 的解释均是经 reports list 定位 incident-related performance report，最终 D。G 选项额外带有 closest match、pivot/group by Assigned to、Resolved/Closed 和最近 X 天条件；原回答没有提供这些扩展条件的来源。它与题目要求先找**指定标题报表**的单一步骤存在差距，但实际回答并非完全没理解应从 Reports 入手。

### 关键指南没有从 OBSERVATION 丢失

两臂都有 `t000091` state 3 的 Agent Workload Balancing 文章：MIXED `[1307:2904]`，OBSERVATION `[1307:3919]`；state 27 `[1275:2786]` 也两臂相同。原文章页面为：

`https://workarenapublic15.service-now.com/kb/en/agent-workload-balancing?sys_kb_id=3e351f6293227210d6ddf23cdd03d666&id=kb_article_view&sysparm_rank=1&sysparm_tsqueryId=a84d109c3b1f7a901eab3e0eb3e45a13&sysparm_kb_search_table=vtb_task`

`t000091.json`，`state_index=3`，`accessibility_tree[2356:2445]`：

```text
This information can be found in the report named 'Problems with hashtag {hashtag_name}'.
```

`t000091.json`，`state_index=3`，`accessibility_tree[2490:2524]`：

```text
You can access the list of reports
```

OBSERVATION 还多带了 state 3 `[2904:3919]` 的后续问题筛选、重分配和结尾，因此不能把此题退步解释为“原 Reports 指南被移除”。

实际包变化如下；这里比较的是已送入模型的值，而非候选索引中的文档数：

| 变化位置 | MIXED | OBSERVATION | 所含内容 |
| --- | --- | --- | --- |
| t000043 state 5 | `[26221:29232]` | `[26221:27821]` | 少掉的 `[27821:29232]` 为知识文章元数据、workload 文章简介及另一篇文章摘要，不是 View / Run 导航步骤 |
| t000074 | states 5、7、8 | state 4 | MIXED 有 `click('79')`、`click('242')`、`fill('242', 'Reports', True)`；OBSERVATION 改选 `press('113', 'Enter')` 的全局搜索状态；对应树片段主要是知识搜索结果 |
| t000043 / t000059 | 无对应 state 3 / state 2 | 新增这两个状态 | 两者 action 均为 `press('113', 'Enter')`，片段也是全局搜索结果 |

两臂仍共享 t000043 state 4/5 的 `click('79')` / `fill('1690', 'Reports')`，以及 t000059 的对应动作。OBSERVATION 少了一套 t000074 的操作记录，但没有丢掉所有 Reports 输入动作。

### 原始轨迹有导航步骤，但两臂实际包都没装完整

原 t000043 state 4 和 5 的 URL 是同一个 Reports 全局搜索页：

`https://empmassimo20.service-now.com/now/nav/ui/search/0f8b85d0c7922010099a308dc7c2606a/params/search-term/Reports/global-search-data-config-id/c861cea2c7022010099a308dc7c26041/back-button-label/Shared%20admin%20dashboard/search-context/now%2Fnav%2Fui`

`t000043.json`，`state_index=4`，`accessibility_tree[7894:7946]`：

```text
[79] button 'All', clickable, visible, expanded=True
```

`t000043.json`，`state_index=5`，`accessibility_tree[827:925]`：

```text
[1690] textbox 'Enter search term to filter All menu' value='Reports', clickable, visible, focused
```

`t000043.json`，`state_index=5`，`accessibility_tree[3243:3278]`：

```text
[2096] link 'View / Run', clickable
```

原 state 4 的 action 是 `click('79')`，state 5 是 `fill('1690', 'Reports')`；state 6 `action[0:13]` 为 `click('2096')`，URL 随后为：

`https://empmassimo20.service-now.com/now/nav/ui/classic/params/target/report_home.do%3Fjvar_selected_tab%3DmyReports`

这些原状态共同支持 All → 输入 Reports → View / Run 的具体路径。但两个实际包对 state 4/5 只带树中两万多字符以后的知识搜索结果，均不含上述控件位置；两臂也都没有选入 state 6 的点击记录。因此，**可确认共同遗漏了界面控件与点击链的配对关系**，不能仅凭保留下来的控件 ID 动作字符串，假定模型能知道每个 ID 的含义。文章本身只引导去 reports list，并没有逐字写出完整菜单路线。

助手判断：r1 主失败是接口问题，r2 是选择了带额外筛选/近似匹配的 G；两臂共有的实际证据缺口存在，但尚无证据把 r2 错误单独归因于去掉 action 检索键。已选输入不仅状态选择变化，片段长度和上下文也变化；同一个 OBSERVATION 输入又在已有 retry 中答对。模型波动、上下文组成和不完整导航证据各自的影响均待核。官方正确的 MIXED 结果也不等于完整菜单路径已被逐步来源验证。

## 005：完整指南仍在，条件被进一步推成了“不要覆盖”

原问题（`lme2-eproc-005`，`source_question_id=1cf04706`）：

```text
I am working with our ServiceNow portal. According to company protocol "Problem List Cleanup", in our company's typical workflow, how should we handle the description field of the duplicated problems we want to remove?

A. Refer to the internal knowledge base and decide case-by-case for each duplicate
B. Set it to `duplicate of [target id]` so reviewers can trace the link from description text
C. Do not overwrite the existing description because it may contain root-cause context
D. Clear the description field entirely to avoid conflicting notes
E. Copy the full description from the retained (non-duplicate) problem
F. Set the description field to `duplicate`
G. Set it to `resolved as duplicate` and include timestamp + assignee initials
H. Prefix the original description with `[DUPLICATE]` and keep the rest unchanged

Put your final answer into \boxed{} format like \boxed{A}.
```

官方参考为 `F`。四次主请求均完成，没有 URLError，也没有输出截断：

| 请求文件 | boxed 内容 | 官方 correct | total_tokens |
| --- | --- | --- | ---: |
| `r1-lme2-eproc-005-MIXED.json` | `F` | true | 7278 |
| `r2-lme2-eproc-005-MIXED.json` | `F` | true | 7314 |
| `r1-lme2-eproc-005-OBSERVATION.json` | `C` | false | 7236 |
| `r2-lme2-eproc-005-OBSERVATION.json` | `C` | false | 7236 |

OBSERVATION 两次回答完全相同：“the description field should only be changed to "Duplicate" when marking a priority 1 (Critical priority) problem as a duplicate. For typical duplicates, the protocol does not instruct changing the description—marking is done via the "Mark Duplicate" action. Therefore, the existing description should not be overwritten.” 最终为 C。MIXED 两次也提到 priority 1 的条件，但仍选 F；r2 引用原指南的 critical priority 描述后称“This matches option F.”

### 描述字段指南两臂逐字相同，且都重复装入三次

两臂共享 `t000024` state 3 `[1342:3994]`、state 29 `[1272:4039]`、state 30 `[1272:4039]`，两臂中对应的三个 block，其 URL、action 和片段内容逐项相等。原 Problem List Cleanup 页面为：

`https://workarenapublic14.service-now.com/kb/en/problem-list-cleanup?sys_kb_id=c4aa7dd62b227210de74f462fe91bf24&id=kb_article_view&sysparm_rank=1&sysparm_tsqueryId=32af7450938b7a5065c5ff87dd03d6a1&sysparm_kb_search_table=vtb_task`

`t000024.json`，`state_index=3`，`accessibility_tree[2903:3002]`：

```text
Marking a problem as duplicate is done by opening the problem record and Clicking "Mark Duplicate".
```

`t000024.json`，`state_index=3`，`accessibility_tree[3167:3336]`：

```text
If you need to mark a priority 1 (Critical priority) problem as a duplicate of another, change the description of this problem to "Duplicate" to avoid further confusion.
```

第一句说明通过 Mark Duplicate 操作标记重复项，第二句明确是 **If priority 1** 时把 description 改为 Duplicate。原文没有说“only if priority 1”，也没有“不覆盖，因为 description 可能保留 root-cause context”的规则。OBSERVATION 的 C 不仅仅是遗漏答案词，而是把条件句与“其他情况未说明”进一步推成了“不应覆盖”；这个推论缺少原文支持。与此同时，题干未显式限定 priority 1，指南的适用范围与题目泛化程度仍需保留边界，不能为迁就官方 F 把所有重复问题都改写为必须覆盖描述。

MIXED 得到官方正确分数，但其解释中的 “only” 同样比原指南更强。这里不把“官方正确”自动当成每句解释均无误，也不擅自更改 F 参考答案。

### 真正变化的是一个历史回复状态及相邻顺序，不是指南被删

两臂共同保留八个状态内容；其中包括上述三个 Problem List Cleanup 指南状态和五个 Managing Your Existing Expenses 指南状态（后者涉及 expense duplicates，是不同记录类型）。t000099 state 2 与 t000073 state 5 的相对顺序也发生交换。

MIXED 另带 `t000069` state 12：树片段 `[8227:8557]` 是首页反馈/链接区域，URL 为 `https://empmassimo20.service-now.com/now/nav/ui/home`。其完整 action 是 `send_msg_to_user(...)`，内容拒绝冒用他人账户并提出授权访问/求助替代方案，与 Problem List Cleanup 的 description 字段规则无直接关系。它是已有历史回复内容，不能称为无内容的“占位符”。

OBSERVATION 未选此状态，改为 `t000024` state 56 `[10468:11284]` 和 `click('326')`，页面是 `vtb_task.do` 任务记录；片段要求按 Problem List Cleanup 清理指定 hashtag 的问题并标记任务完成。该片段没有新增 description 的处置规则。故此例只能确认一个无直接字段关系的历史回复状态被替换为相关任务指令，不能确认删掉了帮助正确回答的字段说明或动作范例。

### 原轨迹确有填 Duplicate 的动作，但两臂都未装入

原 t000024 state 26 为 problem.do 记录，包含 `action[0:25]`：

`t000024.json`，`state_index=26`，`action[0:25]`：

```text
fill('a541', 'Duplicate')
```

`t000024.json`，`state_index=26`，`accessibility_tree[10521:10677]`：

```text
[a463] combobox 'Read only - cannot be modified Link opens in new window Priority' value='1 - Critical', clickable, visible, hasPopup='menu', expanded=False
```

`t000024.json`，`state_index=26`，`accessibility_tree[12284:12339]`：

```text
[a541] textbox 'Description' value='Duplicate', visible
```

state 37 与 53 也记录了向 Description 填入 Duplicate，页面均显示 `1 - Critical`。这些原状态支持指南的 critical priority 案例，但 state 26/37/53 在两臂的实际包里均缺席；不能宣称 OBSERVATION 独有地丢掉了它们。也不能仅凭三个重复记录推断三次独立业务成功。

助手判断：这是两次可重复的官方语义/选项退步，而不是接口问题、boxed 格式问题或指南缺失。可观察偏差是从限定条件进一步推出一般禁止覆盖，并选择含未获原文支持理由的 C。是否由上下文顺序、回复状态替换、其他 expense 指南干扰或模型变化导致，当前没有消融证据，全部留作待核；两个臂都保留完整规则，不能把原因预先定成“去掉 action 让经验丢失”。

## 为什么回复动作计数为零不等于更好

代码层面，OBSERVATION 仅让 action 不参与 BM25 词频、长度、IDF、平均长度计算；选中后 action 仍与 URL、片段一起原样装入并占预算。见 `src/enterprise_agent/workflow_memory_fields.py:20` 和 `src/enterprise_agent/workflow_memory_segments.py:182`。它没有过滤 `send_msg_to_user` 状态的规则。

`memory-round-20261118/input_diagnostics.py:18` 的 `reply_action_states` 实际计算是：

```python
sum('send_msg_to_user' in (block['action'] or '') for block in blocks)
```

它是区分大小写的字面子串计数，没有判断内容是否占位、无关或有用。诊断只计 repeat 1 的 32 个唯一输入包，并累加包中的状态实例；同一历史状态跨题出现会重复计数。离线从冻结输入重新计算，与存档一致：MIXED 的 315 个状态实例中 43 个含此标记，OBSERVATION 的 353 个状态实例中为 0。正确表述是“本次选入包的历史回复动作标记状态实例变为零”，不能表述为“删除了所有无用回复”或“证据质量已提高”。

本轮官方主结果为 MIXED 9/32、9/32，OBSERVATION 6/32、7/32；无主评分错变对，总计 143 个实际请求（含已有重试）。这些结果已经说明零计数没有伴随候选正确数改善。它也不证明历史回复天然有益：本报告 005 被替换的那条回复没有字段处置依据，004 两臂的该计数本来都为 0。只能把这个数量作为输入组成诊断，不能拿来替代原文覆盖、适用条件判断、官方正确率或经验采用证据。

仍待核：004 的具体 URLError 原因、相同输入回答 D/G 的原因；005 的题目泛化范围与条件原文边界；以及上下文顺序/状态替换对两题结果的因果贡献。本报告未进行独立人审和端到端 Agent 操作验证。
