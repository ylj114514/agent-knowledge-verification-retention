# rn-v1 公平核验实验合同

研究对象是供 Agent 使用的知识库核验与受管理知识沉淀。财务资料只作验证场景。保留 A/B/V/K 及所有历史结果，rn-v1 的执行器和评分器不改写 QA-v1/QA-v2 或旧 used_verified 的含义。

## 主对照

V 与 K 执行相同 claims、资料、索引、检索配置、模型参数、公共核验规则、共同工具、报告格式和调用预算。公共指令为 `system_verification_experiment.txt`；K 只附加 `system_knowledge_experiment_addendum.txt`，说明可选的只读知识查询。不要求 K 必须查询知识。不把 B 的分析报告分数与 K 核验分数混比。

中性问题用于观察自主工具选择。`--mechanism-forced-search` 是单独的强制检索机制检查，输出明确标记；不能据此声称自主复用。

每个任务/版本/重复创建新会话、新 audit/verification 数据库、同一冻结知识库快照的独立副本。K 不能提交或报告知识问题，不能根据测试评分发布、修改记忆。知识检索及读取记录可以写入本任务副本，不影响另一个任务。可信 experiment_options 由执行器提供，不来自模型参数。

冻结配置保存任务及标签哈希、模型配置、公共提示词哈希、索引版本、检索配置和知识快照。配置中的模型名可能是供应商别名，不能假装固定了供应商未披露的后端版本；每次响应记录可获得的 model_name/system_fingerprint。

## 数据与评分边界

tasks.json 只含待核验说法和任务条件，不是答案。labels-v2.evaluation-only.json 只由执行器评分，Agent 不读取答案、证据标签或评分规则。资料允许作为正常证据。划分检查底层事实组、计算组和改写组，包括复数 paraphrase_group_ids；同组跨集拒绝执行。update track 与 fixed-memory track 分别运行。

评分器为 `claims-observable-rn-v1`。分别保存运行 completed、逐条核验状态、数值、单位、报告期、口径、引用及证据不足。`completed` 只表示提交了格式正确且有真实记录的报告。结构化原文检查或位置覆盖是程序初评，不能证明整个财务含义正确。口径无法自动判断时 pending。

独立人工审核未完成的标签：`preliminary_status` 可以记录程序初步匹配；`accepted_status` 必须 pending，不能计入通过或正确率。每项报告分母、评分覆盖率、unscored/pending；真实与模拟分别统计。引用位置检查不等于语义支持。

方法复用使用外部冻结的 `method-execution-v2` 执行合同，按知识 ID/版本、适用范围和明确步骤评分。先将 search 返回关联到同任务、同会话、同版本的实际 knowledge_read 事件；缺少匹配的读取记录时保留 needs_human_review，不根据返回卡片或自述推断已经读取。再观察读取事件之后的具体操作。读取表头、确认年度、口径和计算须符合方法的具体要求；任意 calculate/check_claim 不能被当成采用证据。训练定义的占位符只在评估器绑定当前公开 claim，不给模型额外答案。不明确的语义仍需人工复核。程序观察与效果归因分别记录。

每个 K 任务都有方法观察记录：未查询、查询失败、查询但未找到方法、返回但未记录读取、实际读取，分别记录。没有返回方法表示本次没有找到，不能证明不存在适用方法。任务级分母包含未查询任务；V 不启用知识工具，其方法分母为 0。多年份表头仅出现正确年份不计年度正确，缺少数值列绑定时 pending。

## 预算和结果

调用总数、工具总数、总耗时、任务对数及 token 有明确上限。开始前按计划运行数冻结每次相同的调用、工具、时间及 token 配额，两组不根据尾部余额单独削减。每对开始前必须保证两次完整配额；预算不足则 V/K 同时 not_run，保留计划分母。每次 token 配额低于 128 时不调用 Agent，也必须输出 summary。单次运行在每次请求前保守预留输入字符及最大输出 token；记录供应商实际 input/output/total token。供应商不返回 token 时标记缺失，并保守计入本次固定配额，不消费另一组的配额，不伪造成本。价格未核实时成本为 null，不能写 0 元。

summary.json 和逐题 result.evaluation-only.json 含评分结果；summary.public.json/pairs.public.json 展示实际结果和工具事件，移除标准状态字段。UI 可以阅读这些结果，但 Agent 文档范围仍只允许登记来源。每次执行拒绝覆盖既有输出，失败结果保留。

按 task_id/repeat 保存配对结果，交替运行 V/K 顺序。总预算不足导致未成对执行时记录 not_run，不混称完整配对。少量任务及少量重复仅属探索性；结果无改善也正常报告。记忆形成、审核和维护成本分开记录，主执行器不能用零成本替代未测量。

## 来源更新实验

`run_research_updates.py` 使用独立快照和虚构更正。各案例从同一初始状态开始，按照资料发布日期提供旧来源、更正、新查询。检查相关依赖、无关卡片、待复核排除、新版本、历史事实和旧版本理由。新年度发布与旧年度事实更正分别测试。真实更正案例未选定且未经独立核验时明确 not_run。

## 复现命令

新版本目录不能已经存在。先完成 pytest/ruff，再执行小规模真实接口。以下只是命令示例，不代表已经运行：

```powershell
.\.venv\Scripts\python.exe scripts/run_research_experiment.py --tasks data/research_next/rn-v1/tasks.json --labels data/research_next/rn-v1/labels-v2.evaluation-only.json --knowledge-snapshot artifacts/research_next/rn-v1/training/knowledge.sqlite3 --contracts artifacts/research_next/rn-v1/training/contracts.templates.json --out artifacts/research_next/rn-v1/experiment-live-v1 --split test --max-pairs 2 --max-model-calls 32 --max-tool-calls 72 --max-seconds 300 --max-tokens 250000
.\.venv\Scripts\python.exe scripts/run_research_updates.py --out artifacts/research_next/rn-v1/updates-v3
```

不执行远程上传。原 runtime 数据库与本实验隔离，旧索引不静默覆盖。
