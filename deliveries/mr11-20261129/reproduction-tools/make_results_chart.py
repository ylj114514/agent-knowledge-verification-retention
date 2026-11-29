from pathlib import Path
import os,json,hashlib

ROOT=Path(__file__).parent
CHARTS=ROOT/'charts'
CHARTS.mkdir(exist_ok=True)
os.environ['MPLCONFIGDIR']=str(CHARTS/'mpl-cache')
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import FancyBboxPatch, Rectangle

font_path='C:/Windows/Fonts/msyh.ttc'
font_manager.fontManager.addfont(font_path)
plt.rcParams.update({'font.family':font_manager.FontProperties(fname=font_path).get_name(),
                     'axes.unicode_minus':False,'svg.fonttype':'path','figure.dpi':180})
cost_path=Path('D:/大四上实验课/artifacts/memory_research/mr-v11/20261129-bounded-unknown-v1/formation.public.cost.json')
cost=json.loads(cost_path.read_text(encoding='utf-8'))
summary_path=ROOT/'evaluator-results/unknown-summary.public.json'
summary=json.loads(summary_path.read_text(encoding='utf-8'))
full=cost['per_bucket']['FULL']['cost']['known_part_normalized_peak_cny']
patch=cost['per_bucket']['PATCH']['cost']['known_part_normalized_peak_cny']
shared=cost['per_bucket']['SHARED_CHECK']['cost']['known_part_normalized_peak_cny']
total=cost['cost']['known_part_normalized_peak_cny']
saving=(1-patch/full)*100
assert abs(total-(full+patch+shared))<1e-9
assert summary['groups']['FULL']['contradictions']['strict_supported_repairs']==0
assert summary['groups']['PATCH']['contradictions']['strict_supported_repairs']==0
blue='#184F8A'; navy='#123457'; teal='#168A91'; ink='#17324D'; muted='#63758A'; bg='#F3F7FC'; orange='#C56D2C'
fig=plt.figure(figsize=(16,9),facecolor=bg)
ax=fig.add_axes([0,0,1,1]); ax.set_xlim(0,1);ax.set_ylim(0,1);ax.axis('off')
def text(x,y,s,size=14,color=ink,weight='normal',ha='left',va='center'):
    ax.text(x,y,s,fontsize=size,color=color,fontweight=weight,ha=ha,va=va,linespacing=1.5)
def box(x,y,w,h,fill='white',edge='#DCE5EF',radius=.015):
    ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle=f'round,pad=0,rounding_size={radius}',facecolor=fill,edgecolor=edge,linewidth=1))
text(.045,.944,'知识库构建与知识沉淀机制研究  ·  MR11',12,blue,'bold')
text(.955,.944,'2026.11.29  /  真实开发回归',11,muted,ha='right')
text(.045,.875,'修订输出更省，已知错误仍未修好',28,navy,'bold')
text(.045,.825,'同一原文与共同检查反馈：FULL 重写整份草稿；PATCH 仅修改“尚未明确”的内容',13,muted)

box(.045,.235,.445,.535);box(.515,.235,.44,.535)
text(.070,.727,'01  修订阶段估计费用',17,navy,'bold')
text(.070,.686,'38 次实际修订 / 组，共检成本另外列出',11,muted)
maxbar=.30
for y,name,value,col in [(.548,'FULL  整份重写',full,blue),(.385,'PATCH  仅改未知项',patch,teal)]:
    text(.070,y+.083,name,13,ink,'bold')
    text(.465,y+.083,f'¥{value:.7f}',13,col,'bold',ha='right')
    ax.add_patch(Rectangle((.070,y),.395,.055,facecolor='#ECF1F7',edgecolor='none'))
    ax.add_patch(Rectangle((.070,y),.395*value/maxbar,.055,facecolor=col,edgecolor='none'))
text(.070,.292,f'修订费用降低 {saving:.1f}%',21,teal,'bold')
text(.465,.292,'仅比较本轮观察值',10,muted,ha='right')

text(.540,.727,'02  语义修复没有同步改善',17,navy,'bold')
text(.771,.662,'FULL',13,blue,'bold',ha='center')
text(.899,.662,'PATCH',13,teal,'bold',ha='center')
ax.plot([.540,.930],[.632,.632],color='#DCE5EF',lw=1)
text(.540,.565,'原有明确矛盾\n得到完整修复',13,ink)
text(.771,.565,'0 / 18',24,blue,'bold',ha='center')
text(.899,.565,'0 / 18',24,teal,'bold',ha='center')
ax.plot([.540,.930],[.492,.492],color='#E8EDF4',lw=1)
text(.540,.429,'原歧义被改写成\n新的明确错误',13,ink)
text(.771,.429,'0',24,blue,'bold',ha='center')
text(.899,.429,'2',24,orange,'bold',ha='center')
ax.plot([.540,.930],[.356,.356],color='#E8EDF4',lw=1)
text(.540,.315,'原合理未知保留：两组均为 172 / 172',12,navy,'bold')
text(.540,.272,'PATCH 另有 1 条缩限后仍待定，未计为完整修复',10,muted)

box(.045,.126,.91,.077,fill='#E7EFF8',edge='#E7EFF8',radius=.01)
text(.067,.166,'共同检查识别原明确错误：0 / 9',16,navy,'bold')
text(.935,.166,f'19 次共享检查 ¥{shared:.8f}',13,blue,'bold',ha='right')
text(.045,.086,'5 份完整指南  ·  19 个旧种子  ·  每组 2 次重复  ·  240 原项 / 组  ·  非 Agent 任务正确率',11,muted)
text(.045,.047,f'95 次请求 / 682,139 token；总估计费 ¥{total:.8f}（共享检查只计一次）。基于真实 usage 与本轮费率估算，非账户账单。',10,muted)

for ext in ('png','svg'):
    target=CHARTS/f'comparison-20261129-v2.{ext}'
    if target.exists():raise SystemExit('Refuse to overwrite '+str(target))
    fig.savefig(target,dpi=180,facecolor=fig.get_facecolor(),bbox_inches=None)
plt.close(fig)
manifest={'source_cost_sha256':hashlib.sha256(cost_path.read_bytes()).hexdigest(),
 'source_summary_sha256':hashlib.sha256(summary_path.read_bytes()).hexdigest(),
 'data':{'FULL_revision_estimate_cny':full,'PATCH_revision_estimate_cny':patch,'revision_reduction_percent':saving,
         'shared_check_estimate_cny':shared,'total_estimate_cny':total,'strict_repairs':{'FULL':[0,18],'PATCH':[0,18]},
         'new_contradictions':{'FULL':0,'PATCH':2},'valid_gaps_preserved':{'FULL':[172,172],'PATCH':[172,172]}},
 'font':font_path,'colors':{'blue':blue,'teal':teal,'error':orange},
 'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in CHARTS.glob('comparison-20261129-v2.*')}}
(CHARTS/'chart-data-v2.public.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(manifest,ensure_ascii=False))
