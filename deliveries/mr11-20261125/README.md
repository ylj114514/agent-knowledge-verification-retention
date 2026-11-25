# MR11-B：条件与操作分别保存的真实对照

2026-11-25完成20次形成请求，5份公开指南（3新、2回归），不是官方任务成绩。SINGLE引用绑定2/10、MULTI5/10；助手清单保留52/54对49/54；token26580对29004。未证明语义或任务收益，未发布知识；不隐藏负面结果。

[研究报告](docs/memory-research-mr11/results-20261125.md) · [固定协议](docs/memory-research-mr11/multirule-protocol-20261125.md) · [论文采用](docs/memory-research-mr11/papers-20261125.md)

![实际对照](artifacts/memory_research/mr-v11/20261125-multirule-v2/comparison.png)

[实际页面截图](artifacts/memory_research/mr-v11/20261125-multirule-v2/ui-capture-v2/MULTI-summary.png)是结果回放，不是截图时调用。已接入原应用integration工作区；新代码完整快照见code-snapshot.zip，根目录仍保留历史版本。

完整离线检查2852通过、1跳过、Ruff通过、原数据库未变。引用核验、语义核验、实际采用、任务效果分别记录。初步助手评分曾细化范围解释；新来源初评完整文件未留备份，变化快照与缺口如实记录，不能算模型改善。

## 本机复现/回放

在原项目虚拟环境启动 `streamlit run app.py`，知识库工作区显示“条件与操作分开保存”。只读回放不消耗模型费用。原有runtime数据不可从本公开包推断或补造。

新的形成运行需先复制为独立实验版本、固定完整源清单和量表，再依序运行 `scripts/run_memory_research_v11_multirule.py prepare`、`preflight`、`run`。原版本已冻结，不能删除输出重跑。`summarize`仅分析既有归档，会保留旧汇总。需要本机登记来源、对应哈希、环境密钥和允许时段；该包不含完整轨迹/官方答案/数据库/索引/密钥，不是含数据一键部署包。

原始请求本机runtime保留；共享内容只含代码、来源清单、形成草稿/引用、脱敏检查和图表。全部成本是usage估算，非账户账单。
