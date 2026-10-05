# 知识核验与维护：本次增量交付

本项目核验供 Agent 使用的知识内容，研究如何形成可审核的知识候选。企业研发投入是测试场景。默认页面为“知识核验”，原 A 基础 Agent 和 B RAG Agent 保留在“企业分析测试场景”。没有新建另一套应用。

## 启动和操作

继续使用已有环境：

```powershell
Set-Location -LiteralPath 'D:\大四上实验课'
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

打开 `http://127.0.0.1:8501`。选择核验样例或输入一条具体说法，指定允许读取的资料、公司、报告期、来源版本、证据 ID，以及数值/单位或候选片段。每条说法分别检查；Agent API 支持一任务 1–10 条说法，页面先支持一条。

“执行确定性核验并保存候选记录”是实际工具执行，模型调用为零。“运行真实知识核验 Agent”才由配置的工具调用模型决定查证步骤。两种结果分别记录，不能混称模型实验。缺少模型配置或密钥时，真实按钮禁用；连接失败保留错误，不生成预设回答。

模型名称、连接地址、环境变量名称与预算仍在本地 `config/model.json` 配置。密钥只存在于启动进程的环境变量。新开 PowerShell 时需要设置变量，已运行页面不会自动继承后来设置的变量。隐藏输入方法见原 README 的“模型连接”。不要把密钥填入 `api_key_env`，该字段只填变量名称。

## 实际检查链

```mermaid
flowchart LR
  A[拆成具体说法] --> B[限定公司、报告期、来源版本]
  B --> C[检索或直接读取证据和上下文]
  C --> D[重新读取原始来源并检查哈希]
  D --> E[片段、单位、数值和计算检查]
  E --> F{自动证据是否充分明确}
  F --> G[支持或矛盾]
  F --> H[不足或人工复核]
  G --> I[追加问题和候选建议]
  H --> I
  I --> J[人工审核待办：本阶段不发布长期记忆]
```

V 继续使用原有单 Agent LangGraph 循环、BM25/BGE/RRF 检索和确定性计算。新增 `read_source_page`、`read_evidence_context`、`check_claim`、`save_verification_record`；预算由配置和页面提供。最终报告只能引用当前任务实际保存的记录，模型不能凭自评生成一个“已核验”的状态。文本说明单独标为模型解释。

四种状态的条件：

| 状态 | 判断条件 |
|---|---|
| 证据支持 | 原文能明确关联指标、数值、单位和来源范围；只覆盖实际检查字段，不证明额外自由解释 |
| 证据矛盾 | 原文明确对照的值、单位、公司或报告期冲突，或工具算出的结果不同 |
| 证据不足 | 没有证据、证据没有指标/必要条件、未公开或缺资料；检索未命中不是错误证明 |
| 待人工复核 | 多列和年份对应不清、解析差异、口径/语义解释无法自动确认 |

自动规则范围有意限定：不能因出现相同数字就认定整句话正确，不能把 PDF 文本重新抽取一致说成视觉表格已经可靠。含复杂列关系或额外语义判断的内容需要人工复核。

计算能确认算术结果相同或发现算错；操作数的来源及财务含义未核实时，正确算术仍保留人工复核。年报覆盖期与表中数据所属期分别检查；补查证据不能掩盖原引用不支持的问题。

## 记录及数据边界

每条候选记录包含 `claim_id`、待核验说法、任务/会话编号、来源版本、证据位置和原文、实际检查方法、状态、问题类型、候选建议、待确认事项、创建时间、`review_status=pending`、`publication_status=candidate_only`。详细机器格式由 `verification.py` 与实际导出的记录给出。来源版本使用登记文件 SHA-256，PDF 页码与印刷页码分别保存。

问题类型为：来源信息缺失、解析错误、上下文遗漏、公司或报告期不匹配、单位或口径错误、计算错误、引用不支持结论。状态与问题类型分别表达；例如引用里没有净利润指标，应记“证据不足 + 引用不支持”，不能推导净利润说法一定为假。

`runtime/audit.sqlite3` 继续追加实际调用与报告。`runtime/verification.sqlite3` 只追加待审核候选，有防止 UPDATE/DELETE 的约束；页面仅提供只读查看。候选记录不进入资料索引，不作为跨会话正式记忆，不自动批准、发布或覆盖来源。原始文件、已有索引和旧记录以独立基线哈希/行记录核对保留。

六类样例使用已登记虚构资料：正确内容、错误单位、错误报告期、遗漏限定条件、引用不支持、资料缺失。人为改写的说法明确标为模拟错误，只改输入，不改原始语料。另有真实海尔 2024 年报单行事实验收。样例输入在 `data/verification_inputs`；验收标签在独立 `data/verification_evaluation`，仅验收脚本读取，不被 Agent、页面或索引读取。标签依据原文、限定计算与保守判断条件，不由同一个模型生成答案作为标准。

## 复现与验收

```powershell
# 实际工具样例；不调用模型
.\.venv\Scripts\python.exe scripts/run_verification_demos.py
# 已配置进程密钥后，真实 Agent 三类验收
.\.venv\Scripts\python.exe scripts/run_verification_demos.py --live --examples correct_content wrong_unit insufficient_evidence
# 独立评估既有实际记录；不调用或训练模型
.\.venv\Scripts\python.exe scripts/evaluate_verification.py
# 旧资料和记录保留核对
.\.venv\Scripts\python.exe scripts/preserve_project.py --check
.\.venv\Scripts\python.exe -m pytest
```

运行记录追加到 `artifacts/verification_demo_runs.json`，验收结果为 `verification_demo_assessment.json`，测试结果为 `test_results_verification.txt`。所有尝试保留，失败不计成功；工具演示、合同测试、真实 Agent 分开报告。小样例用于验收流程，不代表生产准确率，也不能证明长期记忆有效。

核验系统提示词是 `prompts/system_verification.txt`；定位规范和能力图是 `SPEC-verification.md`；实际现状与历史运行边界见 `docs/current-state-verification.md`。本阶段不上传远程仓库。

本次最终结果：165 项回归通过，7 次真实模型核验完成；详细样例、失败修复与未完成边界见 [docs/verification-acceptance.md](docs/verification-acceptance.md)。这不是长期记忆效果对照实验。
