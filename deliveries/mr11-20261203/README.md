# FREE / FIELDS：经验核查答复的表示方式对照

本轮针对一个实际失败：来源已经给出范围，模型却把“局部细节没有写”扩大成“整个规则未知”。在相同完整原文、相同问题、相同模型预算和相同最终PATCH下，比较FREE自由答复与FIELDS已知/未给出分栏答复。

## 查看实际结果

- [本轮结果与费用](docs/memory-research-mr11/results-20261203.md)
- [失败、局限和保留/修订理由](docs/memory-research-mr11/failure-analysis-20261203.md)
- [执行前固定方案](docs/memory-research-mr11/scope-check-protocol-20261203.md)
- [FActScore原论文与本项目适配](docs/memory-research-mr11/papers-20261203.md)
- [配对分析](artifacts/memory_research/mr-v11/20261203-scope-fields-v1/paired-analysis.public.json)
- [实际结果图](artifacts/memory_research/mr-v11/20261203-scope-fields-v1/charts/scope-results-v2.png)
- [真实应用结果区截图](artifacts/memory_research/mr-v11/20261203-scope-fields-v1/ui-capture/overall.png)
- [逐槽执行回执](artifacts/memory_research/mr-v11/20261203-scope-fields-v1/ui-summary.public.json)

冻结计划是5份历史公开来源、35个共同问题、每组两次重复：每组70次QA与10个最终修订槽。计划数量不是已完成成绩，实际数量和未运行/失败以链接内结果为准。来源来自LongMemEval-V2公开轨迹中的工作流指南；这是历史开发回归，不是451问官方基准成绩或完整Agent成功率。重复观察不当作更多独立来源。

程序绑定检查、开发助手逐原文核查与最终任务效果分开记录。新候选未自动发布；字段存在、引用可定位和运行completed不等于内容正确，更不证明跨任务复用有效。费用按实际usage与当日价格估算，未知用量不算零，估费不冒充账户账单。

## 在现有项目查看

启动原应用：`.\.venv\Scripts\python.exe -m streamlit run app.py`。原研究集成页面增加“已知信息与未给出细节 · 表示方式对照”，只读真实归档，不连接模型或发布接口。截图是实际组件回放，不是现场模型运行。

执行器为`scripts/run_memory_research_v11_scope_check.py`，支持固定方案准备、冻结、离线预检、真实执行和汇总；具体命令及恢复要求见本轮结果说明。保留原冻结、独立账本和已经执行的请求，禁止删除旧输出、修改评分或覆盖失败后重新求高分。

本目录是经过筛选的增量交付，包含代码、测试、版本与脱敏结果；不包含密钥、私有连接配置、运行数据库、索引、模型权重、原始轨迹全文、完整模型请求/回答及评估端原始记录。需要在既有项目、原来源和本地受控数据环境下复现，不冒充独立下载即可重现的完整数据包。
