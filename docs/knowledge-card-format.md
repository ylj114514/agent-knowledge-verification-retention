# 知识卡片、数据库与工具接口

## 内容字段与来源

| 字段 | 用途 |
|---|---|
| knowledge_id / version | 程序分配的稳定卡片 ID 和递增版本 |
| kind | fact / method / correction |
| title / body / why_save | 要保存什么，以及为何值得保存 |
| conditions | companies、report_periods、task_types、metrics、valid_from、valid_to；程序用于筛选 |
| exceptions / steps / verification_plan | 不适用情况、执行步骤、如何验证；语义仍需审核 |
| fact / metric_scope | 结构化公司、年度、指标、数值、单位及财务口径；不把自由解释当已核字段 |
| origin_tasks / origin_records | 原任务与原核验/反馈 ID；导入不更改原候选 |
| supporting_evidence | evidence_id、doc_id、source_version、精确 quote；页行由程序从登记证据恢复 |
| dependencies | 确切文档 ID/来源哈希、证据 ID 及 dependency_kind |
| reader_ids / owner_id | 可读取的配置身份、负责人；Agent 不指定 ACL |
| status / reviewer / review_reason / reviewed_at | 程序写入的状态与审批依据 |
| validation / is_synthetic | 实际来源检查、语义审核方式、是否虚构 |

依赖类别：factual 为事实依据，required 为方法/纠错不可缺少的依据，illustrative 为说明方法的示例。事实卡禁止用 illustrative 绕过来源更正。示例金额更正不自动推翻通用方法，但示例引用仍保留原版本及时间检查。

状态为 draft、published、pending_review、superseded、revoked。修订不更新旧内容；旧版本保留当时的 status，查询历史增加 effective_status=superseded，表明它已不属于当前版本。审核与修改使用 expected_version 检查并发修改。

## 实际 SQLite 表

| 表 | 保存内容 |
|---|---|
| knowledge_cards | 卡片 ID、负责人及当前版本/状态指针 |
| knowledge_revisions | 每个不可变版本的正文、范围、状态、审核及哈希 |
| knowledge_events | 提交、审批、修改、反馈、来源变动；前后内容及理由 |
| knowledge_dependencies | 每一版本的来源文档及哈希依赖 |
| knowledge_reads | 实际返回知识 ID/版本、任务、会话、条件、对应审计事件 |
| knowledge_usage | 后续工具事件、程序复用判断与限制 |
| source_change_events | 指向具体来源版本的更正事件及受影响/未受影响记录 |

版本、事件、依赖、读取、使用和来源更新记录有禁止更新/删除的触发器。当前指针在事务内更新。原 VerificationStore 和 CandidateFeedbackStore 只读导入；audit.sqlite3 继续追加实际任务与事件。

## Agent 可调用的三个工具

| 工具 | 参数 | 返回与限制 |
|---|---|---|
| search_knowledge | query，limit，kinds | 当前适用的已发布卡片及排除原因；身份和任务条件由程序给定 |
| submit_knowledge_draft | payload | 新草稿 ID/版本；来源任务由程序补入，依据限本任务实际读取/保存记录，无审核能力 |
| report_knowledge_issue | knowledge_id，reason | 冲突、过期或不适用反馈，正式卡片进入待复核；不能自动选另一条替换 |

模型不能传 actor、roles、status、reviewer、reader_ids 或发布字段。不能读取任意文件、评分标签或任意历史任务。知识检索结果不是原始事实引用，最终核验仍使用当前任务的原文工具。

## 可信页面/程序接口

`KnowledgeStore(root, db_path=None, policy=None)` 使用默认或本地配置身份。`submit_draft`、`import_verification`、`import_feedback` 只生成草稿；`review` 需要角色、理由、预期版本及具体校验；`notify_source_change` 登记事实更正、解析修正、方法更新或新年度。`get_card`、`history` 可查旧版本、差异、依赖及实际读取/使用。

正式检索按 ACL、当前发布状态、范围、日期、来源完整性筛选，之后用有界词项匹配排序。卡片少，未为正式知识再训练向量模型或另建无关系统；原始资料仍用 BM25/BGE/RRF。结果多时当前查询扫描最多 200 张可见卡片，这是课程演示规模边界，企业规模需分页与更完整查询方案。

发布校验重新读取原始文件、比对哈希、重新抽取原页、核对证据位置和精确引用。数字以 Decimal/token 核对，不能把 1500 当成 15000 的匹配。语义审核要有具体判断与理由；这个程序仍不能替代对复杂表格口径的人工判断。

使用结果为 used_verified、needs_review、not_used 或 rejected_inapplicable。used_verified 要在知识读取后看到同字段、同来源版本的原文读取和 supported 核验；其含义限于这些字段。完整方法语义、模型是否因为知识而改变步骤、效果是否提升没有由该状态证明。
