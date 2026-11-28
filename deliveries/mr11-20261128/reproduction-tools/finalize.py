"""Aggregate source checks; never choose a best retry or publish knowledge."""
from pathlib import Path
from collections import Counter
import copy
import json
import shutil
import sys

ROOT=Path('D:/大四上实验课');WORK=Path(__file__).parent
OUT=ROOT/'artifacts/memory_research/mr-v11/20261128-source-revision-v1'
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'scripts')]
import run_memory_research_v11_source_revision as m
from enterprise_agent.paper_reproduction_model import write_new, utc_now
from enterprise_agent.workflow_revision_ui import _validate_public, _read_public

def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def text_new(p,text):
    with p.open('x',encoding='utf-8') as f:f.write(text)

def main():
    f=m.Formation(ROOT);f.verify()
    summary=read(OUT/'formation.public.json');cost=read(OUT/'formation.public.cost.json')
    check=read(OUT/'evaluator/semantic-checklist.json')
    reviews=[]
    for name in ('review-18-24-v1.json','review-61-62-91-v1.json'):
        reviews+=read(WORK/name)['records']
    by_id={r['slot_id']:r for r in reviews}
    assert len(by_id)==len(reviews)==20
    for row in summary['records']:
        rr=by_id[row['slot_id']]
        expected={i['id'] for i in check['items'] if i['trajectory_id']==row['source_id']}
        assert len(rr['items'])==len(expected) and {i['id'] for i in rr['items']}==expected
        p=f.archive/(row['slot_id']+'-s2.json')
        if not p.exists() or read(p)['status']!='completed':
            assert all(i['status']=='not_scored' for i in rr['items']) and not rr['citations']
            continue
        try:
            payload=m.parse_reference_draft(read(p)['text'])
        except (ValueError,KeyError,TypeError):
            assert all(i['status']=='not_scored' for i in rr['items']) and not rr['citations']
            continue
        paths={'object'}
        for n,rule in enumerate(payload['rules']):
            paths.add(f'rules[{n}].action')
            if rule['condition'] is not None:paths.add(f'rules[{n}].condition')
            paths.update(f'rules[{n}].exceptions[{j}]' for j in range(len(rule['exceptions'])))
        assert {c['path'] for c in rr['citations']}==paths and len(rr['citations'])==len(paths)
    groups={}
    for g in m.GROUPS:
        rows=[r for r in summary['records'] if r['group']==g]
        rr=[by_id[r['slot_id']] for r in rows]
        items=Counter(i['status'] for r in rr for i in r['items'])
        citations=Counter(c['status'] for r in rr for c in r['citations'])
        overall=Counter(r['overall'] for r in rr)
        usage=cost['per_group'][g]['cost']
        groups[g]={'fixed_slots':10,'stage1_completed':sum(r['stage1']['status']=='completed' for r in rows),
            'stage1_bound':sum(r['stage1']['validation_status']=='source_bound_semantics_pending' for r in rows),
            'final_completed':sum(r['stage2']['status']=='completed' for r in rows),
            'final_bound':sum(r['draft'] is not None for r in rows),
            'semantic_fixed_denominator':54,'semantic_statuses':dict(items),
            'citation_statuses':dict(citations),'citation_denominator':sum(citations.values()),
            'overall_statuses':dict(overall),
            'known_tokens':sum(usage[k] for k in ('known_part_cache_hit_tokens','known_part_cache_miss_tokens','known_part_completion_tokens')),
            'actual_requests':usage['known_requests']+usage['unknown_requests'],
            'unknown_usage_requests':usage['unknown_requests'],
            'estimated_known_cost_cny':usage['known_part_normalized_peak_cny'],
            'cost_complete':usage['unknown_requests']==0,'elapsed_seconds':cost['per_group'][g]['elapsed_seconds'],
            'repeat_supported':{str(rep):sum(i['status']=='supported' for r in rows if r['repeat']==rep for i in by_id[r['slot_id']]['items']) for rep in (1,2)}}
        assert sum(items.values())==54
    pairs=[]
    item_pairs=Counter()
    for tid in m.SELECTED:
        for rep in (1,2):
            a=by_id[f'r{rep}-{tid}-DIRECT'];b=by_id[f'r{rep}-{tid}-CRITIQUE']
            ai={i['id']:i['status'] for i in a['items']};bi={i['id']:i['status'] for i in b['items']}
            for key in ai:
                if 'not_scored' in (ai[key],bi[key]):category='unscored_pair'
                elif ai[key]=='supported' and bi[key]=='supported':category='both_supported'
                elif ai[key]=='supported':category='DIRECT_only_supported'
                elif bi[key]=='supported':category='CRITIQUE_only_supported'
                else:category='neither_supported'
                item_pairs[category]+=1
            pairs.append({'source_id':tid,'repeat':rep,'DIRECT_supported':sum(v=='supported' for v in ai.values()),
                'CRITIQUE_supported':sum(v=='supported' for v in bi.values()),'denominator':len(ai),
                'DIRECT_overall':a['overall'],'CRITIQUE_overall':b['overall']})
    comparison={'at':utc_now(),'groups':groups,'paired_records':pairs,'paired_item_counts':dict(item_pairs),
        'independent_sources':5,'all_development_regression':True,'planned_items':108,
        'unscored_items':sum(g['semantic_statuses'].get('not_scored',0) for g in groups.values()),
        'actual_requests':summary['actual_model_requests'],'known_tokens':summary['known_tokens'],
        'unknown_usage_requests':summary['unknown_usage_requests'],'official_task_accuracy':None,
        'complete_agent_runs':0,'published_cards':0,'reviewer_kind':'development_assistant',
        'independent_human_review':False,'decision':'retain_unpublished_formation_experiment_no_cross_task_effect_claim'}
    reviewed=copy.deepcopy(summary)
    reviewed['semantic_review']=[{'slot_id':r['slot_id'],'reviewer_kind':'development_assistant','status':r['overall'],
        'findings':r['findings'] if isinstance(r['findings'],str) else '\n'.join(
            f"{x.get('kind','核查')} / {x.get('path','整份')}：{x.get('reason',str(x))}" if isinstance(x,dict) else str(x)
            for x in r['findings']) or '固定范围内未发现问题，不代表全面可靠。',
        'scope':'助手对最终s2原文核查；非独立人审，非官方任务成绩，不发布。'} for r in reviews]
    _validate_public(reviewed)
    for name in ('review-18-24-v1.json','review-61-62-91-v1.json'):
        assert not (OUT/'evaluator'/name).exists();shutil.copyfile(WORK/name,OUT/'evaluator'/name)
    write_new(OUT/'comparison.public.json',comparison)
    write_new(OUT/'semantic-review.public.json',{'reviewer_kind':'development_assistant','records':reviews,'independent_human_review':False})
    write_new(OUT/'formation-reviewed.public.json',reviewed);_read_public(ROOT)
    table='| 指标 | DIRECT连续修订 | CRITIQUE批评后修订 |\n|---|---:|---:|\n'
    for label,key,den in [('首步完成','stage1_completed','/10'),('最终输出完成','final_completed','/10'),('最终格式与引用绑定','final_bound','/10'),('实际请求含两阶段和重试','actual_requests',''),('已知token含两阶段','known_tokens',''),('用量未知请求','unknown_usage_requests',''),('已知部分费用估算/元','estimated_known_cost_cny','')]:
        table+=f"| {label} | {groups['DIRECT'][key]}{den} | {groups['CRITIQUE'][key]}{den} |\n"
    table+=f"| 原文清单支持 | {groups['DIRECT']['semantic_statuses'].get('supported',0)}/54 | {groups['CRITIQUE']['semantic_statuses'].get('supported',0)}/54 |\n"
    table+=f"| 整份候选核查 | {json.dumps(groups['DIRECT']['overall_statuses'],ensure_ascii=False)} | {json.dumps(groups['CRITIQUE']['overall_statuses'],ensure_ascii=False)} |\n"
    checks=read(OUT/'checks-full/result.public.json')
    assert checks['pytest_returncode']==checks['ruff_returncode']==0 and checks['root_databases_unchanged']
    failures=[]
    for r in reviews:
        for i in r['items']:
            if i['status']!='supported':failures.append(f"- {r['slot_id']} / {i['id']} / {i['status']}：{i['reason']}")
    report=f'''# 2026-11-28：来源约束的Self-Refine单轮适配

固定5份公开指南及昨日每份第1次REF草稿，每种策略各重复2次，20最终槽；实际{summary['actual_model_requests']}请求。所有来源均为开发回归，不是新测试或20个独立任务。标准答案、支持标签、昨日助手意见均未进入模型。今天完整Agent运行0、新知识发布0。

{table}

## 本轮改变与论文边界

两组最多各两次请求。DIRECT先修订，再依据同一原文修订；CRITIQUE先产生带原文编号的具体批评，再修订。第二步公共系统提示一致，中间草稿/批评放在低优先级参考内容里，均须重新对照原文。只比较预定最终s2，不挑最好中间稿，不用retry替换首请求。

重新阅读Self-Refine 2303.17651v2及作者固定commit 9a206d41e5d2d0c241bb441f41eeadb945afaa55。此方法在MR1曾用于同题答案修订，本轮迁移到候选经验草稿形成。它不是新算法首创、原论文七任务复现、纯单字段消融或跨会话有效性验证；两组同请求预算不意味着同token。论文原方法/代码/未采用部分见papers-20261128.md。

## 指标与覆盖

原文清单仍为27项，每组两次共54项，总108项。其中{comparison['unscored_items']}项未评分，不计通过；子句引用各自另有分母，见comparison.public.json。整份候选还包括not_established、method_steps、引用充分性和上下文，不以清单支持替代整体可用。评审为开发助手逐原文核查，不是独立人工或官方基准准确率。

固定清单项配对为{json.dumps(dict(item_pairs),ensure_ascii=False)}；相同来源内的重复和条款相关，独立来源只有5个，不作显著优势结论。两次重复支持数（每次分母27）：DIRECT {groups['DIRECT']['repeat_supported']}，CRITIQUE {groups['CRITIQUE']['repeat_supported']}。逐来源/重复记录及整体状态见paired_records。未核、失败与退步保留。

## 成本与工程

费用是当日官方空闲价下usage估算而非账户账单；未知费用不记零。两阶段、缓存、重试均计入，昨日5份共享种子的历史成本单列shared-seed-cost.public.json，不重复计今日。模型批评只是建议，不授予审核或发布。

新增独立执行器、严格来源定位批评结构与只读原应用入口；旧源文件、索引、数据库及课堂材料保留。修复新执行器续跑可能重复累计历史接口失败的工程问题，并用离线回归检查；不计为机制效果。全量{checks['junit_counts']['passed']}项通过、{checks['junit_counts']['skipped']}项环境跳过，Ruff通过，根数据库哈希未变。

## 失败与不确定项

{chr(10).join(failures) if failures else '固定清单未发现不支持项；仍须参见逐子句引用与整体核查，不能据此声称跨任务增益。'}

## 使用与下一步

在D盘原项目执行 `streamlit run app.py`，知识库与经验流程可查看“来源核查后修订”真实归档回放。页面不发API、不发布知识；阶段批评/修订原始轨迹在runtime新版本，公开中间候选见formation.public.stage1.json。

本轮只评价经验形成质量。按实际支持与失败选择后续局部修正，未经授权不发布；要证明有用还需新任务执行、对应方法采用和任务结果的独立对照，不能将本轮形成质量作为Agent正确率。既有冻结研究如未完成，只续未完成槽并保留累计账本。新研究用新版本；不以本批成绩继续调提示。

新版本 artifacts/memory_research/mr-v11/20261128-source-revision-v1。代码、输入、论文、来源、原清单哈希见freeze.public.json；真实输入和引用核对见source-audit.public.json；同步以github-sync.public.json为准。
'''
    text_new(ROOT/'docs/memory-research-mr11/results-20261128.md',report)
    latest=ROOT/'docs/research-latest.md';text_new(OUT/'research-latest.before.md',latest.read_text(encoding='utf-8'))
    latest.write_text('# 最新研究成果\n\n2026-11-28：来源约束的Self-Refine单轮适配；形成质量与任务效果分开。\n\n'+table+'\n- [本轮报告](memory-research-mr11/results-20261128.md)\n- [协议](memory-research-mr11/source-revision-protocol-20261128.md)\n- [论文与适配](memory-research-mr11/papers-20261128.md)\n- [昨日结果](memory-research-mr11/results-20261127.md)\n',encoding='utf-8')
    write_new(OUT/'acceptance.public.json',{'at':utc_now(),'groups':groups,'pytest':checks['junit_counts'],'ruff_passed':True,'root_databases_unchanged':True,'decision':comparison['decision'],'complete_agent_runs':0,'published_cards':0})
    print(json.dumps(comparison,ensure_ascii=False))

if __name__=='__main__':main()
