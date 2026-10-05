# B：RAG Agent，无长期记忆

用户本次列出的第二阶段要求是本规格的授权与验收依据。保留 A 的提示词、数据、工具入口与 Git 标签 A-stage1；不重建应用，不上传远程。

## 模块与依赖

| 模块 | 职责 | 依赖 |
|---|---|---|
| evidence-index | 从 data/corpus 构建可追溯片段，保存模型及来源哈希 | 原资料目录 |
| retrieval | BM25、固定 BGE、RRF；公司、报告期和可用日期过滤 | evidence-index |
| rag-agent | 增加 search_evidence / read_evidence，复用有限工具循环和报告检查 | retrieval、A |
| retrieval-eval | 只在评估器读取支持证据，开发集选择参数、冻结后测试 | retrieval |
| rag-ui | 在现有页面选择 A/B，展示检索条件、原文、调用和报告 | rag-agent、retrieval |

实施顺序：定义接口 → 片段/BM25 → BGE/RRF → Agent 与页面接入 → 开发集选择参数 → 冻结测试与真实案例 → 保存版本 B。

## 检索与索引约束

索引输入只能来自已登记 data/corpus/catalog.json 与对应页文件。保留完整原文布局、文档 ID、公司、报告覆盖期、发布日期、文件哈希、解析状态、PDF 页/印刷页和行区间。切分方式固定并记录版本；表格按布局保留表头、单位、行列空白，不把抽取失败当作可靠表格。

BGE 初始工程选择 BAAI/bge-small-zh-v1.5，固定源 revision 7999e1d3359715c523056ef9478215996d62a620；该选择基于中文 CPU 工程约束，不是测试成绩。记录 CLS 池化、归一化、查询指令、token 上限与真实权重哈希。BM25 记录 tokenizer、k1、b。RRF 记录排名从 1 开始及 sum(1/(constant+rank))、候选深度和 top-k。

公司/报告期/available_on 过滤在三种检索排名前应用，available_on 表示截至该日期已公布的资料，不表示报告覆盖期。按指定版本读取，来源更新后重建新索引，旧 ID 不得悄悄指向新文本。

## 公共接口

`EvidenceIndex(root, config=None).search(query, mode='rrf', top_k=None, doc_ids=None, companies=None, report_periods=None, available_on=None, rrf_k=None, candidate_k=None)` 返回 `{ok, mode, query, filters, index_version, config, results}`。

`EvidenceIndex.read(evidence_id, doc_ids=None, available_on=None)` 返回与 A 的 read_fragment 兼容的原文证据：evidence_id/doc_id/document/company/report_period/url/sha256/pdf_page/printed_page/line_start/line_end/raw_text/text，另加 source_version/index_version。检索结果可以提供摘要导航；最终引用必须先由 read_evidence 实际读取。未实际读取的 ID、越过本任务资料范围的 ID 不得用于报告。

`run_agent(..., variant='A', retrieval_options=None)` 保持 A 默认接口；B 接入新工具和独立提示词。每次记录 variant、索引版本及检索参数，不读取跨会话记忆。数值沿用确定性计算与报告引用检查。

## 评测

参数选择仅使用 dev；预先给出有限候选配置。测试年报可检索，测试标签不可索引。人工支持证据以 doc/page/line 范围匹配，记录完整覆盖与至少重叠两类指标，说明标注不是所有相关段落的穷尽枚举。不把没有支持证据的不可回答题计入 Recall 分母；另报检索返回情况与拒答。

保留逐题排名、配置、数据/标签/程序哈希及选择依据。多证据题报告支持证据召回和所有所需证据是否齐全。区分检索缺失、检索命中但未读取、读取/口径错误、运算错误、报告/引用无效及无法判断。没有真实模型运行时不声称真实 Agent 正确率。

## 验收命令与边界

运行：`.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1`。
测试：`.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider`。
检查：`.venv\Scripts\python.exe -m ruff check src tests app.py scripts`。

索引、模型和原始 PDF 本地保留并提供重建命令；密钥只从环境变量读取。未经授权不读取或迁移凭据。原数据、标注和第一阶段实验保留，不预设 RRF 更好。
