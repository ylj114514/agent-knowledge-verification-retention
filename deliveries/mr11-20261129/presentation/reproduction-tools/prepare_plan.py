from pathlib import Path
import re

B = Path(__file__).parent
P = B / 'recent_progress_20261129'
OLD = B.parent / 'presentation-20261128/recent_progress_20261128'
old = (OLD / 'design_spec.md').read_text(encoding='utf-8')
header = old.split('## VII.')[0] if '## VII.' in old else old.split('## VIII.')[0]
header = header.replace('2026-11-28', '2026-11-29').replace('| Page Count | 22 |', '| Page Count | 24 |').replace('采用22页', '采用24页')
header = header.replace('11/19—26历史3轮48次真实形成请求', '历史形成实验')
header += '''## VII. Visualization Reference List

所有数据比较以项目自定义原生语义表展示，数值、分母、未评分与费用分别保留。没有将跨天版本串成因果趋势线。

## VIII. Image Resource List
| Filename | Dimensions | Ratio | Purpose | Type | Image pattern | Crop Policy | Acquire Via | Status | Reference | text_policy | page_role |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| home.png | 1536 × 1080 | 1.422 | 真实知识库工作台 | Screenshot | 完整窗口与右侧功能说明 | no-crop | user | Existing | D:/大四上实验课/artifacts/frontend_refresh/ui-v1-20261117/screenshots/01-home.png | preserve | evidence |
| retrieval.png | 1536 × 1080 | 1.422 | 真实检索与原文 | Screenshot | 完整窗口与右侧引用解释 | no-crop | user | Existing | D:/大四上实验课/artifacts/frontend_refresh/ui-v1-20261117/screenshots/03-retrieval.png | preserve | evidence |
| retention.png | 1536 × 1080 | 1.422 | 真实管理页面 | Screenshot | 完整窗口与生命周期说明 | no-crop | user | Existing | D:/大四上实验课/artifacts/frontend_refresh/ui-v1-20261117/screenshots/04-retention.png | preserve | evidence |
| revision-result.png | 1440 × 1100 | 1.309 | 最近真实结果回放 | Screenshot | 大图与回放边界说明 | no-crop | user | Existing | D:/大四上实验课/artifacts/memory_research/mr-v11/20261128-source-revision-v1/ui-capture/CRITIQUE-summary.png | preserve | evidence |

## IX. Content Outline

### Part 1: 已有成品、机制与可核研究

'''
old_blocks = {int(m.group(1)): m.group(0) for m in re.finditer(r'#### Slide (\d+) -.*?(?=\n#### Slide |\n## X\.|\Z)', old, re.S)}
mapping = {**{i:i for i in range(1,10)},12:13,13:17,14:18,15:19,22:20,24:22}
new = {
10: ('近期每一轮都由真实失败引出', '知道各轮解决不同层的问题', '条件表达、来源定位、结构、语义冲突依次暴露', '不能把不同天的成绩相减当机制增益', '11/19条件写出来；11/25一条规则一项操作；11/26改用原文ID；11/27修共同结构；11/28批评后修订；11/29针对未知项与已知规则冲突。原轮次和失败不覆盖。'),
11: ('历史对照：工程更易检查，语义未必更可靠', '知道正向字段变化不等于任务收益', '11/19与11/25各自成对比较，不跨轮合并分母', '两轮各有改善也有代价', '11/19条件非空0/4对4/4、来源绑定均4/4、窄范围语义支持均2/4、token8144对8522；11/25完整绑定2/10对5/10、原文支持52/54对49/54、token26580对29004。来源2份和5份分别报告，未测Agent准确率。'),
16: ('今天追查：为什么“未知”也会写错', '知道辅助说明本身也是待核说法', '当前规则与未知事项互相否定，同时原文规定范围', '不能只检查主体规则，忽略尾部解释', '昨日r1-t000091-CRITIQUE规则限定hashtag问题，not_established[5]却把该范围写成未知；r2-t000062-CRITIQUE将数值多解通用规则收缩成mode特例。均为真实归档。原文引用位置和语义支持分开核查。'),
17: ('把跨字段核查接到原应用的候选流程', '知道本轮工程落点及状态边界', '既有候选内容与原文共同生成逐项检查，版本回执供修订与审核查看', '新增核查只能提出问题，不能自行发布', '本页采用实际落盘代码与检查结果；方案检查body/steps/exceptions以及workflow rules/not_established/method_steps。记录字段位置、原文、候选内容哈希、问题与未核项；复用KnowledgeStore权限与草稿状态。执行状态以交付时真实记录为准，未运行不标通过。'),
18: ('11/29实验：先检查，再比较整稿与局部修订', '理解本轮公平对照的控制与固定分母', '昨日19份有效种子经共同检查后分别进入FULL和PATCH，两次重复', '共同检查输入相同，修订方式是主要区别', '预定19次共享检查，19种子×FULL/PATCH×2重复=76次修订，合计95首次请求容量；只有5份独立指南。FULL生成完整修订，PATCH只修改明确位置；标签不入模型，保留全部种子、门禁失败与未评分。最后状态按实际运行记录更新，计划不当成绩。'),
19: ('11/29真实结果：形成质量与完整执行情况', '对照真实输出、固定分母与成本', 'FULL和PATCH在相同种子、来源、检查意见上配对', '不以局部通过替代整份候选可用', '本页只采用已落盘真实逐槽汇总；没有结果时明确未运行，不填写推测分数。完整输出、格式绑定、支持、矛盾、待核、未评分分别报告，成本包括检查与修订。候选结果不是Agent准确率。'),
20: ('修好了什么，又出现了什么新问题', '理解具体变化与可归因的范围', '同一来源和重复内比较修复、保留正确、退步和未核', '最终判断同时考虑质量与代价', '使用真实原文与逐字段记录比较FULL/PATCH；报告错变对、对变错、均支持、均未支持及未评覆盖；共享检查成本与每组修订成本分开，缓存与服务故障不算机制收益。未核不计通过。'),
21: ('真实成品：可离线展示，也能回到原文', '知道成品页面展示实际记录', '原应用回放连接实验条件、候选、证据和核查', '截图是保存结果回放，不是新的模型调用', '优先采用今天实际原应用截图；若未生成新截图则展示11/28真实归档并保留日期。主数据由PPT原生表展示，截图的宽表仅为界面证据。状态、版本与来源均可检查。'),
23: ('课堂展示怎么核对每一句成果', '知道如何复查而不要求现场运行', 'PPT结论连接协议、逐槽记录、原文与代码版本', '展示材料具有清楚的证据入口', '架构图说明已有模块；原生数据表对应comparison.public.json；案例对应semantic-review与source-audit；原应用截图标明日期与回放；代码/提示词/来源/评分版本与失败记录保留。独立人工审核、草稿发布、任务准确率分别说明。')
}
parts=[]
for i in range(1,25):
    if i in mapping:
        block=old_blocks[mapping[i]]
        block=re.sub(r'#### Slide \d+ -',f'#### Slide {i:02} -',block,1)
        if i==1: block=block.replace('截至2026-11-27','截至2026-11-29').replace('截至2026-11-28','截至2026-11-29')
        if i==2: block=block.replace('11/27与11/28另以独立版本展示','11/27—29另以独立版本展示')
        parts.append(block.strip())
    else:
        title,move,rel,msg,content=new[i]
        block=f'#### Slide {i:02} - {title}\n\n- **Audience move**: {move}\n- **Relationships**: {rel}\n- **Title**: {title}\n- **Core message**: {msg}\n- **Content**: {content}\n'
        if i in (11,19,20): block+=f'- **Visualization**: p{i:02}-results 原生语义对照表\n- **Native-ready**: p{i:02}-results=yes\n'
        if i==21: block+='- **Images**: revision-result.png；完整展示并标记真实截图日期及回放性质\n'
        parts.append(block.strip())
(P/'design_spec.md').write_text(header+'\n\n'.join(parts)+'''

## X. Speaker Notes Requirements
- **Generation**: enabled
- **Filename**: match each SVG filename under notes/
- **Content**: 从开场到收尾逐页讲明图解、术语、对照设计、分母与失败；实际实验结果产生后依据最终SVG更新，禁止预填成绩。
- **Total duration**: 18—25分钟；课堂时间有限时保留成品、方法、今日对照及结论。
- **Notes style**: 中文口语化，前后连接清楚，不把草稿形成称为Agent效果。
- **Presentation purpose**: 展示已完成工程与最近机制研究，用真实数据解释改进及尚未证明的部分。
''',encoding='utf-8')
lock=(OLD/'spec_lock.md').read_text(encoding='utf-8')
lock=lock.replace('- P22: anchor','- P22: dense\n- P23: dense\n- P24: anchor')
(P/'spec_lock.md').write_text(lock,encoding='utf-8')
(P/'sources/current-brief.md').write_text('''# 2026-11-29制作边界
用户要求今天研究完成后展示成果，并将近期可展示成果制成精美PPT。沿用已授权全权设计、北邮蓝白、三名组员。采用Default Generate，新工程，不覆盖旧版本。既有SVG是源设计参考；本轮重排并以实际研究结果更新，不使用未经验证的数字。
今天研究由主代理执行，规划19共享检查+76次修订。PPT不得提前宣称完成、有效或提高Agent准确率；收尾以真实记录修订19/20页及notes。原应用的实际工程落点另按落盘代码确认。
''',encoding='utf-8')
print(P)
