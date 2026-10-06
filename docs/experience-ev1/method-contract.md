# ev-v1 经验内容、条件选择与行为观察合同

本模块是现有单 Agent、表格工具与 KnowledgeStore 的增量接口。它不执行模型调用、不读取标签、不审批卡片。经验的模型生成事实必须由执行器保存实际请求、响应和用量记录；接受某个 JSON 不证明该 JSON 来自模型。工程样例只检验接口规则，不计入公开能力成绩。

## 严格输出结构

`reflection_schema()` 导出 Pydantic JSON Schema，禁止额外字段。模型输出如下结构；正文不携带形成任务答案、企业/对象专属数值或年份：

```json
{
  "raw_reflection": "依据原文和可观察日志提出的反思文字",
  "title": "方法名称",
  "body": "可迁移的操作建议",
  "trigger_types": ["comparison"],
  "steps": [{"action": "read_full_table", "instruction": "读取当前完整原表。",
             "exceptions": ["原表读取不完整时重新读取，不据片段确定全称说法。"]}],
  "exceptions": ["语义或别名不明确时保留待核。"],
  "grounding_event_ids": [12]
}
```

允许动作：`read_full_table`、`bind_columns`、`select_scope`、`aggregate`、`compare`、`check_report_consistency`。允许条件类型：`comparison`、`count`、`aggregate`、`extremum`、`universal`、`multi_condition`、`general`。

`parse_reflection(response, *, task, table, events)` 返回 `valid/reflection/audit`。保守拒绝：未知结构、评分字段、正文数字/年份、形成说法连续六词引用、原表长对象值、重复步骤、缺失或未真实记录的依据事件。该检查可能误拒绝合理文字，也不能穷尽答案暗示或错误语义；通过仅表示程序检查通过，真实语义审核仍为 pending。

程序合同 `experience-methods-ev-v2` 修正形成过程发现的两类误拒绝：普通原表行名称的 `full label match` 不再被当作评估标签，仍拒绝 official/evaluation/gold 标签语境及所有原结构化评分字段。真实日志中的 `model_response/final_report` 与 `model_response/rejected_report` 可以作为公开输出的观察依据；审计逐条标记 `public_output_observation`、`not_fact_proof`，模型输出不能据此变成已核实原文事实。没有实际提供的事件 ID 与其他模型事件仍拒绝。

每个 step 允许可选 `exceptions`，最多六项，每项最多八百字符，适用现有答案夹带检查。缺省为空，不丢弃模型提出的有界条件。原始结构保留逐步例外；入库卡的例外同时保存总体例外与带 action 名称的逐步例外。这是程序验收合同修正，不是模型回答正确率改善；旧形成结果保留，原输出重新验证须另存新版本。

## 候选保存与源表依赖

`submit_experience(root, response, task, table, events, *, dataset_version="ev-v1", actor_id="local_student", runtime_dir=None)` 核对已登记完整表后调用现有 `KnowledgeStore.submit_draft`。默认数据库为 `runtime/public_benchmark/ev-v1/formation/knowledge.sqlite3`，显式运行目录也必须位于新 ev-v1 路径；不会读取或修改旧正式卡数据库。

原始表头用 r0 证据 ID、上游版本与 CSV 哈希登记。依赖为 illustrative，只用于说明形成方法的来源，不把形成任务数值当作新对象事实。卡始终为 draft。模型来源记录标为 JSON candidate，并保留 `generation_log_verification=pending_caller_actual_model_record`；执行器须补齐真实模型形成日志及内容关联，不能依据函数名称把手写内容称为自主形成。

## 按条件选取与消融

`task_features(statement, headers)` 仅接收原始公开说法和原始表头。固定词法规则给出比较、计数、聚合、极值、全称、多条件等提示；不读取官方标签，不推断答案，也不是可靠的语义分类器。

`select_experiences(experiences, *, store, context, actor_id, statement, headers, disable_task_selector=False, allow_unpublished=False, limit=2)` 首先检查真实当前卡版本、读取权限和 Store 的来源完整性、时间、task type 等基本适用条件；然后执行新增条件选择。

开发运行前的确定性排序：只在合法卡集合内，按具体 trigger 与当前词法类型的交集数量降序；`general` 为零分后备，同分保留形成顺序。实际 selection 保存 `specific_matches` 与 `relevance_score`。因此先形成的一般方法不会仅因排在前面挤掉匹配计数条件的方法。关闭新增 selector 的 G1/消融 A 仍按原形成顺序取卡；评分不能让权限或来源检查失败的卡返回。这是固定条件选择方法，不证明经验已经提高成绩。

正式模式只接收已发布卡。开发显式 `allow_unpublished=True` 仅允许 draft 的实验试用，仅去除 `status_draft` 排除理由；权限、来源和基本条件仍保留。它不写发布状态、不写正式读取成功记录。`experimental_packet(selection)` 生成明确注明 **unpublished experimental candidate**、`formal_memory=false`、`human_review=pending` 的辅助上下文。

消融 A 的 `disable_task_selector=True` 只去掉新增词法选择，不取消真实审核、ACL、版本、来源或基本适用规则。执行器须比较实际提供内容及数量；若两种输入相同，应报告未形成有效干预。开发验证消融 B 应由执行器选择基础审核池与独立开发验证池，本接口不会假造不同卡池或审核状态。

公开真实来源卡不能用 `program_demo` 审核发布。Agent 仅具 submitter/reader 身份，不能 review。新卡需要真实授权审核；此前批准旧方法不能视为新内容批准。

## 提供、执行、正确性分开记录

`score_experience_execution(experience, events, provided_event_id, task, table)` 只查看实际提供事件之后的工具审计，不接受模型自称。逐步检查当前版本和哈希、原表完整行、真实列绑定、明确 filter 范围、与说法类型相符的 count/sum/min/max 或 compare 操作。前置动作缺失时后续动作不能补算完整执行。

输出区分 `not_provided`、`provided_no_observed_execution`、`partial_observable_steps`、`complete_observable_steps`。完整步骤不是答案正确，也不证明经验造成改善；`semantic_use` 始终单列独立复核 pending，`repeated_error` 留待原文与行为复核，`causal_improvement=not_established`。

预测与解释是否语义一致不能由 completed 状态或自我陈述证明，所以 `check_report_consistency` 目前单列待核。官方二分类正确率交给既有评估器；本模块不读取答案、支持标签和评分规则。
