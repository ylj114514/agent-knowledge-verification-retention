# 课堂展示与组员上手：北邮视觉规范改编版

正式总汇报、十周PPT、逐页讲稿和组员指南见 [课堂材料入口](docs/classroom-bupt-v1/README.md)。推荐先读 [快速上手](docs/classroom-bupt-v1/team-quickstart.md)，再按 [十周索引](docs/classroom-bupt-v1/weekly-index.md)分工排练。桌面已有离线阅读入口和分享压缩包。

本次仅完善课堂交付，不修改已冻结实验。官方TabFact固定8题最终V为7/8、K为6/8，不能据此声称沉淀提高准确率。下文“不上传”等为对应历史阶段的边界；用户已授权本次GitHub同步，上传的公开内容快照排除原始PDF、密钥、私有配置、运行数据库、模型与索引。原始文件及本地提交历史继续保留。

---

# 当前研究入口：pb-v2真实公开任务与增量优化

第11页“公开基准增量优化”展示5轮实际开发、冻结后的8题V/K配对和失败。56次真实Agent运行，最终V7/8、K6/8，未证明知识沉淀增益。请查看[运行说明](README-public-iteration.md)、[实际验收](docs/public-iteration-acceptance.md)及[论文应用](docs/pb-v2-paper-methods.md)。旧资料、索引、卡片、审核和历史记录完整保留，本轮不上传远程。

以下为此前各阶段原说明，成绩与边界保持其历史含义。

---

# 当前研究入口：pb-v1公开基准与知识交付

请查看 [本轮说明](README-public-benchmark.md)、[实际验收](docs/public-benchmark-acceptance.md) 和 [课堂演示](docs/public-benchmark-demo.md)。原A/B/V/K、资料、索引和历史成果保留。16次真实公开实验均在预算内未形成有效最终答案，不能声称准确率提高；详细失败记录已交付。

---

# 企业情报知识库构建与知识沉淀机制研究

GitHub保存与首次运行说明见 [README-GitHub.md](README-GitHub.md)。仓库保留代码、文档、已登记解析资料、评估器标注和历史实验记录；原始PDF、模型权重、索引、密钥与运行数据库保留在本机。下文“不上传”等表述是此前阶段的历史边界，2026-10-05用户已授权本次GitHub保存。

本轮增量版本 **rn-v1** 已完成核验、方法迁移规则、独立V/K评测和模拟更新检查。入口为“研究结果与人工复核”。实际结果、复现说明和边界见 [README-research-next.md](README-research-next.md)，验收见 [docs/research-next-acceptance.md](docs/research-next-acceptance.md)。在线K尚未主动查询知识，不能声称记忆提高正确率；下面的旧阶段记录保留其历史含义。

当前研究入口是 **V：知识核验与维护 Agent** 和 **K：受管理知识沉淀**。逐条核对说法、原文、来源版本、单位、上下文和计算；候选知识经过程序校验和可信角色审核后，按权限、对象和时间用于新会话，并保留来源更新与版本记录。企业研发投入分析仅作为测试场景。本阶段已验证机制可运行，没有证明它提高任务正确率。第三阶段说明见 [README-knowledge-retention.md](README-knowledge-retention.md)。

启动方式保持不变。新的默认页面、六类核验样例、真实运行与候选记录说明见 [README-verification.md](README-verification.md)，实际现状见 [docs/current-state-verification.md](docs/current-state-verification.md)。原 A、B 页面、数据、索引、标注和历史记录全部保留；下面是历史阶段说明。

现有应用保留 A（基础 Agent），并增加 **B：RAG Agent，无长期记忆**。第二阶段的安装、索引重建、三种检索对照和实际运行说明见 [README-stage2.md](README-stage2.md)。下文保留第一阶段基础说明与历史验收边界；后续成果保存在独立的第二阶段文件中。

本项目建立指定资料分析的单 Agent 基线：读取企业研发投入和营业收入，比较企业或年份，统一金额单位并计算研发强度，生成带原文位置的报告。页面可查看来源、实际工具结果和 SQLite 运行记录。本阶段不使用向量检索或跨会话长期记忆，也不上传远程仓库。

## 安装与启动

本机交付目录已准备独立的 Python 3.12 虚拟环境。直接在 PowerShell 中启动：

```powershell
Set-Location -LiteralPath 'D:\大四上实验课'
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

默认浏览地址是 `http://127.0.0.1:8501`。也可运行 `start.ps1`；它只调用项目 `.venv`，不会改系统执行策略或自动安装依赖。

在其他机器或需要重建环境时，使用 Python 3.11 或以上。锁定依赖在 Windows、Python 3.12 环境生成，建议使用 Python 3.12。以下在 PowerShell 中执行：

```powershell
Set-Location -LiteralPath 'D:\大四上实验课'
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock.txt
.\.venv\Scripts\python.exe -m pip install -e . --no-deps
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

如果 `py` 没有登记 Python 3.12，用已安装的 Python 3.11+ 可执行文件替换创建环境的命令。本机实际使用的命令是：

```powershell
& 'C:\Users\52697\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' -m venv .venv
```

虚拟环境不应跨路径搬运；在最终项目目录重新创建。需要修改模型配置或环境变量时，先停止已运行的页面服务，再从同一个 PowerShell 会话重新启动。

## 模型连接

编辑 `config/model.json` 的模型名称、服务地址与预算。服务需要兼容 Chat Completions 工具调用；能处理普通对话不代表支持此 Agent 所需的工具调用。配置示例的模型名称默认留空，避免误发付费请求。

```json
{
  "model_name": "填写服务实际提供的工具调用模型名",
  "base_url": "https://your-provider.example/v1",
  "api_key_env": "ENTERPRISE_AGENT_API_KEY",
  "temperature": 0,
  "max_model_calls": 8,
  "max_tool_calls": 18,
  "timeout_seconds": 120,
  "request_timeout_seconds": 30,
  "max_output_tokens": 3000
}
```

真实服务参数以提供方为准。密钥只设置在启动页面的同一个进程环境中，不写入 JSON、源代码、标注文件或实验日志。可以使用隐藏输入，避免把密钥写进命令历史：

```powershell
$taskSecret = Read-Host '输入模型服务密钥' -AsSecureString
$env:ENTERPRISE_AGENT_API_KEY = [System.Net.NetworkCredential]::new('', $taskSecret).Password
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

页面只检查配置与环境变量是否具备，不显示密钥，也不提供会进入会话记录的密钥输入框。变量名变更时同步修改配置与启动环境。未配置模型时真实 Agent 按钮禁用，资料读取与工具演示仍然可用。

## 资料与标注

`data/raw` 保存原始真实 PDF 和明确标为虚构的模拟文本；`data/corpus/catalog.json` 登记公司、报告期、发布日期、URL、文件哈希、解析状态和页码导航；`data/corpus/pages` 保存带 PDF／印刷页码的页内文本。原始文件不因标注而修改。解析校正单独留痕，保留表头、单位和上下文；未经核对的解析结果不应被称为完整人工校验。

`data/evaluation` 是评估器专用目录，包含问题、支持证据、原始数值与单位、指标口径、计算程序、标准答案、是否可回答以及划分文件。Agent 的工具没有读取该目录的入口；任务工作台也不会加载测试标签。训练集用于形成经验，开发集用于调参，测试集在配置冻结以后使用，不要求微调模型。同一事实和计算题的改写按组划分；企业／年份留出与虚构案例的成绩分开报告。

交付包已经包含资料、解析结果与标注，首次启动无需重新生成。下面的命令会重新生成对应文件；修改过资料或标注后，先备份并检查差异。

重新下载与解析、再生成标注：

```powershell
.\.venv\Scripts\python.exe scripts/collect_data.py --download
.\.venv\Scripts\python.exe scripts/build_annotations.py
```

下载依赖来源网站与网络。原始 PDF 用于本地课程研究，保留其来源与著作权；本阶段没有远程上传。若来源文件发生改变，以哈希和登记记录识别，不应默默把已标注资料换成新版本。

## 运行与核验

| 操作 | 命令或入口 |
|---|---|
| 三种工具演示 | `python scripts/run_tool_demos.py` |
| 本地交付验收 | `python scripts/verify_project.py` |
| 关键测试 | `python -m pytest` |
| 静态检查 | `python -m ruff check src tests app.py scripts` |
| 对已有预测评分 | `python -m enterprise_agent.evaluate --split test --predictions predictions.jsonl --output artifacts/test_metrics.json` |
| 已配置模型后的真实评测 | `python -m enterprise_agent.evaluate --split test --run-live --output artifacts/live_test_metrics.json` |

命令中的 `python` 指 `.venv\Scripts\python.exe`。在开发集调好模型与预算之后，才运行冻结测试集；反复使用测试答案调整提示词会使测试结果失去独立性。

`runtime/audit.sqlite3` 保存实际任务与事件。页面的“运行记录”可导出单次任务；`artifacts/tool_demo_runs.json` 保存三种实际工具案例，`artifacts/verification.json` 保存交付核验。系统提示词位于 `prompts`。接口测试会使用可控的注入模型，只验证图执行、预算和报告约束，不当作真实模型能力。

运行模式必须一起报告：

- `live_agent`：实际模型连接运行；没有配置时可以留下失败记录，但没有真实分析报告。
- `tool_demo`：实际工具读取、换算或计算；未调用模型。
- `contract_test`：注入模型的接口与控制流程测试。

第一阶段交付时没有可用模型接口完成真实 Agent 验证；当时的工具与页面测试不能替代真实 Agent 结果。第二阶段实际模型运行、成功与失败记录见 `artifacts/live_A_demos.json` 和 `artifacts/live_B_demos.json`；不能将工具输出或预设回答算作模型运行。

## 项目结构与维护

| 位置 | 职责 |
|---|---|
| `app.py` | Streamlit 任务、来源、工具演示、记录和规范页面 |
| `src/enterprise_agent` | 单 Agent 图、配置、资料工具、运算、报告检查、审计和评估 |
| `data` | 原始资料、模型可读语料与独立标注 |
| `prompts` | Agent 系统提示词 |
| `tests` | 工具、流程、持久化、标签隔离与页面测试 |
| `docs` | 架构、演示与架构决策 |
| `artifacts` | 实际运行与验收结果 |

阅读 [架构图与说明](docs/architecture.md) 和 [三种演示步骤](docs/demo.md)。修改功能前检查 `SPEC-stage1.md` 与 `AGENTS.md`，对接口和数据规则写明原因，运行相关测试后建立本地 Git 检查点。密钥、虚拟环境和运行数据库不提交；本阶段禁止上传远程仓库。

## 第三阶段入口

受管理知识沉淀已增量接入原应用“知识沉淀”页，A/B/V 保留。第三阶段运行说明见 [README-knowledge-retention.md](README-knowledge-retention.md)，项目全流程及架构讲解见 [docs/project-guide.md](docs/project-guide.md)。具体结果与限制见 [docs/knowledge-retention-acceptance.md](docs/knowledge-retention-acceptance.md)。
