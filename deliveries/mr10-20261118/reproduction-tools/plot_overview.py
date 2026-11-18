import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter

base = Path('D:/大四上实验课/artifacts/memory_research/mr-v10')
plt.rcParams.update({'font.sans-serif': ['Microsoft YaHei'], 'axes.unicode_minus': False})
fig, axes = plt.subplots(1, 2, figsize=(12.8, 5.4), dpi=150)
fig.subplots_adjust(left=.065, right=.98, top=.72, bottom=.22, wspace=.24)
fig.text(.065, .92, '两轮真实开发对照：两项候选均未通过采用条件', fontsize=20, weight='bold', color='#17344b')
fig.text(.065, .84, 'LongMemEval-V2 · 同一32道公开开发题 · 每组重复两次 · 首次失败仍计入分母', fontsize=11, color='#526d80')
colors = ('#3165a5', '#dd8743')
for axis, version, title, labels in zip(axes,
        ('20261118-segments-v2', '20261118-fields'),
        ('第一轮：完整来源片段', '第二轮：动作不参与检索键'),
        (('原前缀窗口', '全文片段'), ('原片段策略', '仅原文检索'))):
    summary = json.loads((base/version/'summary.public.json').read_text(encoding='utf-8'))
    for i, (arm, group) in enumerate(summary['groups'].items()):
        values = [group['per_repeat'][str(r)] for r in (1, 2)]
        xs = [x + (-.18 if i == 0 else .18) for x in (0, 1)]
        axis.bar(xs, [v/32 for v in values], width=.32, color=colors[i], label=labels[i])
        for x, v in zip(xs, values):
            axis.text(x, v/32+.018, f'{v}/32', ha='center', fontsize=12, weight='bold', color='#17344b')
    axis.set_title(title, loc='left', pad=14, fontsize=14, weight='bold', color='#17344b')
    axis.set_xticks([0, 1], ['第1次重复', '第2次重复'])
    axis.set_ylim(0, .5)
    axis.yaxis.set_major_formatter(PercentFormatter(1))
    axis.set_yticks([0,.1,.2,.3,.4,.5])
    axis.grid(axis='y', color='#e3eaf0'); axis.set_axisbelow(True)
    for spine in axis.spines.values(): spine.set_visible(False)
    axis.tick_params(length=0, labelcolor='#526d80')
    axis.legend(frameon=False, loc='upper right', fontsize=10)
fig.text(.065, .11, '合计256个读者槽、279次实际模型请求。重复不是新样本；这不是完整Agent工作成功率。', fontsize=10, color='#526d80')
fig.text(.065, .055, '保留旧默认策略、全部失败与未知费用；没有预填或放宽官方评分。', fontsize=10, color='#526d80')
target=base/'overview.png'
assert not target.exists()
fig.savefig(target, facecolor='white')
print(target)
