from pathlib import Path
import re,xml.etree.ElementTree as ET
P=Path(__file__).parent/'recent_progress_20261128'
old=(P/'sources/previous-notes.md').read_text(encoding='utf-8')
parts=re.split(r'^# \d+_.*\n',old,flags=re.M)[1:]
assert len(parts)==20
notes={}
for i,body in enumerate(parts,1):
 j=i if i<=17 else i+2
 body=body.strip().removesuffix('---').strip()
 if i==1:body=body.replace("十一月二十七日","十一月二十八日")
 if i==2:body=body.replace('今天的新版本在后面单独报告','十一月二十七日和二十八日的新版本在后面单独报告')
 if i==16:body=body.replace('今天','十一月二十七日').replace('昨天','十一月二十六日')
 if i==17:body=body.replace('今天','十一月二十七日').replace('昨天','十一月二十六日')
 if i==19:body=body.replace('十一月二十七日','十一月二十八日')
 notes[j]=body
notes[18]='在二十七日把结构问题修复以后，我们发现原文能定位了，整份候选仍然有语义问题。接下来要检验的就不是再多写一段提示，而是让修订过程有明确的问题依据。这一页借鉴Self-Refine论文的生成、反馈、修订过程。原论文通过模型自己给出反馈，再据此改写输出。我们做的是来源约束的单轮适配：模型必须依据当前原文提出具体问题，批评必须带原文编号，不能读取评估标签或昨天的助手检查。这里不声称完整复现作者七项任务，也不把这一思路说成我们首创。具体对照是，两组都从同一份原文和昨天第一次REF草稿开始。DIRECT第一步直接修订，第二步再修订；CRITIQUE第一步给出问题和依据，第二步重新核对原文并参考批评修订。两组使用同一个模型与来源，每个槽位最多两次请求，第二步公共系统提示一致。这轮是候选形成请求，不是Agent调用工具完成任务。这样我们比较的是两种同请求预算的修订策略，而不是给某一组多一次机会。只看预先指定的最终稿，不从多个中间稿里挑最好的一份。需要再强调一次，模型提出批评只代表提出建议，不等于真实核查通过，也不授予发布权限。'
notes[19]='这一页是十一月二十八日的真实结果。我们没有删除失败槽，分母保持每组十个最终槽。DIRECT十份都有最终输出且引用绑定成功；CRITIQUE是九份。少一份不是网络故障，今天三十九次实际请求全部返回，也没有重试。原因是有一个批评输出了九条问题，超过冻结上限八条，程序拒绝了它，因此没有继续第二步。相应七项语义清单保留未评分，不计通过。看原文清单，DIRECT支持四十二项，CRITIQUE支持四十一项，每组分母五十四。前者十二项待核，后者四项待核、两项明确矛盾和七项未评分。十九份有最终输出的候选，整体核查全部仍需修订，另一个槽未核。局部确实有变化：在第六十二号来源的第二次配对中，DIRECT支持三项，CRITIQUE支持六项，分母都是七项。这里是同次两组对比，不是看到成绩后继续调整得到的前后变化；但同时引入了新的矛盾，不能说完整候选已经可用了。成本也必须讲全。两阶段合计，DIRECT二十次请求、十五万二千四百九十六token，费用估算约零点一二五二元；CRITIQUE十九次请求、十三万九千九百三十token，费用估算约零点一三六三元，反而高约百分之八点九。费用按当日实际价格和usage估算，不是账户账单。CRITIQUE少运行一次第二步，所以也不能把token较低直接说成机制省成本。这批只有五份独立指南，重复和条款相关，仍然是探索性的开发回归，不是Agent任务正确率。'
notes[20]+=' 今天的双步骤实验进一步说明，把批评写得更具体并不自动保证最终经验更可靠；它仍需同时检查规则、未知项和引用上下文。'
out=[]
for f in sorted((P/'svg_output').glob('*.svg')):
 i=int(f.name[:2]);r=ET.parse(f).getroot()
 visible=[e.text for e in r.iter() if e.tag.endswith('tspan') and e.text]
 assert visible and i in notes
 out.append(f'# {f.stem}\n\n{notes[i]}\n')
(P/'notes/total.md').write_text('\n---\n\n'.join(out),encoding='utf-8')
print('wrote22notes grounded in final SVG and archived source')
