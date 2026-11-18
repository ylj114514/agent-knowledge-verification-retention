# 本轮研究的查看与复现

本轮实际主任务是 LongMemEval-V2 的文本流程记忆读取，使用项目原有32道开发题。不是新的正式测试，不是完整网页Agent成功率。两轮均先冻结输入、离线检查，再进行真实DeepSeek调用，调用完成后才读取官方标签评分。第一轮失败及第二轮结果分别保存，不能混成一个更高分。

## 从页面查看

在项目根目录执行 `.venv\Scripts\python.exe -m streamlit run app.py`，打开已有“知识库与经验流程”入口。新增“流程经验检索研究 · MR10”和第二轮字段消融区。可以查看每次重复的32题正确数、逐题结果、接口失败和重试状态，并选择原始问题展开两组实际送模原文。页面只读已保存结果，不发起付费模型调用。

原始记录位置：

- 第一轮 `artifacts/memory_research/mr-v10/20261118-segments-v2`；最早离线检查失败另保留在 `20261118-segments`。
- 第二轮 `artifacts/memory_research/mr-v10/20261118-fields`。
- 两轮的 `summary.public.json` 是固定分母官方评分，`per-task.public.json` 是逐题首次/恢复后结果，`evidence-view.public.json` 是实际问题与输入证据；`source-audit.public.json` 检查输入冻结、来源字符位置及受保护文件。
- 对应 `runtime/memory_research/mr-v10/<版本>/reader-inputs.json` 是调用前冻结输入；`mr-v8/requests` 保存每次真实请求与返回；`mr-v8/budget.sqlite3` 是独立账本。这些运行原件不随公开代码上传。

## 代码与过程

`workflow_memory_segments.py` 在完整原网页树中生成可回查片段，按BM25排序并在24,000字节内装包；`workflow_memory_fields.py` 只改变检索字段，动作不参与排名但仍存在返回证据中。已发布知识卡、数据库状态机、权限、财务RAG索引和Agent公共提示词均未修改。

`run_memory_research_v10.py` 与 `run_memory_research_v10_fields.py` 分别支持 `prepare/preflight/run/analyze` 四阶段。版本输出拒绝覆盖。复现时不能删除旧目录来强行重跑：复制为新执行器、设新VERSION、写新方案/独立授权账本、冻结新执行器及所有依赖；同一32题此后仍属回归。旧代码依赖项目内已登记MR9数据与固定官方评分器，不自动下载或把当前未知数据当作原数据。

准备阶段只读取 `ingestion/reader/questions.public.jsonl`、`history-order.public.json` 及受限投影轨迹。完整官方来源版本与下载哈希见MR9 `ingestion/acquisition.public.json`。仅由评估端在调用前登记不可逆标签文件哈希，prepare/preflight/run安装路径守卫拒读评估目录；analyze才校验哈希并读标签。

模型连接来自本机 `config/model.json` 指定的环境变量，代码不含密钥。`preflight` 的128次模拟请求仅是线缆与输入契约检查，不算真实模型成绩。`run` 的每个槽最多一次传输重试，所有失败保存；HTTP状态不可辨认或连续接口失败时保留检查点，不能用替代答案补齐。

离线验证命令：

```powershell
.venv\Scripts\python.exe -m pytest tests/test_workflow_memory_segments.py tests/test_workflow_memory_fields.py tests/test_workflow_memory_ui.py tests/test_workflow_memory_fields_ui.py -q -p no:cacheprovider
.venv\Scripts\python.exe -m ruff check src tests app.py scripts --no-cache
```

全项目测试使用已有 `run_pr3_checks` 的隔离副本与原库写入保护；本轮完整测试记录另存各版本 `checks-full`。不将通过数量当作研究效果。

## 解释成绩时要保留的区分

每组64个结果行是32题各做两次。配对区间按32题成簇抽样。主要分数按首次请求计算，接口失败与UNKNOWN仍在分母；恢复后分数单列。官方确定性评分可能严格要求词形或流程关键词，边界案例保留原评分并另作助手核查，不能偷偷放宽评分涨分。

费用按官方公开峰时单价估算缓存命中、未命中输入与输出；存在用量未知请求时只给已知部分，不等于用户真实账单。缓存热度、传输失败与检索时间均单列，不能把接口恢复或缓存变化全归因于知识机制。

本轮候选是历史流程来源的检索实现与配置，不是已审核发布的经验卡。原文一致、权限通过、工具可用分别是工程性质；实际理解、采用与任务成功仍要另证。
