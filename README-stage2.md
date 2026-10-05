# B：RAG Agent，无长期记忆

本版本在现有工程中增加企业资料知识库、BM25/BGE/RRF 三种检索、可用日期过滤、搜索和读取证据工具以及检索对照。A 的入口、原始资料、原标注、提示词与旧验收记录保留。页面默认 B，可切换 A；本阶段没有长期记忆，也没有上传远程仓库。

## 本机启动

D 盘 `.venv` 已安装 B 所需依赖。关闭旧服务后，在 PowerShell 中执行：

```powershell
Set-Location -LiteralPath 'D:\大四上实验课'
$taskSecret = Read-Host '请输入模型 API 密钥' -AsSecureString
$env:ENTERPRISE_AGENT_API_KEY = [System.Net.NetworkCredential]::new('', $taskSecret).Password
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

地址为 `http://127.0.0.1:8501`。若端口由其他服务占用，添加 `--server.port 8502`。密钥只在该窗口和它启动的程序中生效；新开窗口要重新设置。目前不自动读取 `.env`。仅看来源与真实检索工具时可以不提供模型密钥。

`config/model.json` 是本机连接配置，不进入 Git。`api_key_env` 填写环境变量名称 `ENTERPRISE_AGENT_API_KEY`；`model_name` 和 `base_url` 填服务商的真实参数。已授权的本次验证使用配置的 DeepSeek 接口、`deepseek-flash` 和关闭思考模式；实际成功或失败要以 SQLite 与导出记录核对。

## 在其他机器重建

使用 Python 3.12；创建自己的虚拟环境，虚拟环境不应跨目录搬运。锁文件包括固定 CPU 版 PyTorch 的官方软件源：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-rag.lock.txt
.\.venv\Scripts\python.exe -m pip install -e . --no-deps
```

从 Git 恢复时，复制 `config/model.example.json` 为本机的 `config/model.json`，再填写连接参数并按上面的方式设置环境变量密钥。

原始 PDF、登记目录与页文本已在本地交付。若恢复到其他位置，先按来源目录和 `data/manifest.json` 校验原始文件与页文本，再建索引。代码历史不包含模型、索引、PDF 或运行数据库，需要保留本地目录或按公开 URL 重新获取；未推断企业文件具有开放再发布许可。

## 重建知识库

```powershell
.\.venv\Scripts\python.exe scripts/build_index.py --download-model
```

模型已下载时可省略 `--download-model`。BGE 固定为 `BAAI/bge-small-zh-v1.5`，revision `7999e1d3359715c523056ef9478215996d62a620`；原始权重、本地文件 SHA-256、真实向量形状、切分方式及解析/截断统计保存在 `artifacts/index_build_manifest.json`。这里只索引 `data/corpus` 登记的原文；`data/evaluation` 的答案、支持证据标签和计算标签只供评估器读取。

公司、报告覆盖期与公告可用日期是不同条件。例如一份覆盖 2024 年、在 2025 年公布的报告，在 2024 年底当时不可用。三种检索都先执行条件过滤，再在允许的资料里排名。

阅读 [切分、模型与检索说明](docs/retrieval.md)。表格原始空白、列头、单位和上下文随证据返回；启发式切分不代表可靠单元格恢复，复杂跨页表仍需读取相邻页并核对 PDF。部分长表在 BGE 输入中截断，读取的原文保持完整；这也是可能漏检的原因。

## 参数选择与检索对照

现有冻结文件已记录本次开发集选择，首次使用不需要再次调参。以下命令用于明确重新开展一轮实验：

```powershell
.\.venv\Scripts\python.exe -m enterprise_agent.retrieval_eval --select-dev
.\.venv\Scripts\python.exe -m enterprise_agent.retrieval_eval --split test
```

有限候选为 top-k 3/5/8、RRF 常数 30/60，候选深度固定 20。开发集目标是三种方法完整支持证据召回的组平均；同分选择更小 top-k，融合常数同分保留 60，默认模式同分优先 BM25 以节省语义推理开销。模型与切分按中文 CPU 工程约束固定，不以测试标签调节。

冻结配置在 `config/retrieval_frozen.json`。开发集只有十题、三个来源/事实组，参数选择的代表性有限。测试评分在冻结后进行；不要根据测试错题反复改配置再报告为同一次独立评测。

对照保存逐题排名、实际配置、原文位置、评分以及数据/标签/评估程序哈希。`artifacts/retrieval_test_summary.json` 是页面可展示的聚合汇总；逐题结果与错误案例属于评估材料，不进入模型索引。完整支持 Recall 的分母是可回答题标注的支持区间数；“全部支持证据齐全”的分母是可回答题数。不可回答题不参与正证据 Recall，另报返回情况。重叠召回不等于表头、单位和上下文已经齐全。标签仍需独立人工复核。

## 真实 Agent 与错误定位

在页面选择 B、资料与查询条件，再运行真实 Agent。模型通过 `search_evidence` 选择片段，通过 `read_evidence` 实际读取后才能引用；单位换算和财务计算仍调用确定性工具。日志保留每次检索的条件、模式、参数、索引版本、排名、读取原文、运算和最后报告。模型不从历史日志学习，也不访问跨会话长期记忆。

可以从命令行运行四种非测试集演示任务：

```powershell
.\.venv\Scripts\python.exe scripts/run_rag_demos.py --variant B
```

演示包含真实研发事实、跨企业比较与强度计算、未来期间资料缺失、历史公告日期过滤。运行通过模型接口，模型自行选择工具；脚本没有预写数值答案。每次实际尝试保留，格式失败、预算耗尽等错误同样保留在 SQLite 和导出文件。演示结果不等于完整测试集正确率。

B 使用机器 JSON Schema。校验失败时，模型最多可以自行修正两次，仍计入原模型调用、工具调用和时间预算；拒绝候选会脱敏保存，内部思考不进入日志。A 保留原来的输出检查行为。后续比较应报告这个实现差异。

阅读 [本轮实际对照、分母和错误案例](docs/experiment-stage2.md)，以及 [真实 Agent 输出复核](docs/live-agent-review.md)。

运行 `python scripts/evaluate_live_dev.py` 可对已有海尔开发事实任务复核实际检索、读取和自动答案检查，并保存 `artifacts/live_dev_error_analysis.json`。评估器读取开发标签，不调用模型，也不把标签反馈给 Agent；同一道开发题的反复尝试不能当独立测试正确率。

检索评分和 Agent 评分是不同问题：检索未获得完整支持区间属于召回不足；获得了片段却没读全属于读取不足；读全后数字/口径/计算仍错误属于后续分析错误。格式或引用错误属于报告检查失败，不补写一个“成功报告”。自动评分不能代替财务解释的人工审核。

## 文件与验证

| 文件 | 用途 |
|---|---|
| `docs/architecture-stage2.md` | 结构图与证据流 |
| `docs/demo-stage2.md` | 页面演示步骤 |
| `src/enterprise_agent/retrieval.py` | 检索与索引入口 |
| `src/enterprise_agent/rag_tools.py` | B 的检索、实际读取与范围限制 |
| `prompts/system_rag.txt` | B 的核验与报告规则 |
| `artifacts/retrieval_dev_results.json` | 参数选择与全部开发排名 |
| `artifacts/retrieval_test_results.json` | 冻结后的测试排名与评分 |
| `artifacts/retrieval_test_errors.json` | 评估器错误案例 |
| `artifacts/live_B_demos.json` | 实际模型运行及失败记录 |
| `artifacts/verification_stage2.json` | 第二阶段交付验收 |

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
.\.venv\Scripts\python.exe -m ruff check src tests app.py scripts
```

本地 Git 标签 `A-stage1` 保存第一阶段，`B-rag-no-memory` 保存第二阶段。正常使用通过同一页面选择 A/B；不要直接用旧标签覆盖已经配置的本机连接文件。原 `requirements.lock.txt` 和第一阶段验收保留，B 使用独立依赖锁文件和验收记录。
