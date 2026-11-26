# MR11：用固定证据编号替代逐字抄写的真实对照

2026-11-26完成20次真实形成请求、106374 token。
同一批5份公开指南，两组各两次重复；全部属于开发回归。QUOTE/REF整份草稿绑定均0/10，**本轮形成不成功**。
没有任务正确率或实际采用成绩，没有发布新知识；不把局部定位成功冒充机制收益。

| 组别 | 整份绑定通过 | 局部引用定位 | 助手清单支持项 |
|---|---:|---:|---:|
| QUOTE | 0/10 | 135/138（事后局部） | 48/54 |
| REF | 0/10 | 185/185（事后局部） | 51/54 |

共同失败是20份回复都把顶层object写成字符串，而冻结schema要求text/evidence对象。
REF另有一份输出9条规则，超过8条上限。局部135/138与185/185是在整份失败后逐规则检查所得，
不是整份可用草稿通过率，也不证明所引用文本支持结论。语义计数仅从最终comparison文件读取，
属于开发助手原文检查，不是独立人工审核或官方基准得分；pending不计通过。

[本轮结果](docs/memory-research-mr11/results-20261126.md) · [固定协议](docs/memory-research-mr11/evidence-refs-protocol-20261126.md) · [论文采用边界](docs/memory-research-mr11/papers-20261126.md)

![实际对照](artifacts/memory_research/mr-v11/20261126-evidence-refs-v1/comparison.png)

[实际页面截图及检查](artifacts/memory_research/mr-v11/20261126-evidence-refs-v1/ui-capture/)是已保存结果回放，截图时不调用模型。
最终验收记录：pytest通过2941，跳过1；Ruff状态True，原数据库未变状态True。 工程检查通过不能改变本轮形成失败结论。
昨日结果单独保留：[11月25日报告](docs/memory-research-mr11/results-20261125.md)。

## 复现与回放

完整应用代码见code-snapshot.zip及逐文件哈希清单。本机原项目虚拟环境运行
`streamlit run app.py`，知识库工作区进入“引用抄写与固定编号”。已保存结果回放不会消费模型API。

本轮冻结版本不能删除输出重跑。新的形成实验必须使用独立新版本、固定源清单与量表；
先prepare、preflight，再经授权run。summarize只能读取已有归档并保留历史输出。
运行入口为`scripts/run_memory_research_v11_evidence_refs.py`。reproduction-tools保存实际审计、
汇总、离线检查、预览和截图辅助脚本；它们需要原项目环境与已有本机资料，不是缺数据自动补造工具。

公开包不含密钥、私有config/model.json、环境变量值、数据库、索引、完整runtime轨迹或原始数据。
论文仅包含自行整理的notes与固定版本manifest，不上传PDF、作者实现全文或官方数据/答案。
原始请求继续保存在本机runtime；该包不是带全部数据的一键部署包。
所有费用来自实际usage按单价估算，并非账户扣款账单；未知费用不计零。
