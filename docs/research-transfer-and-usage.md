# rn-v1：方法迁移与可观察采用

本轮继续原 A/B/V/K 系统。只修复方法迁移规则、补充可信实验隔离和独立方法执行评分；没有替换原始资料、原索引、旧卡片或历史评分。企业财务任务仍是机制测试场景。

## 实际发现的问题

2026-10-05 的最小复现使用明确标为虚构的企业 A、B。方法由 A 的案例形成，已经过程序演示审核，适用条件允许 B，依赖类型为 `illustrative`。当前任务只选择 B 的资料；可信来源读取策略允许读取 A、B。

`artifacts/research_next/rn-v1/transfer/before.json` 保存了实际程序结果：存储层成功返回方法，Agent 工具层失败。原因是 `KnowledgeStore._applicability` 区分示例依赖，而工具层却要求所有依赖都属于 `allowed_doc_ids`，并对整次检索抛错。

修正后 `after.json` 中两层都成功返回同一方法，`consistent=true`。这个结果证明规则一致性修正，不是模型运行或准确率提升证据。

## 两种范围分别检查

`allowed_doc_ids` 是当前任务选择的事实资料范围，不等于用户全部来源读取权限。可信配置中 actor 的 `doc_ids` 才是来源权限；未设置时沿用课程系统的“可读已登记来源”默认策略。模型工具参数不能改变 actor、策略或任务范围。

- `factual` / `required` 仍要求依赖属于当前任务文档，并核对来源版本、哈希与可用时间。
- `illustrative` 可以位于当前任务之外，但只能作为方法形成的示例，不能提供另一企业的事实；仍检查来源权限、哈希、可用时间、发布状态及审核后的对象/任务条件。
- 来源不可读时保守排除整张卡片，不返回该卡 ID、示例原文、来源哈希或企业信息。
- 明确限定企业 A 的方法，即使依赖是示例，也不会被返回给 B。
- 原始文档工具仍只读当前任务允许资料。方法迁移不扩大 `read_source_page` 等工具的范围。

新增 `KnowledgeStore.eligibility` 供存储层和工具层共用。工具层按卡检查；一个不适用卡被排除并保存安全的理由，其他合法结果继续返回。公开排除记录包括状态、条件、任务来源或时间失败；受限卡不泄露来源细节。

## 实验隔离

可信调用方可传 `runtime_dir`、`knowledge_db_path`、`knowledge_policy` 和 `readonly_knowledge`。冻结研究任务只能查询知识，候选提交及问题反馈工具同时从工具列表移除并在分发层阻止。

`KnowledgeStore` 新增 `audit_db_path` 与 `origin_runtime_dir`。前者用于重读实际使用事件，后者用于来源任务和候选核验。指定来源运行目录以后，只查该目录的审计与候选数据库，不回退搜索旧运行或其他实验。默认行为保持原 `root/runtime`。

这几个值只能由程序配置提供，不能放进模型工具参数。数据库副本允许保存本次读取/使用记录，但不能修改冻结卡片。每个独立任务由同一个冻结快照复制，测试反馈不用于当场发布新知识。

## v2 方法执行评分

旧 `knowledge_usage.py` 和 `used_verified` 历史含义保持不变：它主要表示读知识后，又用同来源版本核验了相同结构化事实，不证明记忆造成正确率提高。

新增 `knowledge_usage_v2.py` 是评估器使用的独立规则，不进入 Agent 索引，也不作为工具暴露。接口为：

```python
score_method_usage(card, observations, read_event_id, task_context, contract)
bind_method_contract(template, public_claim)
```

`observations` 接受实际审计导出事件，或 SQLite 中的 JSON 字符串列。调用方负责选择同一任务/会话的真实记录和实际读取的卡片版本；不能把模型使用声明当作观察。

合同按知识 ID 和版本绑定，注明开发助手检查、程序演示或独立人工审核。需要执行的步骤必须逐条定义，并允许按 `after` 指定前后关系。当前支持：

| 步骤 | 能自动确认的观察 | 不能用来替代的东西 |
|---|---|---|
| 读取原始页 | 读取发生在知识读取之后；原文件哈希已核对；资料属于当前任务 | 任意解析片段或模型说“读过” |
| 表头单位 | 原始页中目标行前的近邻单位，与实际 `check_claim` 的观察单位一致 | 其他表的单位或任意换算调用 |
| 报告期 | 实际年度绑定记录中的表头能在已读原文找到；年期不符时有明确矛盾结果 | 只看年报目录年份 |
| 指标口径 | 准确行名和指定限定条件确实进入当前原文核验 | 金额相同、研发相关词出现或自由语义等价推断 |
| 计算（仅合同要求时） | 操作和单位匹配；各操作数来自此前已支持的具体 claim，证据相连；重算结果一致 | 任意 `calculate` / `check_claim` 调用 |

完整执行要求都匹配才记 `correct_execution`。缺一个步骤都不能计为成功；口径或复杂表格含义无法自动确定时记 `needs_human_review`。输出同时保存步骤覆盖率、事件 ID、合同版本和人工待核状态。

评分分为 `no_applicable_knowledge`、`found_not_used`、`correct_execution`、`misused_inapplicable`、`needs_human_review`。没有找到适用卡和找到但不执行分别记录。模型说“用了”不构成误用或正确使用证明。误用只有可信程序的显式采用检查点能自动确认；普通后续工具调用不能证明采用关系，保留人工待核。当前在线 Agent 没有该显式采用检查点，不能据此宣称误用率已完整覆盖。

`correct_execution` 是具体行为合同通过，不是“任务答案正确”或“记忆导致提升”。开发助手检查合同下的自动结果仍标 `preliminary=true`、`independent_human_review=pending`；独立人工待审不能被算成人审通过。所有输出固定 `causal_attribution=not_established`。

### 当前可观察性边界

原核验工具在发现错误报告期时可能提前返回，尚未把已经解析的候选行/单位写入公开结果。因此 v2 不根据内部代码猜测这一动作已经发生，会把没有完整单位观察的执行记为未完整采用。复杂多年份列也不会自动通过。后续若增加观察字段，应另开评分/实验版本，不能修改已经冻结的本轮运行来制造提升。

## 本轮训练种子

`scripts/build_research_training.py` 在新目录执行四次实际核验工具调用：读取既有 `syn_yunfan_2023` 虚构原文，核验正确说法、核验人为设置的错误单位，再保存问题记录。正确说法得到支持，错误单位得到矛盾。

随后由开发助手设计通用表头/单位/报告期/口径方法，按程序演示审核发布为 v2。企业、年份和指标条件允许跨对象迁移；示例依赖仍是 `illustrative`，例外明确要求对复杂或缺失内容保留人工复核。数据库、来源任务、候选、审核记录、耗时及合同模板保存在 `artifacts/research_next/rn-v1/training`。

这属于 **scripted training mechanism**：程序演示了训练侧形成和冻结方法，不是 Agent 自主学得。模型调用为 0，独立人审待做。没有读取测试标准答案、支持标签或评分标签；模板绑定只取待核 claim 的公开 ID、行名和限定条件。没有限定条件时自动保留语义复核，不能推断研发投入等同于研发费用。

## 实际检查与复现

- `transfer/before.json`：修正前存储层成功、工具层失败。
- `transfer/after.json`：修正后返回一致，原文读取范围没有扩大。
- `transfer/critical-tests-v1.xml`：首轮增量集成检查保留 64 项通过、4 项 Agent setup 失败。
- `transfer/critical-tests-v2.xml`：随后迁移、隔离、v2 方法评分和原存储/Agent 回归共 71 项通过。未覆盖首轮文件。
- 本模块的静态检查使用 `ruff check --no-cache`，已实际通过。

复现必须使用新的结果路径，脚本会拒绝覆盖已有输出：

```powershell
.venv\Scripts\python.exe scripts/reproduce_knowledge_transfer.py --output artifacts/research_next/rn-v2/transfer/result.json
.venv\Scripts\python.exe scripts/build_research_training.py --output-dir artifacts/research_next/rn-v2/training
```

当前改动修正了可复核的跨任务迁移不一致，提供独立方法执行规则和隔离训练种子。V/K 是否更准确、更少重复错误，以及方法在复杂真实表格是否可靠，需要另外查看同配置配对实验和独立人工复核；不能由这些合同测试直接推出。

## 在线实验结束后的页面整理

在线开发/测试已经完成并冻结以后，仅调整 `research_ui.py` 的展示：用逐题表区分运行状态、核验状态、独立验收待核、实际调用/token及知识查询/方法读取；冻结配置、分母与完整实际事件保留在可展开区域。开发检索表直接展示公开结果中的支持区间分子和分母；来源更新把适用检查通过与 NA 明确分开，真实更正案例仍显示未运行。

这是展示调整，不是 Agent 优化、评分器修改或测试调参。A/B/V/K、九个原有页面入口与公开文件读取白名单保持；页面没有读取评测标准答案。`tests-ui-presentation.junit.xml` 保存了本次实际运行的 12 项 UI 检查，全部通过；相关两个代码文件的 Ruff 检查通过。测试中的页面示例是明确的离线展示夹具，不能冒充在线实验；实际页面读取已保存的公开运行产物，不使用预设回答替代结果。
