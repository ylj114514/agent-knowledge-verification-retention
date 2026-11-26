# ALCE：证据编号和精确原文回填的适配边界

核对日期：2026-11-26。已读项目 AGENTS.md 与 mr5 的 paper-adaptation.md、acceptance.md。本项目早已登记 ALCE；本轮是针对引用抄写失败重新核对既有方法，不是发现一篇新论文，也不是完整复现。

## 固定来源与已读位置

论文为 Enabling Large Language Models to Generate Text with Citations，arXiv **2305.14627v2**，2023-10-31。本轮读取 §3.1–3.4 和 §4.1–4.3；原始 HTML、PDF 已下载到 official，保留原始字节和只读属性。[固定版本原文](https://arxiv.org/html/2305.14627v2)

作者仓库固定 **246c476a4edfc564266b7346b6e29ef4861ae937**，提交时间 2024-10-09T11:36:02Z，message 为 Update README.md。复用 mr5 的提交版本，本轮通过 GitHub 官方接口重新确认；并非声称它是今日最新版本。代码、提交回执、许可和提示模板均只读保存，逐文件哈希见 manifest.json。[固定提交](https://github.com/princeton-nlp/ALCE/commit/246c476a4edfc564266b7346b6e29ef4861ae937)

## 论文实际做什么

§3 把答案内容正确、语言质量、引用支持分开。citation recall 逐句检查：有引用且所引材料合在一起支持该句才通过。precision 在联合支持成立时检查每条引用是否有贡献；允许多条各自充分支持的引用，并不强求最小集合。这里的支持来自 NLI 模型判断，不是字符匹配。[§3](https://arxiv.org/html/2305.14627v2#S3)

§4 比较给定编号文档后生成、压缩材料、按编号查看全文、边生成边检索及后处理。编号只是让输出指回材料；论文还单独评估语义。Rerank 和 PostCite 不是本轮拟做的“把已选编号还原成原始文本”。[§4](https://arxiv.org/html/2305.14627v2#S4)

## 官方代码核查

- utils.py 第42–52行：make_doc_prompt把索引加1，填入文档编号、标题、原文；第82–95行区分示例答案与test输入，测试模式不填答案。[代码](https://github.com/princeton-nlp/ALCE/blob/246c476a4edfc564266b7346b6e29ef4861ae937/utils.py#L42)
- run.py 第356–365行：Interact接受文档编号，检查索引范围，然后由程序取对应文档全文，记录doc_history。这里是模型选文档、程序取正文；不是要求模型逐字重抄全文。[代码](https://github.com/princeton-nlp/ALCE/blob/246c476a4edfc564266b7346b6e29ef4861ae937/run.py#L356)
- prompts/asqa_default.json：doc_prompt给每份材料编号；生成指令要求逐句引用。这里只核对模板字段，没有将其中演示题或答案用于项目实验。[模板](https://github.com/princeton-nlp/ALCE/blob/246c476a4edfc564266b7346b6e29ef4861ae937/prompts/asqa_default.json)
- eval.py 第359–376行：解析引用编号，取docs的真实材料，再调用NLI；第390–428行算引用贡献和每个回答的比例，最后对回答平均。不是把全局引用数直接相除。模型配置为google/t5_xxl_true_nli_mixture；本轮只读，未加载或运行。[评估代码](https://github.com/princeton-nlp/ALCE/blob/246c476a4edfc564266b7346b6e29ef4861ae937/eval.py#L359)

## 本轮借鉴什么，自己增加什么

拟将已登记原文单元预先分配证据ID；模型生成条件和操作时只选择ID，程序按冻结映射回填精确原文、源版本、字段和位置。模型不负责重抄引号、换行或特殊字符。这延续项目mr5的短引用映射，本轮用于规则形成阶段；是否改善须看同源同预算对照。

封闭ID集合、当前任务与读取权限、来源哈希、字符位置、禁止未知ID模糊兜底、逐条保留模型原始选择和回填结果，是本项目的工程约束，不是ALCE原论文提供的同名算法。复制其宽松正则解析器不等于做好这些校验；本项目应明确拒绝零编号、越界、未登记、版本不符和不可读来源。

## 定位、语义、效果分别记录

1. 定位正确：该ID确实对应已登记、可读、未改变的原文。程序可确定性检查。
2. 语义支持：这段原文是否支持模型写出的条件、对象和操作；模型选错ID或漏选关键节点，精确回填仍会失败。NLI只提供有误差的支持判断，不能取代位置/权限检查；位置检查也不能代替NLI或助手的语义核对。
3. 覆盖完整：原文其他条件、例外和未明确情形是否被保留。这不能仅由单条引用支持证明。
4. 任务效果：新会话是否正确采用，正确率、时间、token是否改变，另用固定公开任务对照。

例如highest独立于相邻StaticText节点：程序能精确回填所选节点，但若模型没选highest，它不会自动补出证据。应保存漏选而非暗中扩大引用到支持结论的片段。

本轮不运行ALCE三套问答基准、不运行TRUE/AutoAIS或MAUVE、不用其作者成绩、不把定位成功率命名为citation recall/precision。模型请求为0，外部代码执行为0；该阅读产物不说明新机制已经提高正确率。
