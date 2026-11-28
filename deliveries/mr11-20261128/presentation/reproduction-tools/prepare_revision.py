from pathlib import Path
import shutil, re, json

B=Path(r'C:\Users\52697\Documents\Codex\2026-09-22\new-chat\presentation-20261128')
P=B/'recent_progress_20261128'
OLD=Path(r'D:\大四上实验课\artifacts\presentation\recent-progress-20261127\recent_progress_20261127')
for f in (OLD/'sources').iterdir():
 if f.is_file():shutil.copy2(f,P/'sources'/f.name)
for f in (OLD/'images').iterdir():
 if f.is_file():shutil.copy2(f,P/'images'/f.name)
for name in ('results-20261128.md','papers-20261128.md'):
 src=Path(r'D:\大四上实验课\docs\memory-research-mr11')/name
 if src.exists():shutil.copy2(src,P/'sources'/name)
shutil.copy2(Path(r'D:\大四上实验课\artifacts\memory_research\mr-v11\20261128-source-revision-v1\comparison.public.json'),P/'sources/comparison-20261128.public.json')
shutil.copy2(OLD/'notes/total.md',P/'sources/previous-notes.md')
shutil.copytree(OLD/'svg_output',P/'sources/previous-svg')

spec=(OLD/'design_spec.md').read_text(encoding='utf-8')
spec=spec.replace('近期成果展示 2026-11-27','近期成果展示 2026-11-28').replace('| Page Count | 20 |','| Page Count | 22 |').replace('| Created Date | 2026-11-27 |','| Created Date | 2026-11-28 |')
spec=spec.replace('采用20页','采用22页').replace('近期3轮48次真实形成请求','11/19—26历史3轮48次真实形成请求').replace('今日另起新版本','11/27与11/28另以独立版本展示')
spec=spec.replace('今天的改动：先修共同结构，再谈机制收益','11/27共同修复：先修结构，再谈收益').replace('今天的真实结果：结构恢复，语义仍有缺口','11/27回归：结构恢复，语义仍有缺口')
spec=re.sub(r'#### Slide (18|19|20) -',lambda m:f'#### Slide {int(m.group(1))+2:02} -',spec)
insert='''#### Slide 18 - 11/28：先提具体问题，再修订经验草稿

- **Audience move**: 理解同预算双步骤策略差别和论文适配范围
- **Relationships**: 同一原文和固定种子分别进入DIRECT两次修订、CRITIQUE批评后修订，最后相同门禁核查
- **Title**: 11/28：先提具体问题，再修订经验草稿
- **Core message**: 两组从同一个昨天草稿开始，只比较预定最终稿；批评不是审核
- **Content**: 5份原文与昨日r1 REF种子；DIRECT修订→再修订，CRITIQUE带证据批评→修订；每槽最多2请求，模型与第二步公共提示一致；标签和昨日核查不进入模型；借鉴Self-Refine 2303.17651v2，作者commit9a206d41e5d2d0c241bb441f41eeadb945afaa55；来源约束单轮适配，不是作者七任务复现、新算法或Agent收益实验

#### Slide 19 - 11/28结果：局部改善，没有整体净收益证据

- **Audience move**: 看见真正的配对结果、退步、成本和固定分母
- **Relationships**: DIRECT与CRITIQUE共用固定来源；不同成本、门禁与语义观察分别报告
- **Title**: 11/28结果：局部改善，没有整体净收益证据
- **Core message**: 19份最终候选仍需修订，另1未核；批评组成本更高且出现新矛盾
- **Content**: DIRECT/CRITIQUE最终输出绑定10/10对9/10，原文清单42/54对41/54，待核/矛盾12/0对4/2；CRITIQUE7项未评分源于issues9超上限8非网络错误；20对19实际请求，152496对139930token，费用0.12518172对0.13632164元约增8.9%，非账单；39请求均返回0重试；5独立来源；19份needs_revision、1未核；t62第二重复局部3/7→6/7同时引入矛盾，不推广为有效；token组工作量不齐不能说省token
- **Visualization**: p19-results 同日双步骤策略原生对照表，所有失败留在固定分母
- **Native-ready**: p19-results=yes

'''
spec=spec.replace('#### Slide 20 -',insert+'#### Slide 20 -',1)
spec+='\nRevision contract 2026-11-28: Default Generate delivered-project revision copied into a new workspace; prior SVG source and historical outcomes remain immutable. User delegated the full visual design.22 pages, blue-white, editable tables, notes enabled; no audio or custom motion. Historical UI photos11/17, result screenshot currently11/27 until new verified screenshot arrives.\n'
(P/'design_spec.md').write_text(spec,encoding='utf-8')
lock=(OLD/'spec_lock.md').read_text(encoding='utf-8').replace('- P20: anchor','- P20: dense\n- P21: dense\n- P22: anchor')
(P/'spec_lock.md').write_text(lock,encoding='utf-8')
print(P)
