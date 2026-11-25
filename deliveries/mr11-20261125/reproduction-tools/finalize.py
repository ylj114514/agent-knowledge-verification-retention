from pathlib import Path
from collections import Counter
import copy
import hashlib
import json
import shutil
import sys

ROOT=Path(r'D:\大四上实验课');WORK=Path(__file__).parent
OUT=ROOT/'artifacts/memory_research/mr-v11/20261125-multirule-v2'
sys.path.insert(0,str(ROOT/'src'))
from enterprise_agent.paper_reproduction_model import write_new, utc_now, file_hash
from enterprise_agent.workflow_multirule_ui import _read_public

def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
summary=read(OUT/'formation.public.json');cost=read(OUT/'formation.public.cost.json')
checklist=read(OUT/'evaluator/semantic-checklist.json')
reviews=read(WORK/'review-new.json')['records']+read(WORK/'review-regression-v2.json')['records']
assert len(reviews)==20 and len({r['slot_id'] for r in reviews})==20
by_id={r['slot_id']:r for r in reviews};records=summary['records'];groups={}
for record in records:
    review=by_id[record['slot_id']]
    expected={i['id'] for i in checklist['items'] if i['trajectory_id']==record['source_id']}
    assert {i['id'] for i in review['items']}==expected
    assert len(review['items'])==len(expected)
    assert all(i['status'] in checklist['scoring_policy']['statuses'] for i in review['items'])
for group in ('SINGLE','MULTI'):
    rows=[r for r in records if r['group']==group]
    rr=[by_id[r['slot_id']] for r in rows]
    cohorts={}
    for name,tids in {'new_guide':{'t000061','t000062','t000091'},'regression':{'t000018','t000024'}}.items():
        subset=[by_id[r['slot_id']] for r in rows if r['source_id'] in tids]
        statuses=Counter(i['status'] for r in subset for i in r['items'])
        cohorts[name]={'slots':len(subset),'items':sum(statuses.values()),'statuses':dict(statuses),
                       'whole_guide_supported':sum(r['overall']=='supported_with_limits' for r in subset)}
    statuses=Counter(i['status'] for r in rr for i in r['items'])
    groups[group]={'slots':10,'source_count':5,'completed':sum(r['status']=='completed' for r in rows),
       'bound':sum(r['draft'] is not None for r in rows),'semantic_items':sum(statuses.values()),
       'semantic_statuses':dict(statuses),'whole_guide_supported':sum(r['overall']=='supported_with_limits' for r in rr),
       'both_binding_and_review':sum(r['draft'] is not None and by_id[r['slot_id']]['overall']=='supported_with_limits' for r in rows),
       'tokens':sum(r['usage']['total_tokens'] for r in rows),'cohorts':cohorts,
       'estimated_cost_cny':cost['per_group'][group]['cost']['known_part_normalized_peak_cny'],
       'elapsed_seconds':cost['per_group'][group]['elapsed_seconds']}
pairs=[]
for tid in ('t000018','t000024','t000061','t000062','t000091'):
    result={}
    for g in groups:
        r=[by_id[f'r{rep}-{tid}-{g}'] for rep in (1,2)]
        result[g]={'supported':sum(i['status']=='supported' for row in r for i in row['items']),
                   'denominator':sum(len(row['items']) for row in r),
                   'whole_guides_supported':sum(row['overall']=='supported_with_limits' for row in r)}
    pairs.append({'source_id':tid,'cohort':'regression' if tid in {'t000018','t000024'} else 'new_guide',**result})
comparison={'at':utc_now(),'kind':'assistant_source_check_not_official_benchmark_task_accuracy',
            'groups':groups,'paired_sources':pairs,'independent_sources':5,'new_sources':3,'regression_sources':2,
            'semantic_checklist_sha256':file_hash(OUT/'evaluator/semantic-checklist.json'),
            'semantic_review_coverage':{'scored':sum(sum(g['semantic_statuses'].get(k,0) for k in ('supported','contradicted','omitted','uncertain')) for g in groups.values()),
                                        'denominator':108,'independent_human_reviews':0},
            'published_cards':0,'agent_effect_measured':False,'decision':'keep_draft_only_no_default_policy_change'}
write_new(OUT/'comparison.public.json',comparison)
write_new(OUT/'semantic-review.public.json',{'reviewer_kind':'development_assistant','records':reviews,
    'scope':'original-text checklist only; unknown is not correct; not independent human review or official task scoring',
    'review_refinement':'initial assistant decisions refined for scope; no model output or checklist changed'})
reviewed=copy.deepcopy(summary)
reviewed['semantic_review']=[{'slot_id':r['slot_id'],'reviewer_kind':'development_assistant',
    'status':r['overall'],'findings':r['findings'],
    'scope':'完整指南的预登记清单；助手核查，非独立人审/官方任务分数；草稿未发布，引用有效性另计。'} for r in reviews]
write_new(OUT/'formation-reviewed.public.json',reviewed)
_read_public(ROOT)
for name in ('review-new.json','review-regression.json','review-regression-v2.json'):
    shutil.copyfile(WORK/name,OUT/'evaluator'/name)
for name in ('ui-capture','ui-capture-v2','multirule-ui'):
    shutil.copytree(WORK/name,OUT/name)
checks=read(OUT/'checks-full/result.public.json')
assert checks['pytest_returncode']==0 and checks['ruff_returncode']==0 and checks['root_databases_unchanged']
assert read(OUT/'ui-capture-v2/acceptance.json')['passed']
accept={'at':utc_now(),'kind':'engineering_and_formation_diagnostic_acceptance','public_calls':20,
        'complete_agent_runs':0,'official_task_accuracy':None,'new_cards_published':0,
        'pytest':checks['junit_counts'],'ruff_passed':True,'root_databases_unchanged':True,
        'quote_audit':read(OUT/'source-audit.public.json')['source_quote_count'],
        'semantic_review_kind':'development_assistant_not_independent_human',
        'limitations':['5 independent source guides only','0 task-effect or actual-adoption runs','13 drafts fail source/structure binding','pending/uncertain not passes'],
        'source_and_ui_inputs_preserved':True,'decision':comparison['decision']}
write_new(OUT/'acceptance.public.json',accept)
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
plt.rcParams['font.sans-serif']=['Microsoft YaHei','SimHei']
plt.rcParams['axes.unicode_minus']=False
colors=['#4169a7','#179e94'];labels=['SINGLE\n单条汇总','MULTI\n多条配对']
fig,axes=plt.subplots(1,3,figsize=(13,4.7))
metrics=[('完整引用绑定 / 10槽','bound',10),('原文清单保留 / 54项','semantic',54),('总 token','tokens',32000)]
for ax,(title,key,maximum) in zip(axes,metrics):
    values=[g['semantic_statuses'].get('supported',0) if key=='semantic' else g[key] for g in groups.values()]
    bars=ax.bar(labels,values,color=colors,width=.52)
    ax.set_title(title,fontsize=13,pad=16);ax.set_ylim(0,maximum*1.15)
    ax.spines[['top','right']].set_visible(False);ax.set_axisbelow(True);ax.grid(axis='y',alpha=.16)
    ax.bar_label(bars,labels=[f'{v:,}' for v in values],padding=6,fontsize=13)
fig.suptitle('条件分开保存：引用绑定改善，尚未证明语义或任务收益',fontsize=16,fontweight='bold')
fig.text(.5,.025,'5份公开指南 × 2组 × 2次；语义为助手逐项核查。不是官方任务正确率；未发布知识。',ha='center',fontsize=10,color='#566479')
fig.tight_layout(rect=(0,.08,1,.9))
fig.savefig(OUT/'comparison.png',dpi=170);fig.savefig(OUT/'comparison.svg');plt.close(fig)
g0,g1=groups.values();delta=(g1['tokens']/g0['tokens']-1)*100
table='| 指标 | SINGLE 单条汇总 | MULTI 多条配对 |\n|---|---:|---:|\n'
for label,values in [('真实完成请求',[10,10]),('完整引用绑定通过（固定分母10）',[g0['bound'],g1['bound']]),
 ('清单支持项（分母54，非独立题）',[g0['semantic_statuses'].get('supported',0),g1['semantic_statuses'].get('supported',0)]),
 ('明确矛盾项',[g0['semantic_statuses'].get('contradicted',0),g1['semantic_statuses'].get('contradicted',0)]),
 ('语义待核项',[g0['semantic_statuses'].get('uncertain',0),g1['semantic_statuses'].get('uncertain',0)]),
 ('整份指南清单内支持（分母10）',[g0['whole_guide_supported'],g1['whole_guide_supported']]),
 ('同时满足绑定与助手清单',[g0['both_binding_and_review'],g1['both_binding_and_review']]),
 ('token',[g0['tokens'],g1['tokens']]),('已知费用估算/元',[g0['estimated_cost_cny'],g1['estimated_cost_cny']]),
 ('请求耗时合计/秒',[round(g0['elapsed_seconds'],3),round(g1['elapsed_seconds'],3)])]:
    table+=f'| {label} | {values[0]} | {values[1]} |\n'
report=f'''# 2026-11-25：多条条件经验形成的实际对照

今天已恢复并完成固定20槽。5份公开指南（3新、2回归），不是20道独立任务。研究没有证明任务正确率提升；多条表示的引用绑定通过增加，但token增加{delta:.1f}%，语义仍有待核和矛盾。正式Agent默认策略不变，卡片发布0。

{table}

清单共27项，每组重复两次，所以54项/组；全量108项均由助手对原文检查，独立人审0。待核不计通过；内容可跨字段保留，condition空不自动判遗漏。语义检查直接阅读全部真实回复，引用失败不代替语义判断；但引用失败的草稿仍不可直接使用。没有任何官方答题正确率或Agent实际采用成绩。比较图见 ../../artifacts/memory_research/mr-v11/20261125-multirule-v2/comparison.png。

## 为什么有失败

13/20草稿未通过入库前绑定。5份单条汇总把object/condition/action输出成字符串而非带证据的子对象。另8份候选在引用中出现非原文拼接或重复短句，无法精确唯一定位（问题引用7处不存在、5处有多次出现；一个候选可能多处）。这是形成接口/来源引用问题，不是接口网络波动。94处已接受引用逐一复查原版本和位置，均匹配。

语义主要风险在not_established：正文已限定hashtag，尾部却把是否排除未带hashtag记录写为未知；dashboard原文以mode举例说明多解取最大，候选又质疑是否适用于其他多解计算。预算等边界含糊保留uncertain，不认定已证伪。两组主体规则大多在正文中保留，不能因为多条表示更易读就宣布它更正确。

## 公平性、来源与论文

源为已登记LongMemEval-V2公开enterprise Small轨迹的完整指南页；固定commit f152293e235517d504809563c833d7190b8c713b。5份来源清单/27原文检查点在模型调用前冻结；清单没有进入模型。两组共同完整原文、共同3000上限、temperature0、deepseek-flash、两次交替顺序。全程20请求，无重试、无用量未知。模型响应标识deepseek-flash，官方当日映射V4.1-Flash-1017，不能声称权重锁定。

参照AutoGuide和CLIN保存适用条件及不确定性的思想；本轮没有运行它们的原环境、成功/失败轨迹提炼或在线策略选择，不称完整论文复现。详见papers-20261125.md。

价格依据官方当日空闲价0.02/1/4元每百万缓存命中输入/未命中输入/输出，总估算0.09501416元，非账户账单。费用函数历史字段仍名normalized_peak_cny，但本轮实际传入并保存的是空闲单价，不混用峰价。缓存差异和接口恢复不归因于机制收益。

## 工程交付和界面

新增workflow_rule_schema_v2、独立multirule执行器及只读展示；复用原权限、注册原文、精确定位、独立预算与版本保留。现有应用知识库工作区保留旧入口，并展示本轮逐槽条件-操作、引用和助手核查。无真实发布授权的草稿始终draft/pending，不能自行进入正式知识检索。

全量隔离检查：{checks['junit_counts']['passed']}通过、{checks['junit_counts']['skipped']}跳过；Ruff通过；根数据库未变。两组实际结果页面在1440/390宽度检查无横向溢出/脚本异常，截图为真实结果回放，不是现场模型运行。

v1调用前预检被旧runtime的1200输出限制拒绝，0付费调用；保留失败、原代码及协议，v2仅为两组共同提供3000限制。旧runtime不改。首次截图捕获了过渡渲染，保留并在visual-review中判未通过；v2截图等待完整渲染。助手初步评分也有范围澄清，保存修订记录，不记为模型改善。

## 下一步决定

本轮不推广多条格式为正式默认。下一次应先解决共同形成接口：让模型输出已登记的证据位置或片段ID，减少自由抄句子的引用失败；对未知项检查是否与已保存规则矛盾。必须另起预登记版本，两组同步用相同公共接口，再检查条件配对的增量。不得在本批结果上边修边宣称未见提升。后续发布与G0–G3采用/任务效果实验仍未执行，不把工程完成替代研究有效。
'''
write_new(ROOT/'docs/memory-research-mr11/results-20261125.md',report)
latest=ROOT/'docs/research-latest.md'
write_new(OUT/'research-latest.before.md',latest.read_text(encoding='utf-8'))
latest.write_text('''# 最新研究成果

2026-11-25：固定20次真实形成调用完成。5份公开指南，条件-操作单条汇总与多条表示对照。引用绑定2/10对5/10；token26580对29004；未证明语义或Agent任务收益，未发布卡片。

- [本轮结果与失败](memory-research-mr11/results-20261125.md)
- [预登记方案](memory-research-mr11/multirule-protocol-20261125.md)
- [论文采用边界](memory-research-mr11/papers-20261125.md)
- [对照图](../artifacts/memory_research/mr-v11/20261125-multirule-v2/comparison.png)
- [实际页面回放](../artifacts/memory_research/mr-v11/20261125-multirule-v2/ui-capture-v2/MULTI-summary.png)
- [逐项记录](../artifacts/memory_research/mr-v11/20261125-multirule-v2/semantic-review.public.json)

历史：[11月19日](memory-research-mr11/results-20261119.md)、[后续计划](memory-research-mr11/next-experiments-20261118.md)。本轮GitHub状态以github-sync.public.json为准；代码存在不表示机制已经有效。
''',encoding='utf-8')
print(json.dumps(comparison,ensure_ascii=False,indent=2))
