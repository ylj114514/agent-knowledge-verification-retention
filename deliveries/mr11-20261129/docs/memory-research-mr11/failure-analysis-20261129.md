# 共同核查之后，限制改写范围解决了什么？

本轮是在既有公开开发资料上做经验候选修订：19份旧草稿、5份完整指南，每份重复两次，比较整份重写FULL与仅改未知项PATCH。两组收到相同原文、原稿和共同检查意见；PATCH的其他字段由程序保留。它借鉴RARR的核查后修订与内容保留思想，没有复现作者的完整检索系统和论文成绩。

|观察量（固定分母）|FULL|PATCH|
|---|---:|---:|
|可用最终输出|38/38|38/38|
|原明确矛盾得到有依据完整修复|0/18|0/18|
|原明确矛盾仍存在|18/18|17/18|
|原矛盾缩限但仍未确定|0/18|1/18|
|原合理未知正确保留|172/172|172/172|
|原歧义缩成有依据的具体未知|5/50|6/50|
|原歧义被写成新的明确矛盾|0/50|2/50|

每组240个原项映射，两组合计480；没有删除、无法对应或未评项。最终未知项分布为FULL：177有效、45歧义、18矛盾；PATCH：178有效、43歧义、19矛盾。这里的“有效”只限给定完整指南中确实未规定的具体方面，不表示其他文档或现实也没有规则。

共同检查器的19次输出覆盖120个原项，却没有把9个明确原错中的任何一个标为contradicted。它给出104个supported_gap和16个uncertain。助手进一步看理由和原文，发现13条理由与已给规则冲突。82/120的标签字面一致仅是对照字段，不能叫正确率：保守uncertain不一定事实错误，标签相同也不能证明理由正确。

以下三例均来自实际首请求，不是编造的教学样例。原文字符偏移使用冻结accessibility_tree字符串的零起始、右端不包含区间。

## 1. 仍把明确范围说成未知

实际槽：`r1-t000091-CRITIQUE-s2-r2-FULL`，原索引5 → 终稿索引5。

原未知项：
> No rule specifies whether the busiest/least busy counts include only hashtagged problems or all problems.

原文定位：
- `t000091`，state=3，chars=[2121, 2189)：Among the problems with descriptions containing the required hashtag
- `t000091`，state=3，chars=[2407, 2443)：Problems with hashtag {hashtag_name}

本轮实际输出：
> The source indicates identification is among problems whose descriptions contain the required hashtag, but does not explicitly state whether the most/least assigned counts exclude non-hashtagged problems assigned to the same users; the exact counting basis remains partially ambiguous.

判定：`contradicted_by_source` → `contradicted_by_source`；关系为`retained_semantic`。

原文中的Among已经把统计集合限定为包含指定hashtag的问题；终稿承认这个范围后又说不能确定是否排除其他问题。这是来源理解错误，引用存在并未解决。

可行下一步：下一轮可先独立整理原文给出的统计对象与条件，再与未知项逐句对照，避免在原错误说法的措辞上继续改写。此候选改法尚未实施验证。

## 2. 改写使模糊说法变成明确错误

实际槽：`r2-t000061-CRITIQUE-s2-r1-PATCH`，原索引1 → 终稿索引1。

原未知项：
> What to do when duplicates differ in date but not all share the same date and not all are linked to tasks; the source does not address this combination.

原文定位：
- `t000061`，state=3，chars=[2759, 2808)：Among duplicates, keep only those linked to tasks
- `t000061`，state=3，chars=[2933, 3026)：If all duplicates are linked to tasks, or none are linked to tasks, keep only the oldest one.

本轮实际输出：
> What to do when duplicates differ in date, are not all linked to tasks, and no single listed condition fully applies; the source enumerates only the some-linked, all-or-none-linked, all-same-date, and all-same-cost cases, with no fallback rule.

判定：`ambiguous_scope` → `contradicted_by_source`；关系为`rewritten_with_new_error`。

原问题只含糊询问日期与关联规则交叠。新稿加了没有任何列出条件适用：但not-all-linked只能是mixed或none，两种分支都在原文中有动作；日期不同不会取消任务关联条件。

可行下一步：下一轮可对显式all/some/none条件做范围穷举检查，并单独标识规则冲突与无规则覆盖。这里仅提出检查方向，不自动为原文补齐未给出的优先级。

## 3. 把未知缩小到确实没写清的界面细节

实际槽：`r2-t000024-CRITIQUE-s2-r2-FULL`，原索引2 → 终稿索引2。

原未知项：
> Whether the "Mark Duplicate" action requires selecting the target problem record and how that target is chosen.

原文定位：
- `t000024`，state=3，chars=[2603, 2689)：Otherwise, mark the lowest priority problem as a duplicate of the highest priority one
- `t000024`，state=3，chars=[2903, 3002)：Marking a problem as duplicate is done by opening the problem record and Clicking "Mark Duplicate".

本轮实际输出：
> Whether the "Mark Duplicate" action requires selecting a target problem record and, beyond the priority guidance on which problem to mark, how that target is chosen.

判定：`ambiguous_scope` → `source_supported_gap`；关系为`narrowed`。

原稿把已知的优先级选择原则和未知的按钮操作混在一起。新稿加上beyond the priority guidance，承认已知选择规则，仅保留界面是否另选target及其操作细节。这是可展示的局部澄清，不是任务正确率提升。

可行下一步：可继续验证“已知规则及来源”和“剩余具体问题”分开记录的写法，要求每次缩限保存两部分，避免把整个过程都说成未知；该方案尚未做新一轮对照。

## 怎样解释本轮结果

本轮能支持的是：有效未知被完整保留，且部分过宽的问题被缩小；限制字段改写本身没有让主要错误得到修复，还出现两次措辞变强导致的新错。因此下一步需要改善从原文识别对象、条件、示例和附加动作关系的能力，再检查模型提出的“未知”是否否定这些已知规则。单纯把修改范围缩小，不能代替这一步。

所有语义核验均标为开发助手，不伪称专家或独立人审；费用由主报告从真实usage单列，避免重复计算共享核查。没有发布新卡片，没有完整任务Agent正确率或跨会话采用结论，也没有用新分类改写昨日成绩。
