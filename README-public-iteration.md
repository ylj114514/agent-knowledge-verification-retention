# pb-v2运行与复现

当前主入口是现有应用第11页“公开基准增量优化”。旧A/B/V/K、质量验收、知识审核和历史结果页完整保留。

实际56次公开数据Agent运行，最终新8题配对V7/8、K6/8，没有证明记忆提升。完整证据见[验收](docs/public-iteration-acceptance.md)，[对照JSON](artifacts/public_benchmark/pb-v2/comparison.public.json)、[逐题结果](artifacts/public_benchmark/pb-v2/final-new-test-v1/summary.public.json)、[论文借鉴](docs/pb-v2-paper-methods.md)。正式PPT及演示见docs/ppt-public-iteration-outline.md、docs/demo-public-iteration.md与artifacts/public_benchmark/pb-v2/presentation。

## 启动与回放

```powershell
Set-Location -LiteralPath 'D:\大四上实验课'
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

浏览http://127.0.0.1:8501，打开第11页，选择轮次及逐题记录。可看原始CSV、入库表格、完整工具结果、实际模型输入、引用、知识提供/执行合同、冻结与最终结果。回放不调用模型，也不需要额外付费。默认显示最新轮次，不把回放叫实时。

## 模型配置

配置仍是config/model.json，只有模型、地址和环境变量名称，密钥从ENTERPRISE_AGENT_API_KEY读取。若用户环境变量已有值但当前进程没继承，在本机PowerShell启动前执行：

```powershell
$env:ENTERPRISE_AGENT_API_KEY = [Environment]::GetEnvironmentVariable('ENTERPRISE_AGENT_API_KEY', 'User')
```

不要把密钥粘到聊天、代码、日志或Git。只有新真实实验需要密钥，已保存结果和工程检查无需密钥。

## 检查与复现实验

完整测试命令依AGENTS.md。TEMP/TMP指向有写权限的新临时目录，JUnit使用新名称，不覆盖full06.xml。

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
.\.venv\Scripts\python.exe -m ruff check --no-cache src tests app.py scripts
```

数据来源固定官方提交、seed20261005、2/8/10表、30行限制。未修改原问题/表格。原始数据缺失时可按登记hash恢复，已有文件不覆盖：

```powershell
.\.venv\Scripts\python.exe scripts/collect_public_benchmark.py --version pb-v2 --restore-raw --include-evaluator-raw
```

include-evaluator-raw仅供评估器映射审计，不能传给Agent。当前20表与20原始标注映射已核对。已完成运行的CLI配置在每轮configuration.public.json，正式参数为compact_v2、v2、--finalize-last-call --finalize-after-calls 2，V/K_P。同次运行固定5模型、18工具、25,000token、900输出、120秒/请求30秒，不更改模型后端或公共核验规则给K加优势。

执行器会拒绝覆盖、拒绝正式测试部分抽样、拒绝冻结hash不符。当前base和开发追加账本均用满，不删除目录/账本绕过保护。要重新真实实验须显式设计新版本与新有限额度、保存新配置；此8题只属于回归，不能变回未见测试。保存的source-head.zip、Git代码点d6ce035及freeze清单支持追踪，本机快照数据库不上传仓库。

## 候选反馈与边界

3条测试后草稿保存在feedback-drafts.public.json及隔离runtime/public_benchmark/pb-v2/post-test-feedback/knowledge.sqlite3，发布0、正式检索0。它们是开发助手依据真实日志提出的待审核建议，未用于本轮最终测试。需要原文/语义复核与真实审批才能用于后续新任务。已有实际用户批准TabFact方法v2继续保留；独立专家审核尚未完成。

中文财务RAG和本轮英文表格各自报告。英文任务使用English BM25及完整小表，不复用中文BGE作为英文成绩。论文PDF在本轮papers目录，原始桌面资料与旧PPT未覆盖。本阶段没有远程上传。
