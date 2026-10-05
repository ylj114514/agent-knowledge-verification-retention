# 第三阶段：受管理的知识沉淀（K）

后续rn-v1已经实施，见 [README-research-next.md](README-research-next.md)。当前主对照使用同任务的 **V与K**；本文末尾原B/K设想仅保留为历史说明，不作为核验成绩的公平对照。旧283项测试和3次K演示也不改写成本轮结果。

在既有项目上增加 K。研究对象是知识核验、审核、复用和来源更新；企业财务只是测试场景。保留 A、B、V、5086 片段原索引、原始资料、旧候选及历史运行。没有上传远程仓库。

本次实际结果：283 项全项目测试通过，随后页面类型文字修订的 8 项检查通过；3 次真实 K 模型任务完成，均使用虚构资料和不同会话。程序生命周期演示 10 项检查通过。两次结构化事实再核验可确认，方法/纠错经验语义仍待复核。不宣称提高正确率。

## 启动和入口

在 PowerShell 中：

```powershell
Set-Location -LiteralPath 'D:\大四上实验课'
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

打开 `http://127.0.0.1:8501/` → “知识沉淀”。已有服务运行时直接打开，不必重复启动。同一已配置 API 环境可使用 K；新终端要确保 `config/model.json` 指定的环境变量存在。密钥不写入代码、卡片、日志或 Git。B/V 仍然没有跨会话记忆。

运行 K 需工具调用模型；无接口时页面和确定性工具仍可测试，但不能把程序演示当作 Agent 成绩。模型和预算沿用现有配置，本次实际模型为 deepseek-flash，每次 7 次模型调用、8 次工具调用。

## 审核步骤

1. 选择原核验记录或质量反馈，“导入为知识草稿”。导入不会改变旧记录，也不等于通过审核。
2. 编辑正文、保存理由、条件、例外、步骤、验证计划及依据。事实应明确企业、年度、指标、单位与口径，方法和纠错经验需说明什么情况下不能用。
3. 在本地课程身份中切换“审核者”。读取真实证据，填写精确原文引用、检查意见和语义审核理由；按当前版本批准、修改或拒绝。
4. 只有已发布且适用、可读的当前版本进入正式检索。没有证据或只有 `passed:true` 不能批准。模型没有审核工具。
5. 来源更正时登记确切旧文档/哈希及新文档，查看受影响知识；复核后修订、撤销或维持，保存版本理由。

身份选择是本地课程权限演示，不是企业账号认证。程序演示卡片全部为虚构；`local_demo` 的审核标为 program_demo，独立人工复核为 pending，不能冒充人工审过真实财务资料。

## 文件与数据库

| 文件 | 内容 |
|---|---|
| `docs/project-guide.md` | 从原始资料到 RAG、核验、沉淀与更新的详细讲解及架构图 |
| `docs/knowledge-retention-acceptance.md` | 本次实际结果、版本、失败与限制 |
| `docs/demo-stage3.md` | 三条演示的操作顺序及可查 ID |
| `docs/knowledge-card-format.md` | 卡片、表结构与接口 |
| `prompts/system_retention.txt` | K 系统提示词；V 的旧提示词保留 |
| `runtime/knowledge.sqlite3` | 新增管理表；原 audit/verification/feedback 数据库保留 |
| `artifacts/knowledge_retention/demo.public.json` | 实际程序生命周期演示，模型调用为零 |
| `artifacts/knowledge_retention/live-agent.public.json` | 3 次实际模型任务摘要 |
| `artifacts/knowledge_retention/live-runs/` | 每次真实调用与公开结果 |
| `artifacts/knowledge_retention/database-schema.sql` | 实际导出的 SQLite 结构与不可变触发器 |
| `artifacts/knowledge_retention/knowledge_snapshot.sqlite3` | 最终本地数据快照；不提交 Git |
| `artifacts/knowledge_retention/acceptance-checks.json` | 最终旧成果保持、实际复用再核验与源码哈希 |

## 复现与检查

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check src tests app.py scripts
.\.venv\Scripts\python.exe scripts\preserve_retention_baseline.py
```

单元/合同测试使用临时数据库；注入模型是 contract_test，不是在线模型。保留已交付的 JUnit 文件，重新保存测试结果应换文件名。

`run_retention_demos.py`、`run_retention_live.py`、`final_retention_checks.py` 不静默覆盖已有输出。当前版本已执行，再次运行会拒绝覆盖。阅读已保存产物可以直接重放说明；要完整重复写入流程，应复制项目到新的实验目录，排除旧第三阶段管理数据库及第三阶段输出，在新目录初始化（保持旧目录完整）。还需将脚本中的固定演示截止日改成新实验明确日期并记录版本；不得用旧结果冒充新执行。

复制到新目录后需重新建立虚拟环境，并在新目录执行 `pip install -e ".[dev,rag]"`；不要直接使用仍指向旧目录的 editable 安装。先检查 `enterprise_agent.config.PROJECT_ROOT` 指向新目录，再运行脚本。来源、模型缓存与原索引应按原配置保留；重新安装或换库版本后应先验证冻结索引兼容性。新目录先执行基线捕获，生成本版 demo/live 及测试产物，最后再执行 final checks；它不能借用旧版 JUnit 充当新检查。

知识库资料不需要重建，参数和索引维持第二阶段冻结状态。后续比较 B 与 K 的效果时另开实验版本，统一模型、检索、预算与数据划分，再冻结测试；不能依据这三例声称改进。
