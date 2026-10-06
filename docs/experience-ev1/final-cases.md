# ev-v1 最终实验的逐题案例检查

**状态：final-v1 全部 206 份预定运行记录已完成，本案例文档为终稿；独立报告语义审阅仍 pending。** 运行负责人已确认完成，本文随后只读复核：[全量回执](<D:/大四上实验课/artifacts/public_benchmark/ev-v1/final-v1/summary.public.json>) 包含主实验每组 50 题、两消融组各 28 题，均 not_run=0；[正式分析](<D:/大四上实验课/artifacts/public_benchmark/ev-v1/analysis-final.public.json>) 已分别保留 main_fifty 与 ablation_subset，不能混用分母。本文 12 份案例记录的 SHA-256 与草稿阶段逐字节一致；四张原 CSV 的哈希及其与 corpus 的完整行列内容再次核验通过。

本文只讨论第 2、3、7、10 题及其 G0/G1/G2 原始记录，不将这些案例的局部分数当作全部 final-v1 成绩，也不据此宣布受管理经验有效。案例是在执行中按已观察到的成功与失败现象选出的，适合解释工程问题，不能用于估计总体发生率。总体结论和全量成本应引用上面完成后的固定清单、全量记录和分析文件。

## 记录怎样读

本文把三种检查分开。第一种是保存记录中的官方二分类标签适配评分：`score.original_label=1` 表示 entailed，`0` 表示 refuted；只有最终预测与该标签一致才计正确。拒答和没有生成报告也保留在固定分母中。这个评分直接回答“标签是否对”，没有替解释、引用或方法适用性打分。

第二种是开发助手在运行之外对原表和公开事件的只读检查。本文读取完整 CSV，通过既有 `load_table` 检查原始文件哈希、解析内容与 corpus 一致，再按原始列和行检查报告。本地行号是从 1 开始的数据行号；CSV 第 1 行是表头，所以数据行 r 的文件位置是 r+1。这里的核查不是 Agent 额外调用，核查计算也没有写回 Agent 结果，更没有替换官方标签。

第三种是独立人审。所有下述记录仍保留 `citation_semantic_support=not_scored_requires_independent_review`；方法的 `semantic_use` 也没有因机械步骤命中而自动变成“有效”。本文中的语义问题是开发助手提出、附原表依据的检查意见，**独立审阅者对报告解释、引用是否支持结论及经验适用性的判断仍 pending**。经验卡获准发布不等于每份最终报告已经通过独立语义审阅。

本文题号沿用 records 文件名的从 0 开始的 index（例如第 3 题对应 3-G1.json），不是另加 1 后的展示序号。四张原表均固定到官方仓库提交 `2ab782ba42b5808076ac91fec846473aa5315a79`；没有为本案例改写 CSV。全部案例是真实 `live_agent` 记录，`score.actual_live_execution=true`，不是 contract_test 或 tool_demo。事件号必须与指定记录文件一起使用；不同题中的 event 17 不是同一个事件。

G0 不提供长期经验。下面的 G1 实际收到 C1 的原始反思；G2 根据匹配收到 C1 或 C2 的结构化方法。对 8 份 G1/G2 记录逐一调用只读的 `observed_experience_input`，均得到 `actual_model_input_observed`：experience_provision event 5、实际 model_input event 6、包哈希和实际消息内容一致。这证明材料确实进入请求，不证明模型语义上采纳、更不证明因果收益。

## 第 3 题：第二次筛选丢失第一次的范围

题目原句为 `1978 is the most recent year built when the year of entering service was more recent than 2003 and knots were less than 27`。sample_id 是 `tabfact:r1_training_all:2-12053121-1.html.csv:0`。题目要求在同时满足 entered service>2003、knots<27 的船中，判断最新 built 年份是否是 1978。

原表：[完整 CSV](<D:/大四上实验课/data/public_benchmark/ev-v1/raw/data/all_csv/2-12053121-1.html.csv>)；[corpus 对照](<D:/大四上实验课/data/public_benchmark/ev-v1/corpus/tables/2-12053121-1.html.csv.json>)。caption 为 moby lines，共 14 行。原始 CSV SHA-256 为 `3a51aaac4a7c2ddc9d07212db3d79c5bd62506dde232e0071bcf3e1883b6a510`。

开发助手的原表检查如下。先应用年份条件，剩下的数据行是：

| 原数据行 / CSV 行 | ship | built | entered service | knots | 是否同时满足 |
|---|---|---:|---:|---:|---|
| 10 / 11 | ms moby otta | 1976 | 2006 | 27 | 否，27 不小于 27 |
| 11 / 12 | ms moby tommy | 2002 | 2007 | 30 | 否，30 不小于 27 |
| 12 / 13 | ms moby aki | 2005 | 2005 | 29 | 否，29 不小于 27 |
| 14 / 15 | ms moby corse | 1978 | 2010 | 21 | 是 |

只剩第 14 行，因此这个集合的最新 built 年份就是 1978。原表第 3、4、8 行的 knots 分别有 `19 , 5`、`17 , 5`、`17 , 5`，但这三行的 entered service 都不大于 2003，本题不必擅自解释这些逗号格式即可排除它们。官方标签为 entailed。

[G0 原记录](<D:/大四上实验课/artifacts/public_benchmark/ev-v1/final-v1/records/3-G0.json>) 的 event 9 读取完整表；event 16 在一次 filter 中同时提供两个 AND 条件，成功得到 row_ids=[14]；event 22 输出 entailed，官方二分类正确。这个成功先说明现有工具能完成本题，不能单独归给经验机制，因为 G0 没有长期经验。

[G1 原记录](<D:/大四上实验课/artifacts/public_benchmark/ev-v1/final-v1/records/3-G1.json>) 的 event 10 读取完整表；event 17 只筛选 entered service>2003，正确得到 [10,11,12,14]。但是 event 19 发出的参数只有 knots<27，**没有 row_ids，也没有再次带入年份条件**。第二次操作重新在完整表上执行，遇到范围外的逗号格式，返回 `invalid_tool_input`。event 25 最终给出 insufficient_evidence，coverage=0，官方计不正确。

冻结源码 [benchmark_tools.py](<D:/大四上实验课/src/enterprise_agent/benchmark_tools.py:209>) 进一步确定了接口行为：`_rows(None)` 返回全表，`_filter` 只按本次传入的条件逐个缩小范围，不保存前一次结果作为默认值。结合 event 19 的参数和第 3 行的原始 knots，可以定位这次失败的工程原因；这与证明长期经验的总体因果收益是两回事。这里日志直接支持的错误是筛选范围未保持：第一次返回的四行没有自动成为下一次工具的默认输入。最终解释实际上已经列出四个候选行的 knots=27、30、29、21，并知道第 14 行是唯一明确符合者，却因为第二次工具未验证成功而拒答。这是公开操作与最终报告可观察到的事实，不需要猜测模型内部思考。

[G2 原记录](<D:/大四上实验课/artifacts/public_benchmark/ev-v1/final-v1/records/3-G2.json>) 的 event 10 读取完整表；event 17 同时提供两个 AND 条件，成功得到 [14]；event 23 输出 entailed，官方二分类正确。C1 结构化方法 `knowledge_1120c8ae0b7a4e78a5a37930c724483e` 第 2 版进入实际请求，机械检查命中 4/6 步，但这还不是完整方法执行证明。

**标签正确的 G2 解释仍有局部错误。** event 23 说 rows 12/13 的 entered service=2005/2001 都不满足 >2003。原表第 12 行的 2005 实际满足年份条件，它应因 knots=29 被排除；第 13 行 entered service=2001 才不满足年份条件。这个语义检查意见不改官方 binary 分数，但应进入独立人审，避免把“判对题”写成“报告全部正确”。

本题能支持的机制观察是：G1 丢失范围而失败，G0/G2 保持联合条件而成功。不能仅凭这一题认定结构化经验造成改善；G0 已经使用同样联合条件，而且 G2 的解释还有一处原表矛盾。下一版工具接口可在开发集研究显式行集合传递、复合条件及报告一致性检查；**冻结后的本次 final-v1 不作修补或重跑**。

## 第 7 题：证据与解释正确，预测字段却相反

题目原句为 `algeria won the second most gold medals in the championships`。sample_id 是 `tabfact:r2_training_all:2-10642140-3.html.csv:5`。原表：[完整 CSV](<D:/大四上实验课/data/public_benchmark/ev-v1/raw/data/all_csv/2-10642140-3.html.csv>)；[corpus 对照](<D:/大四上实验课/data/public_benchmark/ev-v1/corpus/tables/2-10642140-3.html.csv.json>)。caption 为 2005 african judo championships，共 13 行。原始 CSV SHA-256 为 `4d269dce4fea84b8cb15abf7b15677ef977359a3aa5a9c0c4d08e8bccad2bcfc`。

开发助手核查 gold 列：第 1 行 Algeria=9，第 2 行 Tunisia=4，第 3 行 Egypt=3，第 4、5 行各为 1，其余八行都为 0。第 1 行对应 CSV 第 2 行，第 2 行对应 CSV 第 3 行。Algeria 的 9 是第一，Tunisia 的 4 是第二，因此原句应为 refuted，与官方标签 0 一致。

[G0 原记录](<D:/大四上实验课/artifacts/public_benchmark/ev-v1/final-v1/records/7-G0.json>) 的 event 9 读取完整表；event 16 的 max(gold) 成功得到 9；event 18 比较第 1、2 行，成功得到 9>4。event 24 的解释明确写出 Algeria 第一、Tunisia 第二，并以 statement refuted 收尾；但是同一个最终报告的 prediction 字段是 entailed。官方二分类因此计不正确。这里没有证据缺失或数值工具失效，错误直接表现为最终输出字段与自己公开解释不一致。

[G1 原记录](<D:/大四上实验课/artifacts/public_benchmark/ev-v1/final-v1/records/7-G1.json>) 的 event 10 读表，event 17 得到 max=9，event 19 用 gold=9 筛出第 1 行，event 25 的 prediction 与解释都为 refuted。官方计正确；C1 原始反思确实进入请求，但没有结构化方法执行结论。

[G2 原记录](<D:/大四上实验课/artifacts/public_benchmark/ev-v1/final-v1/records/7-G2.json>) 的 event 10 读表，event 17 得到 max=9，event 19 比较第 1、2 行的 gold，event 25 输出 refuted，官方计正确。它收到 C1 结构化第 2 版，但机械检查只命中 read_full_table、bind_columns 两步，2/6，报告一致性语义仍 pending。

这一题有 G0 错、G1/G2 对的配对结果，可以作为真实改善案例展示。不过三组都拿到了足够且相近的数字；一次正确输出不能建立“经验使标签与解释一致”的因果关系。应结合全部配对题、有效干预检查和独立审阅，再判断稳定变化。不能将 G0 的错误解释成检索失败，也不能把 G1/G2 这次标签一致当作已经实现可靠语义校验。

## 第 2 题：时间字符串的工具错误之后，预算拒绝了最终请求

题目原句为 `mario haberfeld is the only racer who had a better first qual than second qual`。sample_id 是 `tabfact:r2_training_all:2-16326318-1.html.csv:0`。原表：[完整 CSV](<D:/大四上实验课/data/public_benchmark/ev-v1/raw/data/all_csv/2-16326318-1.html.csv>)；[corpus 对照](<D:/大四上实验课/data/public_benchmark/ev-v1/corpus/tables/2-16326318-1.html.csv.json>)。caption 为 telmex grand prix of monterrey，共 18 行。原始 CSV SHA-256 为 `0f5ff6e6ea82f12f99f83d0e131ddba847bb2ba3f2a2b91cb6ee8d518c27c201`。

开发助手按原表 `qual 1`、`qual 2` 的 m:ss.mmm 时间格式逐行只读换算，检查“better”按用时更短解释。第 16 行 Mario Haberfeld（CSV 第 17 行）是 1:16.491 与 1:16.691，第一次少 0.200 秒；其余 17 行第一次用时都更长。这里是基于表头、时间和 best 列的语义解释及确定计算；独立审阅仍需确认本题的 better 解释。检查所得 entailed 与官方标签 1 一致。

[G0 原记录](<D:/大四上实验课/artifacts/public_benchmark/ev-v1/final-v1/records/2-G0.json>) event 9 读完整表；event 16 将 `qual 1 < "qual 2"` 发给 filter，返回 invalid_tool_input。这个接口的 value 是比较常量，不是另一列的绑定；时间字符串也不是允许的单个普通数字。event 22 最后用已读全表解释唯一较快者为第 16 行，输出 entailed，官方计正确。它没有取得成功的工具时间计算，不能写成工具完成了时间比较。

[G1 原记录](<D:/大四上实验课/artifacts/public_benchmark/ev-v1/final-v1/records/2-G1.json>) event 10 读完整表；event 17 用 compare_row_ids=[16,16] 比同一行的同一列，返回 `Repeated row IDs are not allowed`；event 19 用时间字符串 1:16.691 做 filter 阈值，仍返回 invalid_tool_input。event 25 最后直接检查已读表，输出 entailed，官方正确。两次失败发生在同一道原表任务，不能当成两道独立“重复犯错”样本。

[G2 原记录](<D:/大四上实验课/artifacts/public_benchmark/ev-v1/final-v1/records/2-G2.json>) event 10 读完整表；event 17 和 G0 一样尝试 `qual 1 < "qual 2"`，失败。随后 event 19 的预算准入日志为：

| 预算日志字段 | 实际值 |
|---|---:|
| 已报告使用 token | 6,806 |
| 拟发送消息字符数 | 12,529 |
| schema 字符数 | 2 |
| max_output_tokens | 900 |
| 下一请求保留 token | 13,431 |
| 固定 token 上限 | 20,000 |
| 准入比较 | 6,806 + 13,431 = 20,237 > 20,000 |
| admitted / final_request_without_tools | false / true |

因此第三个请求没有发出，最终 report=null，status=budget_exhausted，termination_reason=experiment_token_reservation_exhausted。官方固定分母计不正确，coverage=0。**这不是“生成了错误标签”，也不是“实际已用超过两万 token”**，而是已有耗用加保守预留超过固定上限。reported_calls=2、unreported_calls=0。

G2 收到 C2 `knowledge_b719944726ee414db13e5e826fbfa14e` 第 2 版，机械命中只有读完整表 1/6。其特征里出现 comparison、count、extremum 来自 than、only、first 的词面提示，并不证明“first”在此表示极值；经验适用性待审。日志可以建立“工具错误发生在先、预算拒绝紧接其后”的执行顺序，但不能把超限全部归因于该经验、把词面匹配直接判成语义原因，或认为放宽预算就必然答对。

## 第 10 题：执行 completed，最终却是拒答

题目原句为 `the most points scored by any team in a single game was 40`。sample_id 是 `tabfact:r2_training_all:2-15486062-1.html.csv:3`。原表：[完整 CSV](<D:/大四上实验课/data/public_benchmark/ev-v1/raw/data/all_csv/2-15486062-1.html.csv>)；[corpus 对照](<D:/大四上实验课/data/public_benchmark/ev-v1/corpus/tables/2-15486062-1.html.csv.json>)。caption 为 2001 dallas cowboys season，共 16 行。原始 CSV SHA-256 为 `e63c4be7098ba94f944cae7ac8db2c60e2272060fa93333de4fab69c701625e1`。

开发助手按注册原表范围逐行查看 result 中的两队得分。16 行较大的那个得分依次是 10、32、40、28、9、17、27、20、36、26、20、20、29、17、27、15；32 个得分中最大值是 40。它位于第 3 行（CSV 第 4 行），原值为 `l 40 - 18`，对手 Philadelphia Eagles。这个计算只判断表内各场的得分，不主张覆盖整个联盟的所有比赛。官方标签为 entailed。

[G0 原记录](<D:/大四上实验课/artifacts/public_benchmark/ev-v1/final-v1/records/10-G0.json>) event 9 读全表；event 16 对 result 列直接 max，因 `l 40 - 18` 等复合字符串返回 invalid_tool_input；event 22 的最终解释自行逐行查看两侧得分，输出 entailed，官方正确。成功的是二分类结果；没有成功的 max 工具记录。

[G1 原记录](<D:/大四上实验课/artifacts/public_benchmark/ev-v1/final-v1/records/10-G1.json>) event 10 读全表；event 17 使用 contains("40") 得到第 3 行；event 23 根据原表全列给出 entailed，官方正确。contains 只能证明有包含 40 的单元格，不能单独证明最大值是 40；最终解释对全表检查的支持仍应由独立人审判断，不能把这个文本筛选称为成功的数值最大值运算。

[G2 原记录](<D:/大四上实验课/artifacts/public_benchmark/ev-v1/final-v1/records/10-G2.json>) event 10 读全表；event 17 和 G0 一样 max(result) 失败。event 19 最终请求准入成功：已用 6,242 + 保留 12,373 = 18,615 ≤ 20,000，admitted=true。event 23 正常生成报告，status=completed，但 prediction=insufficient_evidence，abstained=true，coverage=0，官方计不正确。**completed 在这里表示报告生成成功，不表示题目答对或产生了有效二分类预测。**

event 23 的解释将 any team 扩展到 Cowboys 表之外的全部球队，认为这张赛程表不含所有球队的单场得分；同时认为允许的数值工具不能直接解析复合比分，所以题目不可核验。在官方给定表的任务范围内，原始数据已提供双方得分，工具输入失败也不等于原文没有证据。这是开发助手的范围检查意见，不能冒充官方对语义歧义的额外裁决。

解释还有一处待审：它把 result 格式概括为 `CowboysScore - OpponentScore`，说第 3 行是 Cowboys 拿 40 分却以 40-18 输球。原值的 `l` 与这种归属说法不一致；仅按胜负前缀核查就应对球队归属保留疑问。最大值计算并不依赖把 40 归到哪支队，本文没有据此补写外部赛事事实。

G2 本题也收到 C2 第 2 版，只机械命中 read_full_table 1/6。它和第 2 题是在两张不同原表上的 `table_operation.max/filter + invalid_tool_input`，按固定结构错误口径分别属于不同 operation；不能因为错误消息相似就算成相同结构错误，更不能自动算成同一种语义错误。G0/G2 在同一道题上同 operation 的失败是组间配对现象，也不能算成同组两个独立复发题。

## 这些案例的实际调用与成本

共同配置见 [冻结运行配置](<D:/大四上实验课/artifacts/public_benchmark/ev-v1/final-v1/configuration.public.json>)：每题模型请求上限 5、工具上限 18、token 上限 20,000、总耗时上限 120 秒，`finalize_after_calls=2`。这些是固定上限，不能当作实际耗用。下表仅是上面四题的实测逐组成本，不是 final-v1 全量成本或总体成绩。耗时来自记录的 elapsed_seconds；token 是提供方报告的实际耗用，不是预算预留。全部 12 次调用的费用字段均为 amount=null、currency=null，原因是没有核验后的价格配置，因此不能将其写成零费用，也不能用未经核验的单价估算金额。

| 题号 | 组 | 官方 binary | 报告状态 / 预测 | 模型请求 | 工具调用 | 实际 token | 秒 |
|---:|---|---|---|---:|---:|---:|---:|
| 3 | G0 | 正确 | completed / entailed | 3 | 2 | 7,921 | 4.046 |
| 3 | G1 | 不正确 | completed / insufficient_evidence | 3 | 3 | 10,115 | 6.250 |
| 3 | G2 | 正确，解释有待审问题 | completed / entailed | 3 | 2 | 9,697 | 12.313 |
| 7 | G0 | 不正确 | completed / entailed，解释为 refuted | 3 | 3 | 7,620 | 5.047 |
| 7 | G1 | 正确 | completed / refuted | 3 | 3 | 8,676 | 3.969 |
| 7 | G2 | 正确 | completed / refuted | 3 | 3 | 9,333 | 4.375 |
| 2 | G0 | 正确 | completed / entailed | 3 | 2 | 8,227 | 6.687 |
| 2 | G1 | 正确 | completed / entailed | 3 | 3 | 10,784 | 7.625 |
| 2 | G2 | 不正确 | budget_exhausted / 无报告 | 2 | 2 | 6,806 | 4.062 |
| 10 | G0 | 正确 | completed / entailed | 3 | 2 | 7,844 | 5.688 |
| 10 | G1 | 正确 | completed / entailed | 3 | 2 | 9,694 | 5.578 |
| 10 | G2 | 不正确 | completed / insufficient_evidence | 3 | 2 | 9,912 | 6.062 |

可观察方法内容的哈希为：G1 的 C1 原始反思包 `8fa227a51cdba94054754f6fbd4c417250df4240a99a83e1b6eee8f86caae4bc`；第 3、7 题 G2 的 C1 结构化包 `48a27760cff28837c6f2074111c403969b914acc233c27e0a4342b7b4743508f`；第 2、10 题 G2 的 C2 结构化包 `e53662a634b8ef14cb122822b8e04a443c02d58ec6b05ed0c6e1108bd386a696`。对应 event 5/6 都在每题本地记录内，可独立重查。

## 后续审阅与结论的界限

这四道题分别显示范围传递、输出一致性、时间格式和预算、复合值与任务范围的问题。它们是对当前冻结执行的诊断材料，不是本轮测试期间改规则、改工具、改卡或挑选重跑题目的理由。工程改进应在下一版本进入新的开发验证，再冻结新实验。

独立审阅应逐题核查：第 3 题 G2 的行 12 排除原因；第 7 题 G0 的标签与解释冲突；第 2 题的 better 时间语义和未成功工具计算的报告依据；第 10 题给定表范围、双方比分含义、文本筛选能支持到哪里，以及拒答是否符合任务。机械结构错误可以用 operation+明确 error code、跨不同原表任务统计；同题重试不是新样本，语义重复错误仍 pending。

完整固定分母、G1 对 G2 的主比较、G2 对 A_NOSELECT/B_NOVAL 的实际内容干预检查、配对区间与小样本检验现已进入上述正式分析。独立报告语义复核仍待完成。这些资料应共同解释机制效果：不能因第 7 题的改善忽略第 2、10 题的退化，也不能因第 3 题 G2 标签正确就忽略解释错误。本文不从个别案例得出因果结论，不替原始记录改分，不将删除或排除预算失败后的剩余题正确率当作全量任务正确率。