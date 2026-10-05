# RAG 质量验收：QA-v1

本阶段在原项目上增加核验、评测和候选修订记录。原 A/B/V Agent、6 份真实年报、4 份虚构资料、已有标注、当前索引和旧运行结果保留。B/V 仍无跨会话长期记忆。

## 打开页面

在项目目录的终端中运行原有启动脚本，或：

```powershell
cd D:\大四上实验课
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
```

模型密钥仍使用配置指定的环境变量 `ENTERPRISE_AGENT_API_KEY`。新终端须继承已配置的环境变量；网页“模型已配置”不能代替实际接口成功。没有接口时可进行工具核验，但页面明确标为工具演示、模型调用为零。

选择“RAG质量验收”：按资料范围、公司、报告覆盖期、截至日期检索；选择实际证据片段后，对照原始文件重新抽取文本、解析页相邻上下文、单位表头和限定条件位置。登记链接和文件哈希只说明来源可追踪，不能代替内容核实。

页面中的“内容修订版本与候选复用建议”展示独立候选的修订前后文本、哈希、来源版本、修订理由和实际确定性检查。两个示例均明确为人为模拟错误，原始资料和有效索引未改变。候选方法待人工审核，没有发布到正式记忆。

## 已保存的验收记录

`artifacts/rag_quality/qa-v1/baseline.json` 是修改前147项文件的哈希及旧任务/事件快照。`corpus_audit.json` 和 `traceability.jsonl` 保存片段与解析页的核对、来源元信息和风险；`source_comparison_followup.json` 追加空白变化诊断，没有替换初次审计。`visual_source_review.json` 保存本轮两页视觉抽查，复核者是助手，独立人审仍待完成。

`live_dev_runs.json` / `live_test_runs.json` 保存真实 B 模型运行及实际工具记录；`summary.public.json` / `cases.public.json` 是评估器导出的页面专用结果。`history/` 保留此前公开评估代次。`*.evaluation-only.json` 是评分端资料，页面和 Agent 工具不读取。

`live_probes_runs.json` 和 `probes.public.json` 分别保存三次真实模型诊断与独立工具核对。这些是虚构资料的更正前/后和金额缺失诊断，不计入未见测试正确率。

## 复现实验

现有索引版本为 `7121113f31172d8a8ee5648a`。BGE固定为 `BAAI/bge-small-zh-v1.5`、revision `7999e1d3359715c523056ef9478215996d62a620`；top-k=5、candidate-k=20、RRF常数60，Agent使用原BM25配置。切分与更多参数见基线及冻结文件。本轮不依据测试结果调参。

```powershell
.\.venv\Scripts\python.exe scripts/capture_quality_baseline.py --check
.\.venv\Scripts\python.exe scripts/evaluate_rag_quality.py --split dev --predictions artifacts/rag_quality/qa-v1/live_dev_predictions.jsonl
.\.venv\Scripts\python.exe scripts/evaluate_rag_quality.py --freeze
.\.venv\Scripts\python.exe scripts/evaluate_rag_quality.py --split test --allow-historical-test --predictions artifacts/rag_quality/qa-v1/live_test_predictions.jsonl
.\.venv\Scripts\python.exe -m pytest -q
```

真实运行入口为 `scripts/run_quality_agent_cases.py --split dev|test|probes`，只读取公开问题的id/question/doc_ids，拒绝额外标签字段。test必须已有冻结文件。重复运行会保留所有实际尝试；重复问题的预测指针不能当作独立样本，重新实验应建立新的实验版本，不能覆盖冻结方案或为了通过而删除失败记录。

语料审计和模拟版本的创建入口分别为 `scripts/audit_quality_corpus.py`、`scripts/audit_quality_corpus.py --followup`、`scripts/demo_quality_revision.py`。已存在的同名产物拒绝覆盖，后续实验应按脚本参数选择新的输出位置。独立诊断评分入口为 `scripts/assess_quality_probes.py`，也拒绝覆盖本轮评估。

原索引仍可用原 `scripts/build_index.py --config <新检索配置文件>` 重建；新配置中的index_dir应使用独立目录。本轮没有改变解析和索引，不应将重建输出覆盖旧版本。任何后续切分/模型修复都必须另存索引版本并重新冻结实验。

## 指标和边界

完整证据 Recall@5：在可回答题中，取人工支持区间数作分母；前5个片段的行区间并集覆盖整个支持区间才算找到。重叠Recall只要求至少一行交集，不能混用两者。另列题全部证据覆盖率、事实组均值和真实/虚构子集。不可回答题不进入正证据分母；有限支持标注不用于估算Precision。

Agent的数值、任务单位、声明年份、口径、工具计算、逐说法引用和证据不足处理分别报告。自动可判定项的通过率分母为pass+fail，同时列出应检查题数、未运行和待人工复核数。复杂表格关系、调整口径及自由解释不能用模型自评分代替人工核验。

现有test之前已经使用过，本轮冻结后的22题是固定回归，不能称新的独立未见测试。dev只有海尔真实资料，没有虚构题，虚构开发检索分母为零。两个新增模拟开发检查仅用于验证局部修订流程，不证明RAG效果提升。

正式验收结论、逐题问题和未完成项见 `docs/rag-quality-report.md` 及同目录质量产物。不能把“页面可用/工具成功/片段对应解析页”表述为“知识库已经全面可靠”。

## QA-v2：计算评分修订

最终测试发现QA-v1评分器对单位转换的程序接口、未要求的小数精度处理不正确。原始成绩及误报保留，不修改原Agent回答或QA-v1冻源码。新增独立QA-v2版本，先开发复核、再冻结、再对同批历史测试重评；仅修计算评分，其他分项的人工复核边界保留。

```powershell
.\.venv\Scripts\python.exe scripts/review_quality_calculations.py --split dev --predictions artifacts/rag_quality/qa-v1/live_dev_predictions.jsonl
.\.venv\Scripts\python.exe scripts/review_quality_calculations.py --freeze
.\.venv\Scripts\python.exe scripts/review_quality_calculations.py --split test --allow-historical-test --predictions artifacts/rag_quality/qa-v1/live_test_predictions.jsonl
```

已完成的QA-v2产物保留，重复实验应建立新版本。页面展示QA-v2公开投影；QA-v1最后原成绩保存在 `qa-v1/history/*-sealed-QA-v1-test/`，前后文件哈希在 `public_projection_manifest.json`。不要运行旧评测命令后把页面暂时恢复的旧误报当作最终结果，也不要将计算评分改正说成Agent能力提升。

当前页面公开投影revision2已适配QA-v2的检索返回对，使用其中的实际汇总对象，逐题排名保留在QA-v2原产物中；首次投影、9项页面失败和最终227项通过记录均保留。`public_projection_v2.json`记录这一接口修正。已经发布的同名投影不会再次写入，后续实验应创建新的投影版本。

复现实验须保留登记文件的字节版本（包括换行）和锁定依赖；若Git检出、人工修改或依赖更新使指纹变化，门禁会拒绝沿用旧冻版。保留原产物，使用新的实验目录/索引版本重新核验，不修改旧文件哈希来绕过门禁。
