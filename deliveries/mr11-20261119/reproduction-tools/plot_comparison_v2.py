"""Visualize measured formation behavior and costs, not task accuracy."""
import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
out=Path("D:/大四上实验课/artifacts/memory_research/mr-v11/20261119-template-ablation-v1")
rows=json.loads((out/"comparison.public.json").read_text(encoding="utf-8"))["metrics"]
font=FontProperties(fname="C:/Windows/Fonts/msyh.ttc")
plt.rcParams.update({"axes.unicode_minus":False,"svg.fonttype":"none"})
fig=plt.figure(figsize=(13,7.5),facecolor="#F3F6FC")
fig.text(.055,.93,"条件表达更明确，但语义问题和成本仍需处理",fontproperties=font,size=23,color="#102B55",weight="bold")
fig.text(.055,.875,"真实配对回归 · 2份公开指南 × 2组 × 2次重复 · 8次实际调用，无失败或重试",fontproperties=font,size=12,color="#526881")
ax=fig.add_axes([.075,.43,.38,.33],facecolor="white")
x=[0,1];w=.3
ax.bar([i-w/2 for i in x],[r["source_bound"] for r in rows],w,color="#2563EB",label="原文引用绑定")
ax.bar([i+w/2 for i in x],[r["explicit_condition_fields"] for r in rows],w,color="#E59A3D",label="独立条件字段")
ax.set_xticks(x,["保留示例","移除示例"],fontproperties=font,size=11)
ax.set_yticks(range(5));ax.set_ylim(0,5.2);ax.set_ylabel("形成槽数 / 4",fontproperties=font)
for i,r in enumerate(rows):
 for dx,v in [(-w/2,r["source_bound"]),(w/2,r["explicit_condition_fields"])]:ax.text(i+dx,v+.1,str(v),ha="center",color="#102B55",size=12)
ax.legend(prop=font,frameon=False,loc="upper left",ncol=2)
ax.spines[["top","right"]].set_visible(False)
ax.set_axisbelow(True);ax.grid(axis="y",alpha=.12)
ax=fig.add_axes([.54,.43,.39,.33]);ax.axis("off")
data=[["指标","保留示例","移除示例"],
["输入 token",f"{rows[0]['input_tokens']:,}",f"{rows[1]['input_tokens']:,}"],
["输出 token",f"{rows[0]['output_tokens']:,}",f"{rows[1]['output_tokens']:,}"],
["总 token",f"{rows[0]['total_tokens']:,}",f"{rows[1]['total_tokens']:,}"],
["仍需修订 / 4","2","2"],
["已知用量估算 / 元",f"{rows[0]['known_cost_cny']:.5f}",f"{rows[1]['known_cost_cny']:.5f}"]]
table=ax.table(cellText=data,cellLoc="center",colWidths=[.48,.26,.26],bbox=[0,0,1,1])
for (i,j),cell in table.get_celld().items():
 cell.set_text_props(fontproperties=font,size=10.5,color="white" if i==0 else "#19395B")
 cell.set_facecolor("#19395B" if i==0 else ("#EAF0F9" if i%2 else "white"));cell.set_edgecolor("white");cell.set_linewidth(2)
fig.text(.065,.335,"已确认：移除示例后，条件字段由 0/4 变成 4/4；两组均有 2/4 需修订。",fontproperties=font,size=13,color="#173965")
fig.text(.065,.28,"成本变化：总 token 增加 4.6%；已明确的目标或预算仍可能被写进“未知事项”。",fontproperties=font,size=13,color="#A74E1E")
fig.text(.065,.225,"不能误读：保留示例的投资规则已在操作中写出预算；空条件字段 ≠ 条件完全丢失。",fontproperties=font,size=12,color="#173965")
fig.text(.065,.135,"费用受缓存命中差异影响，不是账户账单；另两份每组仅获窄范围支持，不代表完整流程通过。",fontproperties=font,size=10,color="#60738A")
fig.text(.065,.09,"本图不是任务正确率。G0–G3未运行，实际采用未评估，新卡未发布；来源：MR11 固定请求与逐条核验。",fontproperties=font,size=10,color="#60738A")
for ext in ("png","svg"):
 p=out/("comparison-v2."+ext)
 if p.exists():raise FileExistsError(p)
 fig.savefig(p,dpi=160,facecolor=fig.get_facecolor())
plt.close(fig)
print("saved real comparison chart")
