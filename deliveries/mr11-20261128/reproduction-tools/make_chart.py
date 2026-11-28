"""Render the frozen, observed diagnostic results; do not infer agent accuracy."""
from pathlib import Path
import json
import hashlib
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties

OUT=Path('D:/大四上实验课/artifacts/memory_research/mr-v11/20261128-source-revision-v1')
p=OUT/'comparison.public.json'
d=json.loads(p.read_text(encoding='utf-8'))
font=FontProperties(fname='C:/Windows/Fonts/msyh.ttc')
plt.rcParams.update({'font.family':font.get_name(),'font.size':12,'axes.spines.top':False,'axes.spines.right':False,'svg.fonttype':'none'})
fig=plt.figure(figsize=(15,8.4),facecolor='#F4F7FB')
gs=fig.add_gridspec(2,2,height_ratios=[1.05,1],left=.14,right=.97,top=.80,bottom=.15,hspace=.60,wspace=.27)
fig.text(.06,.93,'经验修订策略：局部修复存在，整体优势未建立',fontsize=23,weight='bold',color='#123A66')
fig.text(.06,.87,'2026-11-28  |  5份固定公开指南 × 2次重复  |  同预算双步骤对照  |  非Agent任务准确率',fontsize=13,color='#43546C')
names=['直接连续修订','先批评再修订'];keys=['DIRECT','CRITIQUE'];colors=['#1D6DA5','#159C94']
ax=fig.add_subplot(gs[0,:]);left=[0,0]
for status,label,color in [('supported','原文支持','#1D6DA5'),('uncertain','不确定','#E7AE4F'),('contradicted','矛盾','#CD5C5C'),('not_scored','未评分','#BAC4D1')]:
    vals=[d['groups'][g]['semantic_statuses'].get(status,0) for g in keys]
    ax.barh(names,vals,left=left,label=label,color=color,height=.48)
    for i,v in enumerate(vals):
        if v:ax.text(left[i]+v/2,i,str(v),ha='center',va='center',weight='bold',color='white' if status in ('supported','contradicted') else '#24364B')
    left=[a+b for a,b in zip(left,vals)]
ax.set_xlim(0,54);ax.invert_yaxis();ax.set_xticks([0,9,18,27,36,45,54]);ax.set_xlabel('每组固定54条检查项；失败与未评分保留分母')
ax.legend(loc='upper left',bbox_to_anchor=(0,1.24),ncol=4,frameon=False)
ax.spines[['left','bottom']].set_visible(False);ax.tick_params(axis='both',length=0)
ax=fig.add_subplot(gs[1,0]);vals=[d['groups'][g]['estimated_known_cost_cny'] for g in keys]
ax.bar(names,vals,color=colors,width=.5);ax.set_ylim(0,.18);ax.set_ylabel('usage费用估算（元）')
for i,v in enumerate(vals):ax.text(i,v+.005,f'¥{v:.4f}',ha='center',weight='bold',fontsize=15)
ax.set_title('批评组少1次请求，估算费用仍高8.9%',loc='left',fontsize=13,pad=12)
ax=fig.add_subplot(gs[1,1]);ax.axis('off')
rows=[['最终草稿','10 / 10','9 / 10'],['整份无需再修订','0 / 10','0 / 10'],['实际模型请求','20','19'],['总token','152,496','139,930']]
t=ax.table(cellText=rows,colLabels=['观察项','DIRECT','CRITIQUE'],loc='center',cellLoc='center',colWidths=[.48,.26,.26]);t.auto_set_font_size(False);t.set_fontsize(12);t.scale(1,1.8)
for (r,c),cell in t.get_celld().items():
    cell.set_edgecolor('#DCE4EF');cell.set_linewidth(.5)
    cell.set_facecolor('#173D66' if r==0 else ('#FFFFFF' if r%2 else '#EAF0F7'))
    cell.get_text().set_color('white' if r==0 else '#24364B')
    if r==0:cell.get_text().set_weight('bold')
fig.text(.06,.072,'批评组1次因超出8条问题上限而终止：不是接口故障；少用token不能直接解释为更高效率。',fontsize=11,color='#43546C')
fig.text(.06,.038,'自定清单＋助手逐原文核查；19份可读候选仍需修订。仅5个独立来源，未发布知识，未测跨任务收益。',fontsize=11,color='#43546C')
for suffix in ('png','svg'):
    target=OUT/f'comparison-v2.{suffix}'
    if target.exists():raise FileExistsError(target)
    fig.savefig(target,dpi=170,facecolor=fig.get_facecolor())
receipt={'source':'comparison.public.json','sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'values_read_from_source':True,'task_accuracy_chart':False,'review':'assistant_visual_check_pending'}
(OUT/'chart-v2-provenance.public.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8')
print('Rendered comparison-v2.png and comparison-v2.svg from frozen comparison.public.json')
