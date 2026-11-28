# GCD：格式示例不等于语法约束解码

核对日期：2026-11-27。针对MR11昨日20份输出将顶层object写成普通字符串的问题，阅读结构控制方法；本轮只做论文和官方代码核对，没有训练、加载作者模型、执行作者代码或付费模型请求。

## 固定来源

- Saibo Geng、Martin Josifoski、Maxime Peyrard、Robert West，*Grammar-Constrained Decoding for Structured NLP Tasks without Finetuning*，EMNLP 2023，10932–10952，DOI 10.18653/v1/2023.emnlp-main.674。采用ACL出版PDF，文件哈希见manifest，不把arXiv不同修订混作同一文件。[官方论文](https://aclanthology.org/2023.emnlp-main.674/)
- 论文直接链接的作者仓库epfl-dlab/GCD，核对快照`d45378338131a7fc08fc06aeec5eee26238cb25d`。这是本次读取时固定的实现快照，不声称它就是2023发表当日的提交。[固定实现](https://github.com/epfl-dlab/GCD/tree/d45378338131a7fc08fc06aeec5eee26238cb25d)

## 原论文的方法

§2.1先用形式语法描述允许的输出，随后转成与模型tokenizer对应的语法。§2.2在每一步生成时，增量解析器根据“已经生成的前缀＋语法”计算下一步允许的token；解码只在这批候选里继续。它不是生成完才校验，也不是在提示里多写一个JSON例子。

§2.1的输入相关语法会随当前输入改变候选范围，例如实体消歧只允许当前提及的候选实体。§2.3把few-shot示例与这种解码限制一起用，两者是不同部件。§3比较信息抽取、实体消歧和句法树解析；§3.3明确区分结构合法的树与解析正确的树。[原文§2–3，PDF第3–5页](https://aclanthology.org/2023.emnlp-main.674.pdf)

论文§2.2需要在生成步骤控制词表概率；其中对API服务的限制是2023年的环境描述，不能外推成“2026年所有API都不支持结构化约束”。是否支持供应商侧JSON Schema或严格工具参数，需要单独核对实际接口。本轮没有接入任何这样的新能力。

## 官方实现中能具体看到什么

- `src/constrained_generation/gf_constrained.py`：为每个样本选PGF语法，去掉提示前缀，将已生成部分交给GF完成器，返回允许token的回调。[固定文件](https://github.com/epfl-dlab/GCD/blob/d45378338131a7fc08fc06aeec5eee26238cb25d/src/constrained_generation/gf_constrained.py)
- `src/constrained_generation/gf_runtime.py`：`complete`把前缀送给本地GF语法服务；`get_prefix_allowed_tokens_for_LM`把返回结果转成整数token编号。此处读到的本地服务启动代码没有执行。[固定文件](https://github.com/epfl-dlab/GCD/blob/d45378338131a7fc08fc06aeec5eee26238cb25d/src/constrained_generation/gf_runtime.py)
- `src/models/HFModelPL.py`第107–126、178–187行：从约束模块拿到`prefix_allowed_tokens_fn`，将回调传入`model.generate`。因此约束确实进入生成步骤，而不是仅在模型完成后检查文本。[实际连接点](https://github.com/epfl-dlab/GCD/blob/d45378338131a7fc08fc06aeec5eee26238cb25d/src/models/HFModelPL.py#L178)
- `docs/run_experiments.md`说明CP/IE/ED实验入口、默认少量调试样本，以及随机权重dummy模型不能产生有意义的效果分数。本轮没有执行这些脚本或使用作者成绩。[运行说明](https://github.com/epfl-dlab/GCD/blob/d45378338131a7fc08fc06aeec5eee26238cb25d/docs/run_experiments.md)

## 本项目采用与没有采用的部分

以下是依据论文和当前故障提出的项目设计判断，不是作者为本项目验证过的结论。

| 部件 | 原论文 | 本轮项目的实际边界 |
|---|---|---|
| 明确输出结构 | 写出可用于解码的形式语法 | 将object也明确为text/evidence子对象，并提供与两组相匹配的结构示例；这只是共同提示修复 |
| 生成时限制 | 每步只允许语法合法token | 未实现。不得把自然语言提示或JSON模式称为GCD |
| 随输入限制候选 | 输入相关语法 | 现有证据编号集合随来源生成，输出后严格校验；仍不是解码阶段的候选token限制 |
| 完成后检查 | 论文另有任务评分 | 继续保留现有格式、来源版本、权限和原文位置检查；不自动补引文把失败改成通过 |
| 内容是否正确 | 在具体任务上另评估 | 原文语义、条件保留、内部矛盾独立核查；格式合法不自动通过 |

因此，本轮准确名称是“共同结构提示澄清后的形成对照”；GCD提供方法区分及下一步候选依据。本轮没有复现GCD解码器，没有调用作者GF运行时，没有新增模型训练，也没有运行论文的SynthIE、实体消歧或Penn Treebank评分协议。

## 本轮怎样使用这个判断

先保持原模型、材料、取证工具、预算及两组引用方式不变，只把共同结构约定说清楚。先用昨日错误格式确认检查器仍会拒绝，然后用固定公开开发资料跑真实形成请求。格式通过率与语义支持分别统计，不能用前者代替后者；若仅提示例子仍不稳定，再另立方案核对严格结构化输出能力。

后续若实现真正语法约束，还需验证结束条件、截断、空候选、tokenizer和模式覆盖，而不能认为语法机制会自动保证原文事实、引用支持或条件一致性。把语义不确定项保留为待核，是项目自己的验收要求。

## 阅读与保存范围

已阅读论文§2.1–2.3、§3.1–3.4、图1–2说明，以及上述官方实现；未精读全部附录。只下载出版PDF与8份小型官方代码/说明文件，记录URL、日期、字节数和SHA-256。下载过一个错误的docs/experiments.md路径，未得到文件；查询官方树后改取docs/run_experiments.md，失败尝试在manifest中保留。未下载模型、训练或评测数据；分享材料只使用本笔记和清单，不重新分发PDF或作者源码全文。
