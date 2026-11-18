# MR10 论文对应与适配边界

2026-11-18。本轮深化已读文献，不把 LongMemEval / LongMemEval-V2 重复计为新论文。研究问题是：在同一有限证据包中，保留完整来源里的细小文本片段，能否减少有用流程信息被长窗口前缀挤掉的情况。论文提供设计依据；本项目效果须由本轮实际结果判断。

| 固定来源 | 本轮阅读与可核位置 | 采用内容 |
| --- | --- | --- |
| [LongMemEval-V2，2605.12493v1，2026-05-12](https://arxiv.org/html/2605.12493v1#S3) | §3.3 的 context gathering；§3.4 的 oracle slices；§4.1 的 raw state pool；作者代码 `2cc8c540bdb87fe6761629b585e727e1c4704520` | 从原轨迹取证据，交给固定读者；候选保留轨迹与状态位置，便于回查。 |
| [LongMemEval，2410.10813v2，2025-03-04](https://arxiv.org/html/2410.10813v2#S4.SS2) | CP1 Value 与 §5.2；作者代码 `9e0b455f4ef0e2ab8f2e582289761153549043fc` | 把长记录拆成较小的可检索原文单元；不以生成摘要替换原文。 |

**原方法怎样支持这次设计。** V2 的 raw state pool 以某个状态为中心保留邻近观察及动作；官方默认半径为 1，即边界允许时取前一、当前、后一状态。固定源码 [L60](https://github.com/xiaowu0162/LongMemEval-V2/blob/2cc8c540bdb87fe6761629b585e727e1c4704520/memory_modules/agentrunbook_r.py#L60) 定义半径，[L2519–2540](https://github.com/xiaowu0162/LongMemEval-V2/blob/2cc8c540bdb87fe6761629b585e727e1c4704520/memory_modules/agentrunbook_r.py#L2519) 保存轨迹 ID、中心状态及窗口状态下标；[L469–480](https://github.com/xiaowu0162/LongMemEval-V2/blob/2cc8c540bdb87fe6761629b585e727e1c4704520/memory_modules/agentrunbook_r.py#L469) 拼接带状态号的原文，[L1830 起](https://github.com/xiaowu0162/LongMemEval-V2/blob/2cc8c540bdb87fe6761629b585e727e1c4704520/memory_modules/agentrunbook_r.py#L1830) 回到保存的轨迹渲染命中内容。因此，可读片段与原始位置应一起保留，不能把检索键本身当事实依据。半径一并不保证覆盖完整流程；论文的 oracle slices 使用已知证据位置，不能作为普通检索可达到的效果。

LongMemEval 的 CP1 明确区分整会话、分轮原文与摘要/事实。§5.2 观察到拆分效果随读者变化，摘要替换也可能因细节丢失而退步。固定源码 [run_generation.py L119–139](https://github.com/xiaowu0162/LongMemEval/blob/9e0b455f4ef0e2ab8f2e582289761153549043fc/src/generation/run_generation.py#L119) 将命中的 turn 展开到相邻一轮，并保留原内容。这支持检验较小原文单元，不保证任意切片长度或 BM25 都有效。

**从已有失败到本轮唯一策略变化。** MR9 的 [结果记录](../memory-research-mr9/results.md) 显示，动作融合包中历史对外回复大量占位，两个已检查的退步案例缺少相关流程指南；这只是失败观察，不是已证明的原因。本轮保持既有 32 道 enterprise 开发流程题、同一 100 段历史、同一读者及 24,000 字节证据包上限。基线复用每窗 6,000 字节的前缀窗口；候选从同一完整源文本细分并用 BM25 排序，增加必要的原文位置字段。两组共同隔离已识别的 3 条含思考标记动作；答案、题型与评分字段仅由运行后评估器使用。计划每组每题重复 2 次，共 128 个读者槽位；计划数不是已完成数。

这里检验的是“完整来源细分检索”策略整体：相对前缀窗，它同时改变可检索内容覆盖与候选粒度，不能把结果单独归因为切片更细。长流程跨片段、必要上下文被分开、较多近似片段占位均可能导致退步，应随逐题差异保留。

**没有复现的部分。** 本轮不实现 V2 的多池控制器、事件/流程笔记生成、稠密嵌入、图像阅读或 Codex 沙盒。ExpeL 的示范选择与 LongMemEval 的 CoN 阅读笔记已核查但只留候选，不混入此次干预。具体地，[ExpeL 固定实现](https://github.com/LeapLabTHU/ExpeL/blob/e41ec9a24823e7b560c561ab191441b56d9bcefc/agent/expel.py#L507) 的环境过滤、按任务去重不等于语义适用性证明；[LongMemEval 的可选 CoN L193–222](https://github.com/xiaowu0162/LongMemEval/blob/9e0b455f4ef0e2ab8f2e582289761153549043fc/src/generation/run_generation.py#L193) 逐块另调用模型，不能当作免费的装包步骤。

本轮属于 **restricted text context gathering**，是既有开发题上的受限文本对照，不是新留出测试、官方完整基准成绩或真实网页任务成功率。官方公开数据未提供答案轨迹/状态标签，不能据命中某段历史宣称官方证据召回提升；只报告后评分答案结果、实际输入及可回查位置。[固定发布说明](https://huggingface.co/datasets/xiaowu0162/longmemeval-v2/blob/f152293e235517d504809563c833d7190b8c713b/README.md)
