# 组员十分钟上手：先看真实记录，再参与项目

适用目录：`D:\大四上实验课`。本指南依据现有代码和pb-v2验收编写，不改动原资料、旧索引、卡片或测试结果。我们的研究题目是“供Agent使用的知识库核验与知识沉淀机制”，企业财务资料只是其中一个应用场景。

**先记住三句话。**RAG负责找到可回读的原始证据；核验Agent检查具体说法是否被这些证据支持；知识沉淀把值得复用的方法或纠错建议存成有来源、有范围、有审核、有版本的卡片。卡片发布不等于方法已经提高正确率。

## 0—2分钟：启动，不需要API

在PowerShell中执行：

```powershell
Set-Location -LiteralPath 'D:\大四上实验课'
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

打开启动提示中的本地地址，通常是`http://127.0.0.1:8501`。若服务已经运行，直接打开现有地址，避免启动多个服务。端口被占用时看终端实际给出的地址，或在新启动命令中明确增加`--server.port 8502`。

如果是在组员的新电脑上，不要直接搬运另一台电脑的`.venv`。按根目录README的安装步骤创建Python 3.12虚拟环境，安装`requirements.lock.txt`并以可编辑方式安装项目。GitHub不保存本机全部PDF、模型权重、索引和运行数据库；缺资料时先看`README-GitHub.md`及数据恢复登记，不能把缺文件补成假数据。

Git副本不包含原始年报/论文PDF、私有`config/model.json`、运行SQLite、模型权重和索引。克隆后可使用仓库已保存的公开JSON作结果回放；这不等于拥有原机数据库，也不等于能直接重跑冻结API实验。PDF按来源目录/登记hash恢复，公开CSV用现有collector恢复；只有原件在场时才能声称回到原文件做了核对。

## 2—4分钟：找本轮结论

点击最右侧第11页 **“公开基准增量优化”**。这是已保存真实接口记录的回放，本页不会调用模型。

在“查看轮次”中选`final-new-test-v1`，先读配对成绩：V无跨会话知识，7/8；K程序预取已发布方法，6/8。8题是官方TabFact测试划分的小表子集，不是完整排行榜。V/K共用模型、公共规则、表格、检索、工具和预算。

再看“知识阶段统计”：K确实查询并提供知识8/8，但完整三步执行合同只有5/8，8条语义采用都待复核。不能把5/8叫“正确采用率”。两条错误任务也完成了合同三步。

## 4—7分钟：按一条证据链讲清流程

将“查看轮次”改为`dev-c5-table-contract`；在“逐题实际过程”中选K_P、样本ID包含`2-14420686-3.html.csv`的记录。

1. 读原说法：`puerto rico and colombia both won eleven total medals`。
2. 看原CSV和表头`rank, nation, gold, silver, bronze, total`。原始第4行Puerto Rico的total=11，第6行Colombia的total=7。
3. 在“实际工具调用”中先看`read_table`，再看`table_operation`。实际参数为`operation=compare`、`column=total`、`compare_row_ids=[4,6]`。
4. 工具结果为11>7、差4，来源依赖含表头r0及r4/r6。最终prediction为refuted，与官方标签一致。
5. 展开“知识查询、版本、实际提供与具体方法执行”。说明：程序在任务开始时预取受限方法v2；这是program_prefetch，不能说Agent自主想起。

这个正例证明工具链和记录可检查，不能单凭一个正例证明记忆导致正确。

## 7—9分钟：展示一个真实失败

回到`final-new-test-v1`，选样本ID包含`2-17100961-8.html.csv`的K_P记录，即保存文件`records/4-K_P.json`。说法中的条件选中了原始第3行，pick=8；全表min=3在原始第19、20行。K把限定范围扩大成整张表，并误用了8与8.0的表现差异。正确算出全表最小值，仍然可能用错计算范围。

备用失败是`records/6-K_P.json`：prediction字段为entailed，解释末句却写refuted。官方成绩按实际提交prediction判定，不能人工选择解释里正确的一句来抬高准确率。

## 9—10分钟：分工与下一步

打开[完整项目讲解](project-explained.md)，按职责分工；打开[讲者手册](presenter-handbook.md)排练；十周材料和北邮风格PPT的最终路径见本目录的`delivery-manifest.json`（交付清单由总负责人整合）。若清单暂未就绪，旧pb-v2主汇报位于`artifacts/public_benchmark/pb-v2/presentation/release-03`，不要猜测新文件名。

| 组员职责 | 第一件可做的事 | 交付物 |
|---|---|---|
| 资料与证据 | 从第9页“真实资料与人工待核”核对一条PDF的指标、表头、年份列 | 有理由的实际复核记录，不能空勾全部正确 |
| RAG与工具 | 读`retrieval.py`、`benchmark_tools.py`，重现一个开发错误 | 新版本问题记录与相关工程测试 |
| 知识治理 | 读第8页卡片及版本、依赖；区分示例与事实依赖 | 有适用范围、例外和验证计划的草稿 |
| 实验与评分 | 核对同题V/K、固定分母、官方标签隔离 | 配对结果表，不把pending算通过 |
| 展示与文档 | 按讲者手册走一遍成功与失败回放 | 明确角色的讲稿、时间与备用文件 |

## 页面索引：名称和顺序与app.py一致

| 页 | 实际名称 | 首次上手用途 |
|---:|---|---|
| 1 | 知识核验 | 看claims、原文核对及候选记录；真实运行按钮会调用模型 |
| 2 | RAG质量验收 | 来源/解析/片段对照、历史Recall、模拟修订 |
| 3 | 企业分析测试场景 | 保留A/B财务查询与计算，作为历史基线 |
| 4 | 来源目录 | URL、文件hash、公司、报告期、发布日期 |
| 5 | 资料与工具演示 | 读取、换算与确定性计算；工具演示不等于模型运行 |
| 6 | 运行记录 | task_id、session_id、真实调用、错误和导出 |
| 7 | 数据评测规范 | 数据划分、评分与隔离规则 |
| 8 | 知识沉淀 | 本地卡片、审核、版本和模拟来源维护 |
| 9 | 研究结果与人工复核 | rn-v1真实PDF待核、迁移规则、历史实验 |
| 10 | 公开基准与版本对照 | pb-v1公开接入及预算失败历史 |
| 11 | 公开基准增量优化 | pb-v2开发、冻结测试、证据及失败回放 |

## 只有做新在线任务才配置密钥

`config/model.json`是本机私有配置，填写模型名、服务地址、环境变量名和预算，**不填写密钥值**。模板是`config/model.example.json`。已有用户环境变量但当前进程未继承时：

```powershell
$env:ENTERPRISE_AGENT_API_KEY = [Environment]::GetEnvironmentVariable('ENTERPRISE_AGENT_API_KEY', 'User')
```

重新设置密钥可用本机隐藏输入：

```powershell
$courseSecret = Read-Host '输入模型服务密钥' -AsSecureString
$env:ENTERPRISE_AGENT_API_KEY = [System.Net.NetworkCredential]::new('', $courseSecret).Password
```

从这个会话启动页面。不要把密钥写进聊天、代码、日志、PPT或Git。接口必须支持工具调用。课堂回放完全不需要密钥。

## 不花模型费用的检查

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
.\.venv\Scripts\python.exe -m ruff check --no-cache src tests app.py scripts
```

这些是工程检查；注入模型的合同测试不是公开能力成绩。新增JUnit必须用新文件名，不覆盖旧`full06.xml`。若临时目录无写权限，先给TEMP/TMP指定一个新的可写目录，不删旧结果来让检查“通过”。

本轮已保存结果是484项完整工程测试通过、16项交付页面检查通过。它们不等于模型准确率。56次真实运行、188次请求、586,589个已报token，以及一次开发超时的未知用量，见[实际验收](../public-iteration-acceptance.md)。

## 第一天不要做的操作

不要重跑已存在输出的构建/演示脚本，不要删预算账本解锁调用，不要改冻结测试答案、已批准快照或旧知识版本，不要把测试题正确答案写入方法卡。pb-v2的旧预算已用满；新真实实验必须登记新的数据/实验版本与有限预算，当前8题之后只能叫回归。

只读回放出问题时，先核对根目录、虚拟环境、所选轮次和资料文件。页面打不开可以用真实JSON与正式PPT回放；说清这是备用展示，不制作假截图、不替换失败记录。
