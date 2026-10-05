# rn-v1：知识核验、方法迁移、来源更新与公平评测

本轮增量复用原项目。研究对象是供 Agent 使用的知识内容是否准确，以及知识能否经过审核、跨任务复用和按来源更新。企业财务只是测试场景。A/B/V/K、旧42题、QA-v1/QA-v2、原PDF、旧索引、卡片和审计均保留；没有远程上传。

当前已运行：跨任务迁移复现与修正、真实表格对照、开发检索比较、355项全项目测试、6次真实接口运行、2个独立模拟更新案例。在线测试中的K没有主动查询知识，独立人审尚未完成，不能声称记忆提高正确率。

## 打开页面

```powershell
Set-Location -LiteralPath 'D:\大四上实验课'
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

打开 http://127.0.0.1:8501/ → **研究结果与人工复核**。原来的八个页面保留。

本次已经打开的新展示服务在 http://127.0.0.1:8502/，旧8501进程保持运行。若旧进程仍显示较早的页面代码，重启自己的页面服务后会加载新模块；直接刷新浏览器未必清除Python已导入模块。8502使用同一个项目。

新页可以看原PDF与解析/片段对照、真实资料人审待办、迁移前后记录、检索比较、V/K逐题调用、更新案例和失败边界。人工入口只追加意见，不改变冻结答案、不发布知识。审核人是本地自报身份，没有认证签字；开发助手检查与独立人审分别标记。

密钥仍由 `config/model.json` 的 `api_key_env` 指定，从进程环境读取。配置和密钥不进入Git；重开终端需要确保该变量存在。查看已保存结果不用调用模型。

## 本轮文件

| 位置 | 用途 |
|---|---|
| `SPEC-research-next.md` | 现状、增量范围与验收约定 |
| `docs/research-next-acceptance.md` | 实际修改、测试、结果与未验证事项 |
| `docs/research-next-process.md` | 从来源核验到沉淀、迁移、更新和公平实验的详细流程 |
| `docs/research-transfer-and-usage.md` | 示例依赖与事实依赖、权限、采用评分v2 |
| `docs/research-data-and-rag.md` | 新数据划分、真实表格记录与开发检索 |
| `docs/research-experiment-contract.md` | 共同指令、独立快照、固定预算、评分隔离 |
| `docs/demo-research-next.md` | 5—8分钟实际演示脚本 |
| `docs/ppt-research-next-outline.md` | PPT提纲和各页实际证据 |
| `data/research_next/rn-v1/tasks.json` | 23个待核验任务：训练4、开发7、测试10、更新2 |
| `data/research_next/rn-v1/labels-v2.evaluation-only.json` | 当前评估器专用初步标签，独立人审待做 |
| `artifacts/research_next/rn-v1/` | 独立版本的基线、证据、配置、实际结果和本地数据库快照 |

## 复现时使用新的输出目录

已有演示和实验输出不能覆盖。不要删除旧文件再运行。下面以 `rn-v2` 为新版本示例；如它已经存在，改用另一个未使用目录。

迁移规则和独立更新机制不用模型：

```powershell
.\.venv\Scripts\python.exe scripts/reproduce_knowledge_transfer.py --output artifacts/research_next/rn-v2/transfer/result.json
.\.venv\Scripts\python.exe scripts/build_research_training.py --output-dir artifacts/research_next/rn-v2/training
.\.venv\Scripts\python.exe scripts/run_research_updates.py --out artifacts/research_next/rn-v2/updates
```

新任务/真实表格构建脚本仍使用版本化产物并拒绝静默覆盖；交付已经含rn-v1数据，不需要为了启动而重建。重新评估或改解析时先复制依赖清单、记录新版本，核对脚本输出目录，不运行旧阶段的覆盖式收集命令。

以下是本轮两条测试题的独立复跑示例，属于回归而非新的未见测试。先冻结新版本配置；调用会消耗接口额度，两组预算相同。运行前必须有独立知识快照以及模型环境变量：

```powershell
.\.venv\Scripts\python.exe scripts/run_research_experiment.py --tasks data/research_next/rn-v1/tasks.json --labels data/research_next/rn-v1/labels-v2.evaluation-only.json --knowledge-snapshot artifacts/research_next/rn-v1/training/knowledge.snapshot.sqlite3 --contracts artifacts/research_next/rn-v1/training/contracts.templates.json --retrieval-config artifacts/research_next/rn-v1/retrieval/rag-config.frozen.json --out artifacts/research_next/rn-v2/regression-live --split test --task-id rn_test_gree23_unit --task-id rn_test_lumen_missing --max-pairs 2 --max-model-calls 32 --max-tool-calls 72 --max-seconds 300 --max-tokens 1000000
```

每次运行最多8次模型调用、18次工具调用、74秒和250000 token。总预算32/72/300秒/1000000 token，两组每对开始前预留相同完整额度。实际供应商token与请求前保守预留不同，预算终止要单独报告。`--mechanism-forced-search` 只能作为另外的强制检索功能检查，不能混入自主复用主实验。

先运行不调用模型的检查，新JUnit和临时目录也要换名：

```powershell
.\.venv\Scripts\python.exe -m pytest --basetemp artifacts/research_next/rn-v2/tmp-final --cache-clear -o cache_dir=artifacts/research_next/rn-v2/cache-final --junitxml artifacts/research_next/rn-v2/tests-final.junit.xml
.\.venv\Scripts\python.exe -m ruff check --no-cache src tests app.py scripts
```

不要用测试反馈修改卡片、提示词或检索后再宣称本轮提升。若要研究新的方法触发条件，先定义下一版开发任务、审核合同和冻结配置，再使用新的测试任务。

## 结果怎么读

`completed` 表示结束并提交报告；`preliminary_status` 是程序对初步标签的匹配；`accepted_status` 才包含独立人审边界，pending不能计通过。引用位置覆盖不等于引用语义支持。新任务没有独立算术题，计算评测分母为0。

新测试只实际运行10题中的2题，每组2次，重复数1；另外1条开发题各运行一次。3个K任务均未查询知识，因此没有实际卡片读取和方法采用。合同测试证明规则可检查，不替代自主复用或效果证据。真实来源更正仍未运行；更新的14/14是两个明确模拟案例的适用程序检查，另外2项不适用。
