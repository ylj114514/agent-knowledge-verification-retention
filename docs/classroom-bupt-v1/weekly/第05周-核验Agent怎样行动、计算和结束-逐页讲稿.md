# 第5周：核验Agent怎样行动、计算和结束

ReAct背景与Chain-of-Table工程借鉴

这是一份依据当前真实成果组织的课堂讲解稿，不表示该周真实发生了全部开发。每份PPT12页：第1—10页主讲各90秒，共15分钟；第11—12页为备份，不计主讲。讲述时把程序检查、真实模型运行、历史回放、模拟案例和未完成项目分开。

先读本周组员准备清单，再按逐页稿练习。屏幕只保留短句，以下讲解供讲者使用；不要把备注全部贴上PPT。

## 第1页：模型选下一步，程序执行和记录

PPT上展示：

- 单Agent行动—观察循环
- 工具返回真实原文或确定性结果
- 不展示伪造内部思考

这一页讲什么：模型选下一步，程序执行和记录。

通俗讲解与逻辑：模型读任务后可以请求工具，程序校验参数并执行，结果回给模型，它决定继续或结束。我们借鉴ReAct的行动与观察循环，但不保存或伪造模型私有思考。LangGraph组织这个过程，审计记录只展示真实输入、工具参数、返回结果和最终报告。研究重点不是模型说它考虑过什么，而是它实际读了哪份来源、执行了哪个操作。

操作与真实记录出处：打开agent.py与一条实际工具事件，说明不是预设回答。

停留用时：90秒。先说问题，再指证据，最后说明边界；不要逐字读屏。

转场：任务先拆成可以单独核验的说法。

可复查依据：

- [agent.py](<D:/大四上实验课/src/enterprise_agent/agent.py>)
- [pb-v2-paper-methods.md](<D:/大四上实验课/docs/pb-v2-paper-methods.md>)
- [demo-public-iteration.md](<D:/大四上实验课/docs/demo-public-iteration.md>)

## 第2页：claims输入：一条记录检查一个说法

PPT上展示：

- 具体statement与claim_id
- 数值事实带对象、期间、指标和单位
- 多条件分开检查

这一页讲什么：claims输入：一条记录检查一个说法。

通俗讲解与逻辑：如果输入“这家公司研发好、投入大、增长快”，它同时包含事实和解释，不容易确定哪里对。我们拆成具体说法：哪家公司哪年的哪个指标是什么数值，或者表格中哪两个对象是否相等。结构字段帮助工具匹配原文，但待核claim本身可能人为错误，不得当标准答案。最终报告把原文事实、工具计算和模型解释分开，模型不能把自己的解释写成工具核验通过。

操作与真实记录出处：看verification-record-format.md与公开BenchmarkReport结构，指出两类任务共享原则而字段不硬套。

停留用时：90秒。先说问题，再指证据，最后说明边界；不要逐字读屏。

转场：具体说法需要四种结果，而不是所有问题都强行二选一。

可复查依据：

- [verification-record-format.md](<D:/大四上实验课/docs/verification-record-format.md>)
- [public-iteration-acceptance.md](<D:/大四上实验课/docs/public-iteration-acceptance.md>)

## 第3页：四状态与官方二分类协议分别处理

PPT上展示：

- 支持、矛盾、证据不足、待人工复核
- 检索不到不能直接判错
- TabFact拒答仍按二分类未答对

这一页讲什么：四状态与官方二分类协议分别处理。

通俗讲解与逻辑：核验业务允许四种状态：直接证据支持或矛盾、证据不足以及自动方法无法确认而待人工复核。检索不到只说明目前没拿到依据，不能证明事实为假。公开TabFact却要求支持或反驳，因此正式评分中insufficient_evidence不能算答对；保留这条报告不偷偷删掉，也不假装官方有证据不足标签。业务安全边界与基准评分协议都要说明。

操作与真实记录出处：打开最终V index6拒答记录及官方评分汇总，解释completed与有效二分类不同。

停留用时：90秒。先说问题，再指证据，最后说明边界；不要逐字读屏。

转场：然后看工具如何核对数值而不运行任意代码。

可复查依据：

- [verification-record-format.md](<D:/大四上实验课/docs/verification-record-format.md>)
- [public-iteration-acceptance.md](<D:/大四上实验课/docs/public-iteration-acceptance.md>)
- [analysis.public.json](<D:/大四上实验课/artifacts/public_benchmark/pb-v2/final-new-test-v1/analysis.public.json>)

## 第4页：确定性工具限制允许操作

PPT上展示：

- 单位转换与Decimal计算
- 表格filter/count/sum/min/max/compare
- 没有eval或任意代码执行

这一页讲什么：确定性工具限制允许操作。

通俗讲解与逻辑：模型负责说明想算什么，但不把它生成的一段Python直接执行。程序只接受定义好的操作和参数，检查单位、列、行和数据类型，再给可重复结果。Decimal处理金额和单位避免浮点表达误差。算术正确只是一个环节：操作数仍要来自正确公司、年份和口径。表格中的8与8.0也应该当数值比较，不能因为格式不同认定矛盾。

操作与真实记录出处：指benchmark_tools.py操作枚举和原财务计算工具；看计算记录中的输入、结果与ID。

停留用时：90秒。先说问题，再指证据，最后说明边界；不要逐字读屏。

转场：对工具有中间结果的需求来自Chain-of-Table。

可复查依据：

- [benchmark_tools.py](<D:/大四上实验课/src/enterprise_agent/benchmark_tools.py>)
- [verification-record-format.md](<D:/大四上实验课/docs/verification-record-format.md>)
- [analysis.public.json](<D:/大四上实验课/artifacts/public_benchmark/pb-v2/final-new-test-v1/analysis.public.json>)

## 第5页：Chain-of-Table：每一步留下可检查结果

PPT上展示：

- 选择预定义操作与参数
- 执行后观察中间表或数值
- 有明确终止，再生成答案

这一页讲什么：Chain-of-Table：每一步留下可检查结果。

通俗讲解与逻辑：论文让模型在预定义表格操作中选择下一步，程序执行后给出中间结果，继续循环到结束。我们借鉴了可检查操作链，不运行原作者完整算法：当前只有受限filter、count、sum、min、max、compare，没有完整五类操作、模型扩列和作者few-shot协议。每一步的列绑定、行集合、结果与来源依赖保留，别人才能检查“到底算了什么”，不是只有最终标签。

操作与真实记录出处：打开固定论文2401.04398v2第4页Algorithm 1和第5页方法说明，再对应benchmark_tools.py。

停留用时：90秒。先说问题，再指证据，最后说明边界；不要逐字读屏。

转场：明确操作集合之后，AND与OR也必须明写。

可复查依据：

- [pb-v2-paper-methods.md](<D:/大四上实验课/docs/pb-v2-paper-methods.md>)
- [2401.04398v2_chain_of_table.pdf](<D:/大四上实验课/artifacts/public_benchmark/pb-v2/papers/2401.04398v2_chain_of_table.pdf>)
- [benchmark_tools.py](<D:/大四上实验课/src/enterprise_agent/benchmark_tools.py>)

## 第6页：工具合同v2：行列与条件不含糊

PPT上展示：

- 原始行ID从1开始，列索引从0开始
- filters为AND；filter_groups组间OR
- 非法操作明确报错，不默改含义

这一页讲什么：工具合同v2：行列与条件不含糊。

通俗讲解与逻辑：工具v2把参数语义写清楚：行号对应原始表，列可以精确绑定表头，多条件filters同时成立，filter_groups允许组间OR且不能与filters混用。compare_row_ids是compare的参数，不是一个新操作名。非法调用要返回允许操作和错误位置，不能把错误名字悄悄改成合法操作后假装模型做对了。OR通过工程测试，但本轮真实C5没有用到OR，所以不能宣称OR带来公开准确率改善。

操作与真实记录出处：指benchmark_tools.py的v2合同和C4非法调用，强调新版本默认不改变旧v1任务。

停留用时：90秒。先说问题，再指证据，最后说明边界；不要逐字读屏。

转场：下面从真实奖牌任务看一次完整链。

可复查依据：

- [benchmark_tools.py](<D:/大四上实验课/src/enterprise_agent/benchmark_tools.py>)
- [public-iteration-acceptance.md](<D:/大四上实验课/docs/public-iteration-acceptance.md>)

## 第7页：真实开发回放：两国是否都获11枚奖牌

PPT上展示：

- Puerto Rico原始行4：total=11
- Colombia原始行6：total=7
- compare得到11>7，差4

这一页讲什么：真实开发回放：两国是否都获11枚奖牌。

通俗讲解与逻辑：原说法是两国都获得11枚总奖牌。K先读取完整表头，确定total不是gold，随后执行compare列total、行4和6。程序返回左11右7、关系大于、差4，所以“都为11”被反驳。引用依赖包含表头r0与实际行r4/r6。这个例子是真实接口历史记录，但K事前收到方法并不能单独证明方法导致正确；V/K效果还要同题配对。

操作与真实记录出处：打开dev-c5-table-contract/records/3-K_P.json；看事件12 read_table和19 table_operation，不现场新调用。

停留用时：90秒。先说问题，再指证据，最后说明边界；不要逐字读屏。

转场：正确操作以外，调用预算也影响能否得到最终报告。

可复查依据：

- [demo-public-iteration.md](<D:/大四上实验课/docs/demo-public-iteration.md>)
- [3-K_P.json](<D:/大四上实验课/artifacts/public_benchmark/pb-v2/dev-c5-table-contract/records/3-K_P.json>)

## 第8页：探索不能用完全部预算而没有最终报告

PPT上展示：

- 限制模型、工具、token与时间
- 两轮探索后第三次真实收尾
- 不足就如实记录，不预设答案

这一页讲什么：探索不能用完全部预算而没有最终报告。

通俗讲解与逻辑：前几轮虽然工具读到了表，仍可能因为上下文预算耗尽而没有报告。最终方案两轮模型探索后，第三次请求不给工具，让模型基于已读内容生成结构化报告。这是一次真实模型请求，不是代码替它填标签。仍然检查预算、超时和报告来源，不能因为需要演示就绕过限额。收尾让任务更可运行，也可能限制探索深度，所以要保留失败和后续效果。

操作与真实记录出处：看C1到C4配置与agent.py finalize_after_calls；指最终实际每题3请求。

停留用时：90秒。先说问题，再指证据，最后说明边界；不要逐字读屏。

转场：报告还需要检查是否引用了真实读取与计算。

可复查依据：

- [public-iteration-acceptance.md](<D:/大四上实验课/docs/public-iteration-acceptance.md>)
- [agent.py](<D:/大四上实验课/src/enterprise_agent/agent.py>)

## 第9页：报告校验能挡住假引用，但不能证明语义

PPT上展示：

- 引用必须来自当前实际读取
- 计算ID必须真实存在
- 结构合法不等于解释正确

这一页讲什么：报告校验能挡住假引用，但不能证明语义。

通俗讲解与逻辑：程序可以拒绝模型自拟未读证据ID，也可以检查计算引用是否指向实际工具结果。结构JSON合法则说明格式满足要求，不能自动证明解释和条件正确。最终K有预测支持、解释末句反驳的矛盾；V也有分类正确而解释范围错误。我们因此保留prediction作为官方评分输入，同时把语义疑点单独记录，不能择一句正确解释给它改分。

操作与真实记录出处：在最终index6查看prediction与解释，接着展示相关诊断字段，不展示私人思考。

停留用时：90秒。先说问题，再指证据，最后说明边界；不要逐字读屏。

转场：本周完成调用链，下一步再从问题中提炼候选方法。

可复查依据：

- [analysis.public.json](<D:/大四上实验课/artifacts/public_benchmark/pb-v2/final-new-test-v1/analysis.public.json>)
- [agent.py](<D:/大四上实验课/src/enterprise_agent/agent.py>)
- [public-iteration-acceptance.md](<D:/大四上实验课/docs/public-iteration-acceptance.md>)

## 第10页：第五周交付：真实调用链与可追踪错误

PPT上展示：

- 工具、原文、计算、报告可互查
- 受控操作已运行且保留失败
- 下一周从这些记录形成候选知识

这一页讲什么：第五周交付：真实调用链与可追踪错误。

通俗讲解与逻辑：本周主讲到此能解释一个任务如何开始、读取、计算、核验和结束。受控工具和收尾已运行验证，但Agent仍会误读范围、方向和口径。因此接下来沉淀的对象不是完整报告，更不是所有模型解释；应该从实际问题里提炼可迁移检查步骤，带来源和适用条件保存为候选。未经审核先不用于下一次正式任务。

操作与真实记录出处：演示员回到奖牌成功链，再用index6说明未解决问题，避免只展示正例。

停留用时：90秒。先说问题，再指证据，最后说明边界；不要逐字读屏。

转场：进入第六周：从任务记录到知识卡草稿。

可复查依据：

- [demo-public-iteration.md](<D:/大四上实验课/docs/demo-public-iteration.md>)
- [public-iteration-acceptance.md](<D:/大四上实验课/docs/public-iteration-acceptance.md>)
- [knowledge-card-format.md](<D:/大四上实验课/docs/knowledge-card-format.md>)

## 第11页：是不是只有工具算对就算任务正确

PPT上展示：

- 算术与事实输入分开
- 条件范围错，最值仍可能算对
- 口径错误不能被正确算式救回

这一页讲什么：是不是只有工具算对就算任务正确。

通俗讲解与逻辑：工具对全表计算最小值可能完全正确，但说法只要求某个条件下的行，此时选错范围仍会得错误结论。同理两个不同口径金额相减，算术正确不能使比较有效。核验要先绑定对象、期间、口径和范围，再执行确定性计算。

操作与真实记录出处：展示最终index4 filter与min都执行成功却误用范围。

停留用时：备份页，不计15分钟主讲；有提问时使用约60—90秒。

转场：回答完问题后返回本周主讲结束页。

可复查依据：

- [analysis.public.json](<D:/大四上实验课/artifacts/public_benchmark/pb-v2/final-new-test-v1/analysis.public.json>)
- [verification-record-format.md](<D:/大四上实验课/docs/verification-record-format.md>)

## 第12页：是否完整复现ReAct与Chain-of-Table

PPT上展示：

- 借鉴行动观察及命名操作
- 没有论文完整提示词与参考模型
- 只报告本项目真实分数

这一页讲什么：是否完整复现ReAct与Chain-of-Table。

通俗讲解与逻辑：可以回答：不是完整复现。ReAct提供行动观察循环背景，Chain-of-Table启发表格操作链。我们用当前单Agent、受限工具和真实API做局部工程借鉴，没有作者完整操作集和全部数据协议。论文作者的高分不能放在我们结果图中。

操作与真实记录出处：打开论文应用说明的未复现部分。

停留用时：备份页，不计15分钟主讲；有提问时使用约60—90秒。

转场：回答完问题后返回本周主讲结束页。

可复查依据：

- [pb-v2-paper-methods.md](<D:/大四上实验课/docs/pb-v2-paper-methods.md>)

## 本周可能提问与回答

**问：为什么不直接让模型算？**

数值计算要可重复和可追踪，限定工具给明确输入、结果和计算ID；模型仍需决定正确范围与口径。

**问：第三次收尾是不是预设答案？**

不是，第三次是真实无工具模型请求，记录实际输入与输出，不由程序填官方标签。

**问：completed代表正确吗？**

只代表运行有最终报告。官方标签、格式、引用支持和方法语义需要分别判断。

## 组员课前准备清单

- 会解释ReAct行动观察与工具真正执行的区别。
- 演示员练习奖牌事件12/19和原始行4/6。
- 评测员准备结构合法但语义错误的index6，不擅自替换prediction。

课堂出现故障时：使用已经保存的原始记录或PPT证据表回放；不要将预设内容冒充现场真实Agent运行，不删除历史输出绕过保护。
