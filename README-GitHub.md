# GitHub保存与首次运行

仓库：[ylj114514/agent-knowledge-verification-retention](https://github.com/ylj114514/agent-knowledge-verification-retention)，私有；小组成员需要由仓库负责人授予访问权限。

研究主体是“供Agent使用的知识库核验与知识沉淀机制研究”。企业财务资料用于测试，应用保留A/B/V/K、QA-v1/QA-v2和rn-v1历史成果。2026-10-05用户授权将代码与说明文档保存到自己的GitHub，仓库默认私有。

## 保存范围

仓库包含Python源码、Streamlit页面、提示词、测试、依赖锁文件、配置模板、来源目录、解析页、评估器数据、架构与验收说明，以及历史实验结果。完整Git提交与已有阶段标签保留。评估器答案和证据标签仍不得被Agent工具读取或用于索引。

以下内容不在Git中：模型API密钥、`config/model.json`、`.env`、原始PDF、BGE权重、生成索引、SQLite运行数据库、虚拟环境和缓存。源PDF登记URL与SHA-256在`data/corpus/catalog.json`。本机旧数据库和索引继续保留；不能把GitHub仓库称为本机目录的完整备份。

历史结果中的D盘路径、用户名、数据库位置和时间戳是当时运行元数据，不是新机器必须使用的路径。历史标签用于查看版本，不要直接覆盖已配置的本机项目。旧文件中“尚未授权远程上传”是历史阶段记录，本次授权见首页及AGENTS.md。

## 新克隆目录的安装

下面仅用于新的克隆目录；已有D盘项目不需要重建环境、资料或索引。使用Python 3.12，在克隆目录打开PowerShell：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-rag.lock.txt
.\.venv\Scripts\python.exe -m pip install -e . --no-deps
if (-not (Test-Path -LiteralPath 'config/model.json')) {
    Copy-Item -LiteralPath 'config/model.example.json' -Destination 'config/model.json'
}
```

编辑本机`config/model.json`的模型名称、服务地址和预算。`api_key_env`填写环境变量名，不能填写密钥。真实Agent需要兼容工具调用的模型接口；未配置时可以检查解析资料、工具和已保存结果。

## 恢复原始PDF与重建索引

解析页和当前来源目录已经提交。检查来源目录中非模拟资料的`url`、`pdf_path`和`sha256`，从登记来源获取缺失PDF并放在对应相对路径；已有文件先核对哈希，不覆盖。可以查看清单及计算下载文件的哈希：

```powershell
$sourceDocs = Get-Content -LiteralPath 'data/corpus/catalog.json' -Raw | ConvertFrom-Json
$sourceDocs | Where-Object { -not $_.is_synthetic } | Select-Object doc_id,url,pdf_path,sha256
Get-FileHash -LiteralPath 'data/raw/midea_2023.pdf' -Algorithm SHA256
```

下载文件哈希与登记值一致，才是同一来源版本。链接失效、文件变化或解析无法确认时记录问题，不改写现有来源和标准答案。未恢复原PDF时，可以读取现有解析页，但不能声称已完成当前原PDF核验。

不要用`collect_data.py --download`恢复本次仓库：它会重新生成来源目录与解析页，影响当前模拟资料登记。原始资料恢复和重新开展数据采集是不同操作。

新克隆目录可先建立BM25索引，不调用模型：

```powershell
.\.venv\Scripts\python.exe scripts/build_index.py --bm25-only
```

此时BGE/RRF不可用。需要完整三种检索时，在新克隆目录下载固定BGE权重并建立完整索引：

```powershell
.\.venv\Scripts\python.exe scripts/build_index.py --download-model
```

新环境重建索引的身份包含实际依赖与实现哈希，不保证与历史索引版本相同。已有项目开展新实验前，应保存旧索引并使用独立版本；不要把新重建结果冒充历史实验结果。

## 启动页面与模型密钥

只查看资料、检索与结果页，可直接启动。实际模型运行前在同一个PowerShell窗口隐藏输入密钥，再启动页面：

```powershell
$taskSecret = Read-Host '输入模型API密钥' -AsSecureString
$env:ENTERPRISE_AGENT_API_KEY = [System.Net.NetworkCredential]::new('', $taskSecret).Password
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

浏览`http://127.0.0.1:8501`；端口占用时加`--server.port 8502`。目前不自动加载`.env`。运行数据库在本机创建，不会从GitHub恢复旧数据库；已导出的历史结果仍可查看。

## 实验与研究说明

新训练演示应使用新的输出目录，不删除历史输出来重跑：

```powershell
.\.venv\Scripts\python.exe scripts/build_research_training.py --output-dir artifacts/local-training-new-v1
```

这会创建独立SQLite快照和明确标记的模拟训练记录，不是模型自主学习，也不替代独立复核。其他实验的预算、冻结、V/K公平性与输出目录规则见[研究说明](README-research-next.md)和[实验合同](docs/research-experiment-contract.md)。

当前记录支持核验、知识卡片状态、来源依赖和版本机制可运行；中性在线K测试未主动读取知识，不能声称知识沉淀提高正确率。模拟、真实模型运行、工具演示、评分器修正和待复核结果分别标记。

重要入口：[全流程与架构](docs/research-next-process.md)、[实际验收](docs/research-next-acceptance.md)、[演示脚本](docs/demo-research-next.md)、[PPT提纲](docs/ppt-research-next-outline.md)、[检索配置](docs/retrieval.md)。PPT提纲不是生成好的PPTX。

## 检查

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
.\.venv\Scripts\python.exe -m ruff check src tests app.py scripts
```

新检查使用新的结果文件和目录。测试不调用付费模型；真实接口实验必须明确预算。上传检查记录保存在`artifacts/github_upload/upload-20261005-v1`，不覆盖研究历史验收。
