<!-- ppt-master-schema: design-spec/v1 -->
# 近期成果展示 - Design Spec

## I. Project Information

| Item | Value |
| --- | --- |
| Project Name | 近期成果展示 2026-11-28 |
| Canvas Format | PPT 16:9, 1280 × 720 |
| Page Count | 22 |
| Primary Language | zh-CN |
| Target Audience | 课程教师与小组成员 |
| Communication Intent | 展示已有知识库成品、解释沉淀机制并按真实失败介绍近期研究 |
| Desired Audience Outcome | 能区分工程功能、形成质量、经验采用与任务效果并找到对应证据 |
| Core Message / Ask / Action | 近期成果是可追溯形成机制与真实失败定位，不能把结构改进等同于Agent收益 |
| Delivery Context | 中文课堂投影与离线发送，不要求现场启动应用 |
| Artifact Afterlife | 可编辑PPTX与逐页演讲备注、来源清单 |
| Reading Mode | balanced |
| Content Strategy | 以项目真实文件重组，所有负面结果及评测边界保留 |
| Design Style | 自由设计，北邮蓝白气质；不是官方北邮模板 |
| AI Image Acquisition Path | not applicable |
| Generation Mode | continuous |
| Spec Refinement | disabled |
| Speaker Notes | enabled — 用户长期要求讲解材料与课堂独立展示 |
| Custom Animations | disabled — 稳定课堂与WPS兼容优先 |
| Narration Audio | disabled — 未要求 |
| Created Date | 2026-11-28 |

Delegated confirmation: 用户在本线程长期授权全权视觉设计、后续不逐项确认。使用真实已有授权，不伪造确认界面回执。
Stage 1: 本轮展示已有工程与近期实验；受众要理解形成错误原因、证据边界与下一步验证路径。
Stage 2 direction candidates: A蓝白实验记录，以实际界面和编辑表格串联；B深蓝演示大图，现场冲击较强但细节不足；C论文研讨笔记，解释多但不利于突出工程成品。选择A，采用22页、正文24px、真实截屏、不使用生成图、备注开启。

## II. Canvas Specification

| Property | Value |
| --- | --- |
| Format | PPT 16:9 |
| Dimensions | 1280 × 720 |
| viewBox | `0 0 1280 720` |
| Margins | 56px horizontal, 40px top, 40px bottom |
| Content Area | 1168 × 580 |

## III. Visual Theme

### Theme Style
- **Mode**: custom
- **Mode Behavior**: 先展示成品，再拆解机制，沿真实失败与逐轮对照解释改动，最后限定证据和后续实验。
- **Visual style**: custom
- **Visual Style Behavior**: 白底深蓝标题，细水平线与浅蓝分区；原生结构图占据主要空间；数据页使用清晰对齐的原生表格；重要结果用蓝色或克制的橙红色，避免装饰性仪表盘和满屏卡片。
- **Theme**: 蓝色证据连接线与编号贯穿，封面大面积深蓝，内容页白底；可追溯是视觉连续性。
- **Tone**: 精确、清晰、诚实、有完成度但不营销。

### Color Scheme
| Role | HEX | Purpose |
| --- | --- | --- |
| Background | #FFFFFF | 内容页 |
| Secondary background | #F3F7FB | 表格分区 |
| Primary | #123A66 | 标题与关系主干 |
| Accent | #1677C8 | 已实现功能与重点数据 |
| Secondary accent | #007F83 | 满足检查条件 |
| Body text | #20364E | 正文 |
| Secondary text | #61758C | 来源与解释 |
| Divider | #D8E3ED | 表格线 |
| Warning | #A16A16 | 待核与适用边界 |
| Failure | #B44343 | 明确失败 |

## IV. Typography System

### Font Plan
| Role | Character (Reference) | Primary | English if non-English | Fallback tail |
| --- | --- | --- | --- | --- |
| Title | 清晰无衬线粗体 | Microsoft YaHei | Microsoft YaHei | Arial |
| Body | 清晰无衬线 | Microsoft YaHei | Microsoft YaHei | Arial |
- **Title stack**: Microsoft YaHei, Arial
- **Body stack**: Microsoft YaHei, Arial

### Font Size Hierarchy
| Purpose | Anchor Size (px) |
| --- | ---: |
| Body | 24 |
| Title | 36 |
| Subtitle | 24 |
| Annotation | 16 |
| Small | 20 |
| Data | 24 |
| Display | 48 |
| Cover | 52 |

## V. Layout Principles
### Deck-wide Direction
- **Hierarchy direction**: 结论标题→主要结构或对照→具体证据→一句边界说明。
- **Composition tendency**: 截图做完整窗口，图解用方向与层次，表格用列对齐；让数据而非装饰占主要面积。
- **Cross-page continuity**: 标题左上、编号右下与浅细底线稳定；封面/图解/数据页在密度上变化。
- **Spacing posture**: variable by page rhythm
- **Spacing anchors**: 56, 24, 32, 12, 34

## VI. Icon Usage Specification
- **Primary bundled library**: none
| Icon Path | Suitable Scenarios |
| --- | --- |

## VIII. Image Resource List
| Filename | Dimensions | Ratio | Purpose | Type | Image pattern | Crop Policy | Acquire Via | Status | Reference | text_policy | page_role |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| home.png | 1536 × 1080 | 1.422 | 真实软件或实验回放证据 | Screenshot | 完整窗口居中，旁置原生解读，标明日期 | no-crop | user | Existing | D:/大四上实验课/artifacts/frontend_refresh/ui-v1-20261117/screenshots/01-home.png | preserve | evidence |
| retrieval.png | 1536 × 1080 | 1.422 | 真实软件或实验回放证据 | Screenshot | 完整窗口居中，旁置原生解读，标明日期 | no-crop | user | Existing | D:/大四上实验课/artifacts/frontend_refresh/ui-v1-20261117/screenshots/03-retrieval.png | preserve | evidence |
| retention.png | 1536 × 1080 | 1.422 | 真实软件或实验回放证据 | Screenshot | 完整窗口居中，旁置原生解读，标明日期 | no-crop | user | Existing | D:/大四上实验课/artifacts/frontend_refresh/ui-v1-20261117/screenshots/04-retention.png | preserve | evidence |
| revision-result.png | 1440 × 1100 | 1.309 | 真实软件或实验回放证据 | Screenshot | 完整窗口居中，旁置原生解读，标明日期 | no-crop | user | Existing | D:/大四上实验课/artifacts/memory_research/mr-v11/20261128-source-revision-v1/ui-capture/CRITIQUE-summary.png | preserve | evidence |

## IX. Content Outline

### Part 1: 成品、机制与真实迭代

#### Slide 01 - 知识库构建与知识沉淀机制研究

- **Audience move**: 理解这是有实际软件和负面结果的阶段汇报
- **Relationships**: 资料、任务、经验和新任务按证据顺序连接
- **Title**: 知识库构建与知识沉淀机制研究
- **Core message**: 近期成果汇报
- **Content**: 近期成果汇报；截至2026-11-27；组员于粮嘉、孙相宇、安凯尔·海热拉；公开资料、真实接口、保留失败

#### Slide 02 - 这次能展示什么

- **Audience move**: 从笼统的完成度走向三层成果
- **Relationships**: 工程能力、经验形成结果、尚未证明的任务收益并列
- **Title**: 这次能展示什么
- **Core message**: 已建资料与证据工作区
- **Content**: 已建资料与证据工作区；已有受管理知识生命周期；11/19—26历史3轮48次真实形成请求；这些不是48道Agent任务；11/27与11/28另以独立版本展示
- **Visualization**: p02-status 自定义语义对照表，保持分母、状态和解释完整
- **Native-ready**: p02-status=yes

#### Slide 03 - 当前架构：资料支撑事实，经验指导步骤

- **Audience move**: 理解RAG与经验库职责不同
- **Relationships**: 来源经解析、检索到单Agent；任务轨迹产生候选；经核查与发布后进入知识读取；新任务仍回到原文
- **Title**: 当前架构：资料支撑事实，经验指导步骤
- **Core message**: Python、LangGraph、SQLite、Streamlit
- **Content**: Python、LangGraph、SQLite、Streamlit；BM25/BGE/RRF；核验和确定性工具；候选与正式知识分离；全部保留来源与版本

#### Slide 04 - 知识库已经有可以查看的工作台

- **Audience move**: 看到实际可用软件
- **Relationships**: 来源目录、检索与原文、核验记录属于当前工作区
- **Title**: 知识库已经有可以查看的工作台
- **Core message**: 使用11月17日真实工作台截图
- **Content**: 使用11月17日真实工作台截图；截图数字是当日快照且含模拟资料；不当作今日规模或质量成绩；课堂可回放
- **Images**: home.png；完整显示，标记历史截图或结果回放

#### Slide 05 - 检索不是只给一段答案

- **Audience move**: 理解返回证据与过滤的关系
- **Relationships**: 查询和公司/报告期/可用时间筛选后进入BM25/BGE/RRF，返回证据与上下文
- **Title**: 检索不是只给一段答案
- **Core message**: BM25按词项
- **Content**: BM25按词项；BGE按语义；RRF合并名次；来源版本、页码、原文位置可追溯；不把排名当可信；11月17日截图
- **Images**: retrieval.png；完整显示，标记历史截图或结果回放

#### Slide 06 - 知识卡片保存的是可检查的方法

- **Audience move**: 理解卡片字段为何必要
- **Relationships**: 内容、适用范围、证据依赖、管理状态共同约束一次使用
- **Title**: 知识卡片保存的是可检查的方法
- **Core message**: 事实/方法/纠错经验
- **Content**: 事实/方法/纠错经验；正文、条件、例外、来源任务、引用、版本、状态；不保存全文聊天作为正式知识；草稿不等于已发布

#### Slide 07 - 沉淀过程：形成、核查、发布、按条件使用

- **Audience move**: 理解实际程序控制边界
- **Relationships**: 真实轨迹产生草稿；程序定位与助手语义核查；真实授权后发布；按状态权限范围时间查询；来源更新触发相关待复核
- **Title**: 沉淀过程：形成、核查、发布、按条件使用
- **Core message**: 保留旧版本与理由
- **Content**: 保留旧版本与理由；来源变更只影响相关依赖；日常助手自查不同于独立人工审核；新卡仍需真实发布授权；没有自动审批
- **Images**: retention.png；完整显示，标记历史截图或结果回放

#### Slide 08 - 找到经验以后，还要看它是否被正确执行

- **Audience move**: 区分读取与采用
- **Relationships**: 未查询、查到、提供、执行、正确结果依次增加观察条件
- **Title**: 找到经验以后，还要看它是否被正确执行
- **Core message**: search_knowledge与program_prefetch分开
- **Content**: search_knowledge与program_prefetch分开；记录知识ID/版本和工具轨迹；合同要求具体步骤；任意calculate不算采用；本次只评形成

#### Slide 09 - 近期实验到底在测什么

- **Audience move**: 理解公开来源与评测分母
- **Relationships**: 官方来源指南经模型形成候选，经程序引用检查和助手语义检查，未进入任务效果对照
- **Title**: 近期实验到底在测什么
- **Core message**: LongMemEval-V2 enterprise完整指南
- **Content**: LongMemEval-V2 enterprise完整指南；5份来源t18/t24/t61/t62/t91；固定commit f152293e235517d504809563c833d7190b8c713b；非官方完整答题协议；评分清单不入模型；重复不当独立样本
- **Visualization**: p09-protocol 自定义语义对照表，保持分母、状态和解释完整
- **Native-ready**: p09-protocol=yes

#### Slide 10 - 三轮实验沿着真实失败逐步推进

- **Audience move**: 理解迭代因果与失败保留
- **Relationships**: 11/19字段表达问题引出11/25多规则，再引出11/26固定引用编号
- **Title**: 三轮实验沿着真实失败逐步推进
- **Core message**: 11/19移除空格式示例
- **Content**: 11/19移除空格式示例；11/25拆条件与动作；11/26引用编号程序回填；不同轮次不能直接因果横比；每轮共同模型原文预算固定

#### Slide 11 - 11月19日：条件写出来了，但语义没有同步变好

- **Audience move**: 不把字段增加当任务提升
- **Relationships**: 保留示例与移除示例在相同来源比较
- **Title**: 11月19日：条件写出来了，但语义没有同步变好
- **Core message**: 2独立来源×2组×2重复=8请求
- **Content**: 2独立来源×2组×2重复=8请求；条件非空0/4→4/4；格式绑定均4/4；窄范围支持均2/4；token8144→8522；不是Agent正确率
- **Visualization**: p11-results 自定义语义对照表，保持分母、状态和解释完整
- **Native-ready**: p11-results=yes

#### Slide 12 - 11月25日：多条规则更易定位，也带来代价

- **Audience move**: 看到正反结果并存
- **Relationships**: SINGLE与MULTI共享5份来源，分别形成单条汇总和多条条件动作
- **Title**: 11月25日：多条规则更易定位，也带来代价
- **Core message**: 10请求每组
- **Content**: 10请求每组；绑定2/10→5/10；清单支持52/54→49/54；完整绑定且清单内支持1/10→4/10；token26580→29004；未推广正式默认
- **Visualization**: p12-results 自定义语义对照表，保持分母、状态和解释完整
- **Native-ready**: p12-results=yes

#### Slide 13 - 11月26日：让程序回填原文，减少自由抄写

- **Audience move**: 理解QUOTE与REF具体差异
- **Relationships**: 同一完整原文，QUOTE复制句子；REF选择登记ID后程序校验版本位置并回填
- **Title**: 11月26日：让程序回填原文，减少自由抄写
- **Core message**: 两组相同原文和编号
- **Content**: 两组相同原文和编号；QUOTE重复短句难唯一匹配，漏抄字符失败；REF只负责定位；局部135/138对185/185；引用条数长度不同，不能宣称纯字符准确率公平比较

#### Slide 14 - 真实结果：编号能定位，整份候选仍被拦住

- **Audience move**: 理解零通过的具体含义
- **Relationships**: 格式、引用、语义、成本分别统计
- **Title**: 真实结果：编号能定位，整份候选仍被拦住
- **Core message**: 11/26每组10请求
- **Content**: 11/26每组10请求；整份0/10对0/10；清单48/54对51/54；矛盾1对2；token53067对53307；费用估算0.06274302对0.06333464；20个object全是错误字符串，不是知识库准确率0
- **Visualization**: p14-results 自定义语义对照表，保持分母、状态和解释完整
- **Native-ready**: p14-results=yes

#### Slide 15 - 为什么引用正确，内容还可能错

- **Audience move**: 理解语义冲突不能被引用覆盖
- **Relationships**: 已有规则与not_established相互矛盾时保留失败
- **Title**: 为什么引用正确，内容还可能错
- **Core message**: 实际REF候选已写向上取整，却又称非整数处理未知
- **Content**: 实际REF候选已写向上取整，却又称非整数处理未知；已有任务关联分支，却称混合关联情况未知；条件/动作/例外/未知项需联合检查；助手核查非独立专家审核

#### Slide 16 - 11/27共同修复：先修结构，再谈收益

- **Audience move**: 理解软提示与约束生成边界
- **Relationships**: 同一object子句结构提示同时作用QUOTE和REF；格式检查与语义核查继续分离
- **Title**: 11/27共同修复：先修结构，再谈收益
- **Core message**: 明确object.text/object.evidence及规则上限
- **Content**: 明确object.text/object.evidence及规则上限；不给错误object自动补证据；参考GCD论文界定：JSON例子是软提示，逐token语法约束未实现；公共接口修复不算经验收益

#### Slide 17 - 11/27回归：结构恢复，语义仍有缺口

- **Audience move**: 从等待结果到知道今日真实结果与归因边界
- **Relationships**: 同日QUOTE与REF共享新结构接口；首尝试与重试分开，跨天仅工程回归
- **Title**: 11/27回归：结构恢复，语义仍有缺口
- **Core message**: 首尝试19份返回的object结构都正确，但整体绑定仍失败且有一次网络失败
- **Content**: 首分母10/组；QUOTE完整返回10/10、object正确10/10、绑定6/10；REF完整返回9/10、object正确9/10、绑定9/10；原文清单支持45/54对40/54，REF6项因接口失败未评分；明确矛盾4对0、待核3对6、遗漏各2；助手语义核查102/108，非官方准确率，候选未发布；全轮21请求含1重试，111076已知token，已知部分费用0.1326824元加1未知请求，总额不确定；恢复重试不改写首失败；昨日0/10到今日只为跨天工程回归，不证明记忆收益
- **Visualization**: p17-results 自定义首尝试对照表，保留固定分母及网络失败
- **Native-ready**: p17-results=yes

#### Slide 18 - 11/28：先提具体问题，再修订经验草稿

- **Audience move**: 理解同预算双步骤策略差别和论文适配范围
- **Relationships**: 同一原文和固定种子分别进入DIRECT两次修订、CRITIQUE批评后修订，最后相同门禁核查
- **Title**: 11/28：先提具体问题，再修订经验草稿
- **Core message**: 两组从同一个昨天草稿开始，只比较预定最终稿；批评不是审核
- **Content**: 5份原文与昨日r1 REF种子；DIRECT修订→再修订，CRITIQUE带证据批评→重新核对原文并参考批评修订；每槽最多2请求，模型与第二步公共提示一致；标签和昨日核查不进入模型；借鉴Self-Refine 2303.17651v2，作者commit9a206d41e5d2d0c241bb441f41eeadb945afaa55；来源约束单轮适配，不是作者七任务复现、新算法或Agent收益实验

#### Slide 19 - 11/28结果：局部改善，没有整体净收益证据

- **Audience move**: 看见真正的配对结果、退步、成本和固定分母
- **Relationships**: DIRECT与CRITIQUE共用固定来源；不同成本、门禁与语义观察分别报告
- **Title**: 11/28结果：局部改善，没有整体净收益证据
- **Core message**: 19份最终候选仍需修订，另1未核；批评组成本更高且出现新矛盾
- **Content**: DIRECT/CRITIQUE最终输出绑定10/10对9/10，原文清单42/54对41/54，待核/矛盾12/0对4/2；CRITIQUE7项未评分源于issues9超上限8非网络错误；20对19实际请求，152496对139930token，费用0.12518172对0.13632164元约增8.9%，非账单；39请求均返回0重试；5独立来源；19份needs_revision、1未核；t62第二重复配对DIRECT3/7对CRITIQUE6/7同时引入矛盾，不推广为有效；token组工作量不齐不能说省token
- **Visualization**: p19-results 同日双步骤策略原生对照表，所有失败留在固定分母
- **Native-ready**: p19-results=yes

#### Slide 20 - 机制更新了什么，什么还没有得到证明

- **Audience move**: 建立准确的项目完成度判断
- **Relationships**: 工程可运行、内容可靠性、实际采用、任务收益是不同验收层
- **Title**: 机制更新了什么，什么还没有得到证明
- **Core message**: 已实现可追溯形成与管理
- **Content**: 已实现可追溯形成与管理；局部ID回填有程序证据；语义矛盾依然需要核查；未证明近期Agent准确率或效率提升；下一轮从通过形成检查的经验开展固定任务配对
- **Visualization**: p18-evidence 自定义语义对照表，保持分母、状态和解释完整
- **Native-ready**: p18-evidence=yes

#### Slide 21 - 课堂不接电脑，也能把证据展示清楚

- **Audience move**: 知道各项成果如何展示和复查
- **Relationships**: 实际界面截图与逐槽原文、失败、费用记录一一对应
- **Title**: 课堂不接电脑，也能把证据展示清楚
- **Core message**: 展示历史回放页面
- **Content**: 展示11/28真实结果回放局部视口；指出具体输入/输出/检查原因；表格带固定分母；保留全部旧轮次；源码、原始记录和报告路径在交付说明中；正式数据库保持原样
- **Images**: revision-result.png；完整显示，标记历史截图或结果回放

#### Slide 22 - 从“存经验”走向“经验有依据、能按条件使用”

- **Audience move**: 带走有证据的阶段成果与研究边界
- **Relationships**: 本轮实证定位形成失败；后续任务验证继承同一基础工具
- **Title**: 从“存经验”走向“经验有依据、能按条件使用”
- **Core message**: 能展示知识库与管理机制
- **Content**: 能展示知识库与管理机制；能解释为什么某条候选失败；能追溯修改、结果与成本；还不能宣称稳定提高Agent正确率；感谢聆听

## X. Speaker Notes Requirements
- **Generation**: enabled
- **Filename**: match each SVG filename under notes/
- **Content**: 根据最终SVG覆盖每个事实、关系、分母、案例与证据边界；不声称截图是现场运行。
- **Total duration**: 15–20分钟，可按课堂时间选择实验页重点讲解。
- **Notes style**: 口语化，逻辑连接清楚，解释术语与数值。
- **Presentation purpose**: 展示已有知识库成品、解释沉淀机制并按真实失败介绍近期研究。

Revision contract 2026-11-28: Default Generate delivered-project revision copied into a new workspace; prior SVG source and historical outcomes remain immutable. User delegated the full visual design.22 pages, blue-white, editable tables, notes enabled; no audio or custom motion. Historical UI photos11/17; result screenshot11/28 is an actual read-only replay viewport, not a new model call.
