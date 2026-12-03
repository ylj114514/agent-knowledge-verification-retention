"""Correct visual overlap only; retain original v1 and unchanged experiment data."""
import json
import sys
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager

ROOT=Path('D:/大四上实验课'); OUT=ROOT/'artifacts/memory_research/mr-v11/20261203-scope-fields-v1'
sys.path.insert(0,str(ROOT/'src'))
from enterprise_agent.paper_reproduction_model import file_hash,write_new,utc_now
def read(p):return json.loads(p.read_text(encoding='utf-8'))
g=read(OUT/'comparison.public.json')['metrics']['groups'];cost=read(OUT/'formation.public.cost.json')
f=lambda x:f"{x['n']}/{x['d']}"
rows=[('整份QA得到原文支持',*[f(g[a]['qa_supported']) for a in g]),
 ('QA语义未评分',*[str(g[a]['qa_status_counts'].get('not_assessed',0)) for a in g]),
 ('完成并通过来源定位的最终稿',*[str(g[a]['final_primary_completed'])+'/10' for a in g]),
 ('原明确矛盾完整修复',*[f(g[a]['repair']) for a in g]),
 ('原合理未知保留',*[f(g[a]['valid_gaps']) for a in g]),
 ('新增明确矛盾',*[str(g[a]['new_contradictions']) for a in g]),
 ('实际请求（含诊断）',*[str(g[a]['actual_requests']) for a in g]),
 ('已知token',*[f"{g[a]['tokens']:,}" for a in g]),
 ('已知部分估费/元',*[f"≥{g[a]['cost_cny']:.6f}" for a in g])]
plt.rcParams['font.family']=font_manager.FontProperties(fname='C:/Windows/Fonts/msyh.ttc').get_name()
plt.rcParams['axes.unicode_minus']=False
fig=plt.figure(figsize=(16,9),facecolor='#F4F7FC')
fig.text(.045,.93,'已知 / 未知分栏：实际收益与失败',fontsize=26,color='#163B6D',weight='bold')
fig.text(.045,.885,'5份历史公开来源 · 35个固定问题 · 每组两次重复 · 154次真实请求',fontsize=13,color='#5C6E83')
ax=fig.add_axes([.045,.225,.58,.60]);ax.axis('off')
tbl=ax.table(cellText=rows,colLabels=['固定观察量','FREE 自由答复','FIELDS 分栏答复'],cellLoc='center',colWidths=[.52,.24,.24],bbox=[0,0,1,1])
tbl.auto_set_font_size(False);tbl.set_fontsize(12)
for (ri,co),cell in tbl.get_celld().items():
 cell.set_edgecolor('#FFFFFF');cell.set_linewidth(2)
 cell.set_facecolor('#173F73' if ri==0 else '#E7EDF6' if ri%2==1 else '#FFFFFF')
 cell.get_text().set_color('white' if ri==0 else '#263B52')
 if ri==0:cell.get_text().set_weight('bold')
ax2=fig.add_axes([.68,.49,.27,.30]);ax2.set_facecolor('#F4F7FC')
values=[g[x]['qa_supported']['n']/70*100 for x in ('FREE','FIELDS')]
bars=ax2.bar(['FREE','FIELDS'],values,width=.48,color=['#176BB0','#EC9145']);ax2.set_ylim(0,100)
ax2.set_ylabel('整份QA来源支持 / 固定70份 (%)',fontsize=10);ax2.spines[['top','right']].set_visible(False)
for bar,val,arm in zip(bars,values,('FREE','FIELDS')):ax2.text(bar.get_x()+bar.get_width()/2,val+3,f"{val:.1f}%\n{g[arm]['qa_supported']['n']}/70",ha='center',fontsize=12)
fig.text(.68,.405,'本版不替换默认方案',fontsize=18,color='#A6531D',weight='bold',va='top')
fig.text(.68,.35,'格式约束拒绝 ≠ 语义错误\n接口失败 ≠ 机制退步\n少产出导致少花费 ≠ 效率提升',fontsize=13,linespacing=1.8,color='#334D68',va='top')
fig.text(.045,.13,'实际结论：分栏使检查对象更清楚，但当前实现未解决范围误读，并降低了最终稿覆盖。',fontsize=15,color='#173F73',weight='bold')
fig.text(.045,.078,f"已知部分估费 ≥ {cost['cost']['known_part_normalized_peak_cny']:.6f} 元；3次失败费用未知。开发助手逐原文核验，非独立人审。",fontsize=11,color='#68788B')
fig.text(.045,.04,'来源：本项目冻结日志与逐条审核 · 不是官方基准成绩，也不证明完整Agent准确率或正式记忆收益。',fontsize=11,color='#68788B')
for ext in ('png','svg'):
 p=OUT/'charts'/('scope-results-v2.'+ext)
 if p.exists():raise FileExistsError(p)
 fig.savefig(p,dpi=180,facecolor=fig.get_facecolor())
plt.close(fig)
report=ROOT/'docs/memory-research-mr11/results-20261203.md';before=file_hash(report)
text=report.read_text(encoding='utf-8');assert 'charts/scope-results.png' in text
report.write_text(text.replace('charts/scope-results.png','charts/scope-results-v2.png'),encoding='utf-8')
write_new(OUT/'charts/layout-fix.public.json',{'at':utc_now(),'reason':'v1 heading overlapped multiline note; v2 changes vertical alignment only',
 'v1_retained':True,'statistical_data_unchanged':True,'comparison_sha256':file_hash(OUT/'comparison.public.json'),
 'prior_report_sha256':before,'current_report_sha256':file_hash(report),
 'current_files':{p.name:file_hash(p) for p in (OUT/'charts').glob('scope-results-v2.*')}})
