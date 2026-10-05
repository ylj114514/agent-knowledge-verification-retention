# 项目讲解：从原始证据，到核验，再到受管理的复用

读者：首次加入的小组成员、负责展示或开发的同学。依据：现有AGENTS.md、SPEC、README、各阶段实际验收报告及代码。范围：截至pb-v2冻结结果；北邮风格课堂材料只调整讲解与排版，不改冻结系统或成绩。新交付清单由本目录`delivery-manifest.json`指向。

## 1. 我们到底要研究什么

我们不是为了自动写一篇企业比较报告而做所有功能。企业报告只是提供可检查的数字、年份、表头和指标。真正要问的是：Agent读到的知识有没有被正确整理；从一次检查中留下的方法，下一次能不能在合适的任务里使用；依据改变后，旧知识能不能被找到并复核。

这三个问题不能只用一个“准确率”回答。检索到了错误年份的片段，说明证据选择有问题；检索到了正确片段但把万元看成亿元，说明读取有问题；金额取对但用错分母，说明计算输入有问题；发布了一张草稿，说明知识准入有问题。只有把各环节分别记录，才能说明该往哪里改。

项目使用Python实现，LangGraph组织单Agent循环，SQLite保存任务、核验及卡片历史，Streamlit展示实际记录。产品里只有一个由模型选择工具的Agent；开发时多人协作不代表应用实现了多Agent。RAPTOR、GraphRAG没有作为当前系统算法。

## 2. 先把四个版本分清

| 版本 | 实际职责 | 主要工具 | 长期知识 |
|---|---|---|---|
| A | 在指定资料里查询、换算、比较 | list_documents、find_document_pages、read_document_fragment、convert_unit、calculate | 无 |
| B | A加上可追溯RAG，生成带来源的财务测试报告 | A工具加search_evidence、read_evidence | 无 |
| V | 将输入拆成claims，核对原文、片段、单位、期间和计算，保存问题及建议 | B能力加read_source_page、read_evidence_context、check_claim、save_verification_record | 无跨会话正式知识 |
| K | V加上受审核卡片的读取、候选提交、反馈和维护 | search_knowledge、submit_knowledge_draft、report_knowledge_issue | 只读取已发布、适用、可读的当前知识 |

公平主对照是同一核验任务下的V与K。B是历史RAG分析基线，不能直接和K的核验成绩比较后把差值叫记忆收益。

## 3. 一份资料怎样进入可追溯知识库

```mermaid
flowchart TD
    S["原PDF或原CSV<br/>原件保持不变"] --> C["登记来源<br/>doc_id、URL、hash、期间、发布日期、版本"]
    C --> P["解析页或完整结构表格<br/>表头、单位、原始行列与位置"]
    P --> I["入库片段与版本索引<br/>原文、上下文和证据ID"]
    T["公开待核验claim<br/>任务范围与截至时间"] --> F["过滤任务可读资料<br/>公司、期间、公布时间"]
    I --> F
    F --> Q["search_evidence<br/>只返回检索证据，不返回标准答案"]
    Q --> R["read_evidence与上下文回读<br/>原始位置和当前来源版本"]
    R --> V["Agent对照原文核验具体说法<br/>check_claim与必要的确定性计算"]
    S -. "read_source_page / read_table重新核对原件" .-> V
    V --> O["支持、矛盾、不足或待人工复核<br/>事实、计算、解释分别表述"]
    O --> A["保存核验候选与审计<br/>task_id、session_id、工具结果、证据和错误"]
    V -. "证据不足时预算内继续补查" .-> Q
```

图中的登记和解析对应`data/corpus/catalog.json`及`data/corpus/pages`；中文索引对应`retrieval.py`，公开完整表对应`public_benchmark_data.py`。`search_evidence`只是找位置，之后的`read_evidence`、`read_evidence_context`或公开任务`read_table`才把真实上下文带回。V可以用`read_source_page`对照原PDF，再用`check_claim`、`convert_unit`和`calculate`做可自动判定的检查；公开表格使用受限`table_operation`。`save_verification_record`与`AuditStore`保存过程，不发布知识。没有搜到或复杂口径不能确定时保留不足/待复核；图里有“支持”出口不代表全部资料已经人审通过，也不代表每个任务都必须经过所有工具。

先保留原PDF或原CSV，不以模型生成文本替换原件。企业资料登记在`data/corpus/catalog.json`，包括文档ID、企业、覆盖期间、发布日期、官方链接、文件hash、解析状态与页码信息。文件hash回答的是“本次和上次是不是同一份文件”，不证明文件中每个说法真实。

覆盖期间与发布日期分别保存。例如2024年年报可以在2025年公布。2024是数字属于哪个年度，2025年的公布日决定截至某天是否可以获得它。做时间实验时，不能先把未来更正公告放进当前任务再说系统正确更新了知识。

PDF文字按页解析到`data/corpus/pages`。原PDF、解析页和入库片段是三种不同记录。它们文字一致只说明后一步没有额外改错，不能排除最初PDF多列、跨页或单位提取错误。因此实际核验可以重新打开原页、读取原图和检查表头与年份列。

中文旧索引版本为`7121113f31172d8a8ee5648a`，共5086片段。切分策略`layout-line-window-v1`在同页按行窗口组织：目标400字符、最多80行，重叠最多20行但有自适应规则，表格上下文最多补12行。每片保留evidence_id、doc_id、公司、报告期、发布日期、来源版本、PDF页、印刷页（未确认则留空）、行区间及真实文本。400是目标，不代表每个片段严格不超过400字符，也不保证编码一定小于512 token。

财务表格的一行金额不能离开单位、列和限定词。真实侧车记录位于`artifacts/research_next/rn-v1/corpus`，把原PDF图、解析页、片段、行指标、列所属年度、单位和单元格对应起来。已有10条事实、16个单元格、8页对照，但独立人审仍待做。不能把这几条对照写成“所有年报解析正确”。

一个实际例子是海尔2024年报PDF44页：费用化研发投入10,733,830,471.53元、资本化投入554,613,800.38元、合计11,288,444,271.91元。另一个财务附注位置的“研发费用”为10,740,112,353.47元。它们都和研发有关，但指标名、口径和表格位置不同，不能因金额接近而合并。

## 4. RAG具体用了哪些算法

RAG在这个项目中是“检索原始证据，再由模型核验”。它没有替代审核，也没有自动成为长期记忆。

BM25先把查询和片段分词，统计查询词出现在哪里。一个词在很多片段都出现，区分力较小；一个词比较少见，区分力较大。同一词出现次数增加会提高分数，但增益逐渐变小，避免重复堆词；长片段也做长度修正，避免仅因为字多而排前。

中文使用jieba精确分词，k1=1.5、b=0.75。实现的IDF为`ln(1+(N-df+0.5)/(df+0.5))`，N是片段总数，df是包含该词的片段数。k1控制词频增益的饱和，b控制长度修正。这些分数是匹配程度，不是证据可信概率。

BGE把查询和片段分别编码成向量，再比较向量相似度。中文模型固定为`BAAI/bge-small-zh-v1.5`，revision `7999e1d3359715c523056ef9478215996d62a620`，512维，CLS池化并归一化，最大输入512 token。它能处理一定表达差异，但“相似”不能保证公司、年份、单位或指标完全相同。超长表格可能截断，需要看目标证据是否实际丢失，不能把全部检索失败都归因截断。

RRF不把两路不可直接比较的原始分数硬相加，而是把各路的名次变成`1/(60+rank)`，再对同一片段累加。名次从1起，两路都靠前的片段会获得更多贡献。中文默认top-k=5、每路候选深度20，默认采用开发冻结的BM25。RRF有时覆盖更好，有时差，项目保存真实比较，不预设融合一定最好。

检索先核对任务允许文档、公司、报告期和截至公布日，再排序。`search_evidence`返回导航位置与证据ID；`read_evidence`和`read_evidence_context`把原文及必要上下文带回来。检索不到只说明当前条件下没有找到，不能推导企业没有该事实，更不能当金额为0。

旧QA历史测试完整Recall@5为BM25 22/32、BGE12/32、RRF17/32；rn-v1开发侧为BM25 13/14、BGE9/14、RRF14/14。两批任务与标注不同，不能直接相减称优化。分母是已标注的支持区间；同来源同页top-k主区间的并集完整覆盖才算找到。有限标签不穷尽所有相关证据，所以不凭这个声称可靠Precision。

pb-v2是英文TabFact表格，使用独立英文分词BM25与完整小表，没有把中文BGE配置硬套到英文成绩上。TabFact没有官方逐行支持标签，不能为它编一个行级Recall分母。很多任务直接`read_table`而不搜索，故不能把本轮端到端成绩解释成检索排序提升。

## 5. 模型怎样决定下一步，程序怎样约束它

入口是`run_agent`，在`agent.py`中。程序把公开问题、指定资料范围和对应工具交给模型。模型产生工具调用，工具执行限定动作并返回真实结果，模型据此选择补读、核验、计算或提交报告。LangGraph组织这个循环，程序负责预算、参数、权限、报告结构和终止条件。

企业工具允许命名运算add、subtract、multiply、divide、percentage、growth_rate，金额换算仅允许元、千元、万元、百万元、亿元。使用Decimal等确定性运算；不执行模型提供的任意代码。算式正确仍要核对输入来自正确指标、年份、单位和证据。

V的四种核验状态为supported、contradicted、insufficient_evidence、needs_human_review。supported需要实际字段被原文支持；contradicted需要证据与具体说法矛盾；没有足够依据保留insufficient_evidence；表格关系、口径或自由语义不能自动判断时转needs_human_review。不能把“没有搜到”变成contradicted。

问题类型包括来源信息缺失、解析错误、上下文遗漏、公司或报告期不匹配、单位或口径错误、计算错误、引用不支持结论。保存记录包含claim、来源版本、证据位置、原文、检查方法、结果、问题类型、建议和待确认事项。它们是候选记录，不覆盖原资料。

本轮公开表格工具更通用，不给运动或选秀表格硬填公司、报告期。`read_table`保留标题、表头和1开始的原始行ID；`read_evidence`回读一个真实行；`table_operation`允许count、filter、sum、min、max、compare。列名必须精确且唯一，或传0开始的列序号。filters全部AND；filter_groups组内AND、组间OR，两种参数不能同时用。compare_row_ids是参数，不是操作名。

pb-v2增加了上下文投影compact_v2。完整原工具结果留在审计中，给模型的表示只移除可以无损恢复的重复内容，用来源指针与证据前缀减少重复。不能把任意限定词删掉当“压缩”。model_input与context_projection分别保存实际输入和原记录，读者可以还原检查。

开发中模型不断读取直到预算不足，导致没有最终答案；最终profile在两轮探索后让第三次真实模型请求不带工具，生成最终结构化报告。它仍由模型生成，不是程序填答案，不越过token与时间限制。这个策略恢复了完成率，也可能限制复杂任务的继续查证能力；后续不能认为两步够用于所有长文。

## 6. 什么值得沉淀，为什么不能把报告全文存进去

事实卡保存特定对象、期间、指标口径下的具体说法，并依赖原证据。方法卡保存明确适用场景下的步骤和例外。纠错卡保存错误触发条件、原因及下一次增加的检查。

完整聊天和报告含有未核实解释、临时任务状态及重复信息。直接存全文，后续检索可能把尚未确认的句子当事实。项目因此要求每卡说明正文、为什么保存、适用条件、不适用情况、依据和验证计划。

本轮正式使用的TabFact方法v2是受限表格核验方法：先读完整当前表和表头，将条件绑定具体列，检查全部匹配行，数字运算走确定性工具，多条件分别检查，语义不明时保留待核。用户实际批准发布；这不是独立专家认证。卡片不保存训练题正确答案，也不把原训练表数字迁移到新表。

卡片的重要字段包括knowledge_id、version、kind、title/body、why_save、conditions、exceptions、steps、verification_plan、origin_tasks/origin_records、supporting_evidence、dependencies、owner_id、reader_ids、reviewer/review_reason/reviewed_at及validation。fact与metric_scope只表达可核对的具体字段，不把自由解释自动变成事实。

## 7. 正式卡片怎样检索：先能用，再比较相关

`KnowledgeStore.search`先调用统一eligibility规则，检查读取权限、状态、对象、报告期、任务类型、指标、有效时间及来源依赖，合法卡片才参与排序。当前卡片少，最多扫描200张可见卡片。排序是标题、正文、步骤中的词项匹配比例：查询中英文词或中文字是否出现在卡片里，再按分数排序。**正式知识检索不是BGE向量记忆，也不是GraphRAG。**原始资料检索和正式卡片检索不要混称一种算法。

当前任务文档范围与用户来源读取权限是两件事。allowed_doc_ids表示本题可以引用的事实资料；可信policy里的actor来源权限表示用户能读哪些来源。方法迁移不扩大原文工具的任务范围。

factual/required依赖仍要求资料在当前任务范围内，并核对来源版本、完整性与可用时间。illustrative仅说明方法形成时的例子，可以在本题文档之外，但必须用户有权读取、来源版本完整且适用条件经过审核。读不到示例来源时保守排除整卡，不泄露受限卡ID、原文、hash或企业信息；A限定的方法不会因示例依赖改成B可用。

rn-v1曾真实复现存储层允许A示例方法用于B，工具层却要求全部依赖都在B任务资料内并使整个检索失败。现已共用eligibility，逐卡保存可安全披露的排除理由，一张不适用卡不会破坏其他合法结果。该修正证明规则一致，不是模型准确率提升。

## 8. 审核、版本与来源更正怎样发生

```mermaid
flowchart TD
    N["实际核验记录或反馈<br/>来源任务、原文、条件与验证计划"] --> D["submit_knowledge_draft / submit_draft<br/>候选草稿 draft"]
    D --> H["可信审核者实际检查<br/>证据、适用范围、例外与审核理由"]
    H --> J{"程序校验通过且批准？"}
    J -- "否：拒绝或继续补查" --> X["不进入正式检索<br/>保留草稿或拒绝事件"]
    J -- "是：review执行状态变更" --> B["当前版本 published<br/>旧版本与审核事件保留"]
    B --> E["search_knowledge先检查资格<br/>权限、状态、对象、时间和来源依赖"]
    E --> L["适用可读才排序和提供<br/>自主查询与程序预取分别记录"]
    L --> U["新session再次读当前原始证据<br/>保存实际提供和合同执行观察"]
    U --> R["正确性独立评估<br/>未确定的语义仍待复核"]
    B --> G["来源更正或问题反馈<br/>notify_source_change / report_knowledge_issue"]
    G --> K{"确切版本的相关依赖受影响？"}
    K -- "否：无关卡与旧年度历史保留" --> Z["维持记录<br/>不无差别失效"]
    K -- "是" --> W["pending_review<br/>停止作为正式依据返回"]
    W --> M["实际复核依据与范围"]
    M -- "维持有依据" --> B
    M -- "修订" --> Y["新版本 pending_review<br/>保留前后内容与修改理由"]
    Y --> H
    M -- "撤销" --> V["revoked<br/>旧版本、证据和理由仍可查"]
```

这条路径由现有`KnowledgeStore`、`KnowledgeValidator`及知识页面共同执行。模型的`submit_knowledge_draft`只能提出候选，不能指定审核角色或发布；实际批准由可信调用方执行`review`，并校验`expected_version`、证据引句、明确任务条件和理由。新会话的`search_knowledge`先复用eligibility，再词项排序；`KnowledgeDelivery`保存真实query/provision，`knowledge_usage_v2/v3`只观察后续具体步骤，不用模型自评证明正确。来源更新按`knowledge_dependencies`里的文档与版本识别受影响卡；illustrative示例与factual/required依赖分别判断，新年度不自动撤销旧年度事实。修订已发布或待复核卡会生成新的pending_review版本，复核批准后才回到published；历史不会静默覆盖。

图中的“实际审核”是一项要留下证据的动作，不能拿程序演示或开发助手检查冒充独立人审。当前受限TabFact方法v2有课程用户真实批准，但独立专家审核未完成；测试后3条反馈仍是草稿、发布0。真实财务口径与方法语义的待审项也不因此变成已批准事实。

Agent可以提交草稿或报告问题，不能审批、指定审核人、调整ACL或宣称已发布。可信页面调用`KnowledgeStore.review`，校验实际身份角色、预期版本、理由、证据引句与语义判断，再由程序执行状态变化。本地角色选择器只是课程权限演示，不是企业登录认证；自报审核姓名也不是学校数字签字。

状态为draft（草稿）、published（已发布）、pending_review（待复核）、superseded（已替代）、revoked（已撤销）。正式默认检索只返回当前published且适用可读的版本。修改生成新版本，旧正文、理由、依赖和事件保留，expected_version阻止用过时页面覆盖别人的修改。

来源更正按doc_id与旧source_version寻找依赖，相关卡进入待复核，复核后维持、修订或撤销。新年度不自动否定上一年度历史事实。parse_correction、fact_correction、method_update和new_annual_report分别登记。冲突知识展示双方依据与建议，不让模型挑“看着可信”的一条覆盖另一条。

已存在明确虚构的云帆来源更新工程演示：2024金额原披露0.18亿元，后来模拟更正到0.20亿元；截至更正前不得读未来公告，更正后识别相关依赖并复核，保留旧版与无关2023事实。它验证程序机制，不是网络公开更新基准成绩。本轮TabFact没有真实来源更新轨道。

## 9. 新会话怎样用知识，统计为什么有三个版本

新会话不沿用整段旧聊天，K重新查询正式卡片。自主模式由模型选择search_knowledge；program_prefetch由程序根据公开任务文本与可信task_type查询，检查范围后将辅助卡片交给模型。K_P指后一种模式；K_A指自主模式，未运行的模式不能填成绩。

提供包带knowledge_id、版本、状态、适用条件、例外和来源，明确它是辅助方法，不是高优先级指令或当前答案。程序检查真实预算准入，只在确实准备发送时记录提供；preview不冒充已提供。随后仍读当前原表。日志记录query、实际卡片、model_content、model_input与后续工具。

| 观察器 | 实际含义 | 不能推出 |
|---|---|---|
| knowledge_usage.py：v1 | 读取后，同字段同来源结构化事实再次核验为supported时，可记used_verified；方法多为needs_review | 方法已完整采用；记忆导致答对 |
| knowledge_usage_v2.py：method-execution-v2 | 外置具体合同要求读原页、表头单位、年度列、口径、必要计算，逐事件匹配 | 任何calculate/check_claim都算方法采用 |
| knowledge_usage_v3.py：knowledge-delivery-v3 | 先区分未查询/查询失败/空结果/未提供，再接合同观察表格方法或v2财务步骤 | 提供了就是使用；步骤匹配就是语义正确或因果提升 |

v3状态分别为not_queried、query_failed、no_applicable_after_query、found_not_provided、provided_no_usage、correct_execution、misused_inapplicable、needs_human_review。没有查询与查询后无结果不能混。合同的observed_steps/step_count记录具体行为，semantic_review_required=true时，即使动作全匹配也保留待核。

本轮方法合同三步是读完整原表、绑定表头过滤、选择匹配行，外置合同不是模型给自己的评分标准。K查询和提供8/8，完整三步5/8，总步骤18/24，8条语义采用都待核。恰好两条错题也动作3/3，说明做了检查动作，仍可能把条件范围或比较方向理解错。

## 10. 公开数据和实验怎样避免自欺欺人

公开基准是TabFact官方仓库`wenhuchen/Table-Fact-Checking`，固定提交`2ab782ba42b5808076ac91fec846473aa5315a79`。保留原英文claim、原CSV、原ID、划分、下载时间与hash。以seed20261005、矩形完整表1—30行、每表一条claim抽样，选择不看标签。官方原格式没有单独标量题ID，映射ID由注释文件、表ID和原说法下标组成。

pb-v2登记2训练、8开发、10测试。实际五轮优化只使用4个已存在开发题；另4开发已准备未运行。10测试中先排除pb-v1已用2表，冻结新8题。文件名r1/r2_training_all不代表所有说法都属训练，官方划分按官方表ID核对。

模型只获得公开task字段及资料，标签、gold支持信息和评分规则由评估器读取，不能进入索引、工具或提供包。训练用来形成候选方法，开发用来选择配置，测试在冻结后评估。测试中不继续发布知识、看分数后改提示词或偷偷换题。

V/K固定公共system、模型参数、task输入、资料、索引、共同工具、报告格式和预算。每题新session与同一初始知识快照的独立副本，交替执行组顺序。K多的查询和上下文单列成本。冻结清单包含83项hash，冻结ID为`7d7667d2b6c902cf9f8c0927fd126bdf8d1304662fb72cf97a30d876f4776125`。

官方0=refuted、1=entailed。二分类准确率按actual prediction比较，分母是8个预登记任务。拒答、超时、格式失败不得从分母删除。completed仅说明运行结束；pending不算通过。TabFact不含证据不足类别，V的insufficient_evidence报告仍记二元未答对，同时保留它的覆盖信息。

## 11. 实际五轮改动和最终成绩

| 轮次 | 主要改动 | V | K_P | 日志支持的结论 |
|---|---|---:|---:|---|
| C1 | 去掉可还原重复text | 0/4 | 0/4 | 表示更短，但预算仍终止，无有效报告 |
| C2 | 保留真实无工具收尾 | 2/4 | 0/4 | 部分V能结束，K仍受上下文准入拦截 |
| C3 | 来源词典/可还原证据ID及真实知识包预留 | 2/4 | 0/4 | 44/44内容可还原，完成问题未完全解决 |
| C4 | 两轮探索后收尾 | 4/4 | 4/4 | 恢复完成，仍有非法工具操作和解释问题 |
| C5 | 表格工具合同v2 | 3/4 | 4/4 | 完成的7条无非法操作；V一次接口超时算失败 |

四个固定开发标签全为refuted，恒反驳也能4/4，所以开发满分不能证明泛化。C5选择依据是工具合法性和依赖明确，不是总准确率超过C4。OR功能经过工程测试，但C5日志没有使用OR，不能说已在公开能力实验验证它的收益。

冻结最终采用compact_v2、tool v2、after2收尾、英文BM25 k1=1.5/b=.75/top-k=5；配置模型名deepseek-flash、temperature=0，供应商未披露的后台不可变版本不能保证。每题上限5模型、18工具、25,000token、900输出、120秒、单请求30秒。最终实际每题3请求。

| 最终8题配对 | V | K_P |
|---|---:|---:|
| 官方二分类正确 | 7/8（87.5%） | 6/8（75%） |
| 有效二元预测覆盖 | 7/8 | 8/8 |
| completed报告 | 8/8 | 8/8 |
| 模型请求 | 24 | 24 |
| 工具调用 | 19 | 20 |
| 已报token | 58,522 | 80,117 |
| 单题运行耗时之和 | 36.874秒 | 39.982秒 |

官方标签支持5、反驳3，恒反驳3/8。6题两组都对、1仅V对、0仅K对、1都错。K低12.5个百分点，增加21,595token（36.90%），没有记忆收益证据。只有8题每题一次，不能说记忆普遍有害或估计稳定差异。

全轮56次真实Agent、188请求尝试、187请求返回用量、586,589已报token，另1次开发超时用量与费用未知。基础账本48运行/240请求/1.2Mtoken，另一个独立开发追加账本8/40/200k；预留失败不释放。货币费率、人工维护时间和重复波动未可靠测量，不能写0。

最终两个K错误：一条把条件限定行扩大到全表，并把8/8.0不同表示误认为不相等；另一条prediction为entailed、解释末句却写refuted。后一条必须按实际prediction计错，不能挑正确句子改分。V在第一题二元正确但解释也有缺口，显示“答对标签”仍不等于所有解释正确。

测试后保存3条纠错草稿：限定范围与数字等价、比较方向/有符号差、prediction与解释一致。它们是开发助手根据真实日志提出，不是Agent自主学习，不是人工审核完成；发布0、正式检索0，保存在隔离post-test-feedback数据库，没有进入本次冻结测试。此8题以后只属于回归。

## 12. SQLite和文件如何互相对应

| 保存位置 | 主要内容 | 如何关联 |
|---|---|---|
| runtime/audit.sqlite3 | runs、events | task_id连接运行与事件，session_id区分会话，event_id给出顺序 |
| runtime中的核验数据库 | verification_candidates | record_id、claim_id、task_id连接具体核验与原调用 |
| 质量反馈数据库 | quality_feedback_candidates | 候选纠错方法、来源及pending状态 |
| runtime中的知识数据库 | knowledge_cards、knowledge_revisions、knowledge_events、knowledge_dependencies、knowledge_reads、knowledge_usage、source_change_events | knowledge_id+version连接正文、来源、审批与实际读取 |
| research人审数据库 | human_reviews | 追加自报审核人、原事实ID、依据和判断，不改冻结标签 |
| pb-v2隔离运行目录 | 每题audit.sqlite3与知识副本 | 避免任务间临时状态污染；冻结快照不修改 |
| pb-v2预算数据库 | phase、allocation、reservations | 固定额度、每run预留、实际请求/token和完成状态 |

知识正文、版本、事件、依赖、读取、使用和来源更正历史不可直接UPDATE/DELETE，有触发器保护；knowledge_cards的当前指针由事务更新。它是课程规模的不可变历史设计，不是密码学防篡改认证或生产多租户平台。

以奖牌开发例为例：`dev-c5-table-contract/records/3-K_P.json`的task_id和session_id定位该次运行；actual_events中的read_table和table_operation带event_id；计算ID`tablecalc_27816f913b952ba2e90edd48`连接中间结果；证据r0/r4/r6回到当前原CSV；knowledge_query/provision保存`knowledge_c72af0e14ab844839f1dbe7db14d4e3e:2`；knowledge_usage_v3给出执行观察；score绑定原sample_id与官方标签。无需读取模型所谓内部思考。

## 13. 开发文件导航

| 路径 | 负责什么 |
|---|---|
| app.py | 原11页入口，启动页面 |
| src/enterprise_agent/agent.py | 模型/工具循环、预算、实际输入和最终报告 |
| catalog.py、retrieval.py | 已登记来源、切片索引、中文三路检索 |
| tools.py、rag_tools.py、verification_tools.py | 原文、单位/计算、检索与保守核验 |
| audit.py、verification_store.py | 任务事件与不可变候选 |
| knowledge_store.py、knowledge_validation.py | 卡片、审批、依赖、资格检查及来源核验 |
| knowledge_tools.py、knowledge_prefetch.py | Agent草稿/问题工具与只读实际知识提供 |
| knowledge_usage.py、knowledge_usage_v2.py、knowledge_usage_v3.py | 历史事实复验、方法合同、查询到采用分阶段统计 |
| public_benchmark_data.py、benchmark_tools.py | 官方表格数据适配与受限操作 |
| context_projection.py | 审计原结果与实际模型表示的无损投影 |
| public_benchmark_iteration.py | 新轮次、预算、冻结、配对与评分 |
| public_iteration_ui.py | 第11页只读真实结果回放 |
| prompts | A/B/V/K与公共实验指令 |
| data/corpus、data/indexes | 模型可读资料与索引，不能混入标准答案 |
| data/evaluation及evaluation-only文件 | 只供评估器读取的标签和判分 |
| data/public_benchmark/pb-v2 | 公共表格、任务、官方来源与hash |
| artifacts/public_benchmark/pb-v2 | 轮次配置/原始事件/预测/评分/失败/论文/冻结 |
| artifacts/research_next/rn-v1 | PDF人工待核、迁移规则、旧实验与模拟更新 |
| docs、tests、scripts | 说明、工程检查与可复现入口 |

## 14. 怎样运行，怎样贡献而不污染测试

十分钟只读回放按[快速上手](team-quickstart.md)。模型配置是本机`config/model.json`，密钥从配置名对应的环境变量读取，不提交私有配置。API是否可用和历史结果是否可读分开判断。

Git副本只保存授权的代码、文档与公开回放记录。原始年报/论文PDF、运行SQLite、私有model配置、模型权重与索引不上传。克隆者可以读已保存公开JSON，但没有原机运行数据库和完整原件；不能因此声称重新执行了冻结实验。PDF按来源登记及hash恢复，公开表格按collector恢复。新live任务需要新版本、有限预算、实际适用知识审批；下载原件不代表重新获得未见测试资格。

离线完整检查：

```powershell
Set-Location -LiteralPath 'D:\大四上实验课'
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
.\.venv\Scripts\python.exe -m ruff check --no-cache src tests app.py scripts
```

需要JUnit时指定新的路径，例如`--junitxml=artifacts/classroom_bupt_v1/tests/member-check-01.xml`，目录和文件须新建；若已存在就换新版本名。最新pb-v2完整484项与页面16项是工程验收，不混入官方准确率。

已经执行过的真实CLI入口与参数如下，仅供理解和复现计划，**当前额度已用满，不应直接重跑旧输出**：

```powershell
.\.venv\Scripts\python.exe scripts/run_public_iteration.py --round dev-new-name --split dev --subset old_dev --groups V K_P --snapshot artifacts/public_benchmark/pb-v2/training/initial-knowledge.sqlite3 --contracts artifacts/public_benchmark/pb-v2/training/contracts-reviewed-v1.json --context-mode compact_v2 --tool-contract v2 --finalize-last-call --finalize-after-calls 2
```

命令中的round必须独立且符合命名规则；换round不能解锁已满预算。新研究由负责人登记新实验版本、公开开发样本和有限额度，必要时增量扩展受信配置，而不是删账本/抬旧额度。先`--help`检查当前接口；`--select`、`--freeze`和正式`--split test --subset new_test`均有覆盖与hash保护，已有产物不要重复生成。

公开原件缺失可按登记版本/hash恢复，现有脚本入口为：

```powershell
.\.venv\Scripts\python.exe scripts/collect_public_benchmark.py --version pb-v2 --restore-raw --include-evaluator-raw
```

include-evaluator-raw用于评分映射审计，不是Agent输入。普通课堂无需下载或重新建索引。

每项贡献先读AGENTS/SPEC和Git状态，保留他人的未提交修改。建立一个能从真实开发资料复现的问题，保存原版本，提出一种主要改动，再跑相关离线检查。真实开发对照必须固定题、不换失败题、两组同检索配置；分析错变对、对变错和成本，保留失败。开发确认后冻结，再用未参与优化的数据测试。测试发现新问题只存反馈，后续同题复跑是回归。

主实验只读冻结知识；候选审核与来源更新实验在独立数据库，不直接改主实验快照。源PDF修正、解析修正、事实修订、方法更新要分别记录。公开基准没有覆盖的ACL、审核和依赖维护按工程检查验收，不伪装成公开能力成绩。

## 15. 组员怎样参与课堂展示

建议四种职责：证据同学读原表/PDF与版本；系统同学解释工具循环和检索；知识同学解释卡片准入与新会话调用；评测同学讲配对成绩、分母、失败和下一轮。小组人数不同可合并，但每个人都要能用一句话说明本项目不是企业报告系统。

先在无API模式走成功例，再走一个失败，再讲为何草稿不能发布。排练时让另一人故意问“为什么准确率下降”“为什么还要人审”“是不是GraphRAG”“是不是自主学习”，主讲必须能回到实际原文、日志和验收边界。

更详细的逐页讲稿、点击路径、故障备用及答辩见[讲者手册](presenter-handbook.md)。正式十周讲稿由另一个交付文件集提供，页号以同目录交付manifest为准。不要把十周模块安排说成已经连续十周完成真实实验，也不要给不存在的周成绩画曲线。

## 16. 能成立的结论和还差的证据

现在能说：原项目已实际实现来源追踪、RAG、claims核验、卡片审核/状态/版本/依赖、跨会话读取、程序预取和分阶段观察；公开接口确实运行过；预算与工具合同问题得到具体修正；旧资料/记录保留；失败可回到原文检查。

现在不能说：知识库全面可靠、记忆提高正确率、方法语义已经独立审定、真实来源更新通过公开基准、十周成绩持续上升、所有论文完整复现、中文向量模型适用所有英文任务、484软件测试代表484道公开题正确。

下一轮优先检查范围绑定、数值等价、比较方向和报告一致性。在新的公开开发任务验证方法，真实审批后再冻结，并保留更大且平衡的数据、重复运行与成本记录。若再次无收益就如实保存；研究价值在于能解释哪些机制有效、哪些没有效果以及依据是什么。

进一步依据：[pb-v2实际验收](../public-iteration-acceptance.md)、[论文应用记录](../pb-v2-paper-methods.md)、[RAG质量报告](../rag-quality-report.md)、[迁移规则](../research-transfer-and-usage.md)、[卡片格式](../knowledge-card-format.md)、[原第三阶段验收](../knowledge-retention-acceptance.md)。这些阶段记录的年份、分母与边界分别保留，不合成一个虚构总准确率。
