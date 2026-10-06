# ev-v1 逐题分析协议

本协议只分析已保存的逐题记录，不调用模型，不改变数据、经验池、审核状态或选择器。统计实现入口为 `analyze_records(records)`，调用方一次传入同一阶段的记录。工程注入样例只验证分析逻辑，不属于真实模型成果。

## 分母和真实运行边界

分母固定为传入记录中所有 sample_id 的并集，每组缺少的记录继续占据这个分母。driver 必须为每个预登记任务保留记录，包括 not_run；单参数分析函数无法发现所有组都遗漏的预登记题。分析输出列出分母来源、样本 ID 和这个限制，不能把有效预测数作为准确率分母。不同 split 混合、同一 (group, sample_id) 重复、同一 sample_id 的原表、原句或评估标签身份冲突会拒绝分析；重试必须先由调用方按照已登记规则挑选唯一正式记录。

真实运行同时要求 result.mode 为 live_agent、model_calls 为正整数、score.actual_live_execution 为 true。contract_test、tool_demo 和 not_run 不获得真实模型分数；即使工程样例带有“正确”标记，也不计入真实正确数。真实运行的失败和弃答在固定分母中计为未答对。已有真实运行可以显示固定分母的观察正确率；它只在所有记录均已真实运行并具有一致的评分记录时成为完整分析，部分运行同时公开 missing、not_run、contract 和评分异常数。没有真实结果时准确率与区间为 null。

Wilson 95% 区间只对同一组全部题都有真实、有效评分的情况给出，避免把未运行题当作独立伯努利试验。区间针对本轮所选题，不能证明对所有企业任务有效。

## 配对统计

G0 与每一组、G1/G2、G2/A_NOSELECT、G2/B_NOVAL 按同一 sample_id 对齐，保留四格：两组都对、两组都错、基线组错而比较组对、基线组对而比较组错。缺失、非真实、评分异常的配对单独登记，所有格子与异常数之和必须等于固定分母。原表或原句身份冲突拒绝分析。只有所有题对齐且均为真实、有效评分，并确认一题一个不同的原表时才做以下推断；同一原表的多个任务可以计入任务正确率，但不作为独立题生成 Wilson、bootstrap 或 McNemar 推断：

- 正确率差为“改善题数减退步题数”除以固定分母。
- 配对 bootstrap 每次重采样同一对题，10,000 次，固定 seed = 20261006，线性插值的 2.5% 与 97.5% 分位数。记录 seed、次数、样本数和方法；不把每个组单独重采样。
- exact McNemar 使用两类方向相反的变化题数，双侧精确二项检验。没有变化题时 p = 1。小样本尤其变化题少时检验力有限；不显著不能说明等效。多个比较的 p 值是未校正的探索结果，不自动宣称显著优势或因果关系。

## 消融是否真的改变了输入

A_NOSELECT/G2 与 B_NOVAL/G2 使用真实记录。仅选择清单、卡片 ID、准备好的 experience_packet 不证明模型收到经验。必须同时找到 result.experience 中的提供回执、对应 experience_provision 事件、匹配的 packet SHA-256，以及其后 model_input 的用户消息中完全相同的 JSON 包。SHA-256 算法沿用项目的 ensure_ascii=False、sort_keys=True JSON 编码。未提供经验也必须有实际 model_input 和明确无包的记录才确认；缺日志是未知。

分别比较包的整体变化和实际方法内容变化。方法内容包括 representation、text、steps、trigger_types；卡片 ID、版本、来源任务和依赖元数据变化不能单独算成方法干预。内容变化只说明请求中方法文字不同，不自动证明语义不同或模型采用。A 与 G2 的条数不等会单独标为数量控制失败；不能把它归因于选择器效果。两组实际方法内容相同或均为空，标为无有效方法输入变化。经验步骤执行的工具契约检查与语义有效性分开报告，语义执行仍待独立审核。

## 错误和开销

结构工具错误只使用真实运行的实际 tool 事件中明确的 error.code/error_code，不从自然语言描述猜测。以相同 operation + 明确 error code 为键，保留工具名供核对。普通读取工具可以用工具名表示读取操作；通用计算工具缺少具体 operation 时保持未分类，不能猜测为同一种运算。同一原表中重复调用、同题重试、同表多个说法不算独立错误题。跨至少两个不同原表才记为观察到结构错误重复，同时报告原始事件数、不同 sample_id 数、不同原表数和原表身份缺失数。预算拦截等 executed=false 事件不算执行后结构错误。语义重复错误始终 pending_independent_review，计数为 null，不用字符串相似度或模型自述自动认定。

每组开销公开结果中的 model_calls/tool_calls 计数器、实际 model_input/tool 事件数、已报告 token 小计、token 未知的运行数、已知耗时及未知耗时数。失败后的保守计费计数不包装成日志验证的调用次数。缺少 token、未报告调用数不为零或无法确认、reported_calls 少于 model_calls 或 usage_unknown 都使该运行的总 token 未知；保留已报告小计但不以 0 填未知部分。无已核验模型价格时费用为 unknown/null。非真实工程记录单独计数，不混入真实成本。

## 工程验证

离线测试使用明确的合成记录验证手算四格、固定分母、区间、配对重采样、精确检验、实际请求核对、结构错误去重和未知成本。这些测试只证明实现符合协议，不证明经验沉淀能提高真实任务表现。


## 集成接口

公共入口只接收 records，返回新的字典，不修改输入。顶层 by_group 含固定分母、观察正确率、完整真实运行才可报告的 official_accuracy_reportable、Wilson 区间、开销及结构错误；paired 的键为 G0_vs_G1、G0_vs_G2、G0_vs_A_NOSELECT、G0_vs_B_NOVAL，以及已有两组记录时的 G1_vs_G2、G2_vs_A_NOSELECT、G2_vs_B_NOVAL。每项都保存 baseline/comparison，差值始终是 comparison 减 baseline。ablations 的键为 A_NOSELECT 与 B_NOVAL。

顶层 statistical_protocol 固定记录 seed、重采样次数和置信水平。无记录返回 status=no_results 与空 by_group/paired，不能因此构造“0% 成绩”。重复正式记录或冲突原始身份抛出 ValueError，由调用方先处理记录完整性，不能自动取最后一次成功结果。

可单独复用 wilson_interval(successes, total)、paired_bootstrap(baseline, comparison)、exact_mcnemar(wrong_to_correct, correct_to_wrong)、observed_experience_input(record) 与 structural_tool_errors(records)。用于分析的记录及标签不应转交模型或 Agent 工具。真正模型请求是否符合阶段登记与发布权限由 driver 的冻结和审核检查负责，分析函数不替代这些检查。
