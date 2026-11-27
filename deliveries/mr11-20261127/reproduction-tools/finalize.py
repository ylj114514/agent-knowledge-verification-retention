from pathlib import Path
from collections import Counter
import copy
import json
import shutil
import sys

ROOT=Path('D:/大四上实验课');WORK=Path(__file__).parent
OUT=ROOT/'artifacts/memory_research/mr-v11/20261127-explicit-schema-v1'
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'scripts')]
from enterprise_agent.paper_reproduction_model import write_new, file_hash, utc_now
from enterprise_agent.workflow_reference_ui import _read_public, _validate_public, SCHEMA_PUBLIC
import run_memory_research_v11_explicit_schema as experiment

def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def text_new(p,text):
    with p.open('x',encoding='utf-8') as f:f.write(text)

def main():
    f=experiment.Formation(ROOT);f.verify()
    summary=read(OUT/'formation.public.json');cost=read(OUT/'formation.public.cost.json')
    check=read(OUT/'evaluator/semantic-checklist.json');fmt=read(OUT/'format-diagnostics.public.json')
    reviews=[]
    for name in ('review-18-24-v1.json','review-61-62-91-v1.json'):
        value=read(WORK/name);reviews+=value['records']
        assert not (OUT/'evaluator'/name).exists();shutil.copyfile(WORK/name,OUT/'evaluator'/name)
    by_id={r['slot_id']:r for r in reviews}
    assert len(by_id)==len(reviews)==20
    for row in summary['records']:
        rr=by_id[row['slot_id']]
        expected={i['id'] for i in check['items'] if i['trajectory_id']==row['source_id']}
        assert len(rr['items'])==len(expected) and {i['id'] for i in rr['items']}==expected
        request=read(f.archive/(row['slot_id']+'.json'))
        if request['status']!='completed':
            assert all(i['status']=='not_scored' for i in rr['items']) and not rr['citations']
            continue
        payload=json.loads(request['text'])
        paths={'object'}
        for n,rule in enumerate(payload['rules']):
            paths.add(f'rules[{n}].action')
            if rule['condition'] is not None:paths.add(f'rules[{n}].condition')
            paths.update(f'rules[{n}].exceptions[{j}]' for j in range(len(rule['exceptions'])))
        assert {c['path'] for c in rr['citations']}==paths and len(rr['citations'])==len(paths)
    groups={}
    for g in ('QUOTE','REF'):
        rows=[r for r in summary['records'] if r['group']==g]
        rr=[by_id[r['slot_id']] for r in rows]
        items=Counter(i['status'] for r in rr for i in r['items'])
        citations=Counter(c['status'] for r in rr for c in r['citations'])
        groups[g]={'slots':10,'object_structure':sum(r['object_keys_match'] for r in fmt['records'] if r['group']==g),
            'completed':sum(r['status']=='completed' for r in rows),'bound':sum(r['draft'] is not None for r in rows),
            'semantic_items':sum(items.values()),'semantic_statuses':dict(items),
            'citation_statuses':dict(citations),'citation_denominator':sum(citations.values()),
            'all_checklist_items_supported':sum(all(i['status']=='supported' for i in r['items']) for r in rr),
            'primary_known_tokens':sum(r['usage']['total_tokens'] for r in rows if r['usage']),
            'tokens':sum(cost['per_group'][g]['cost'][k] for k in ('known_part_cache_hit_tokens','known_part_cache_miss_tokens','known_part_completion_tokens')),
            'actual_requests':cost['per_group'][g]['cost']['known_requests']+cost['per_group'][g]['cost']['unknown_requests'],
            'unknown_usage_requests':cost['per_group'][g]['cost']['unknown_requests'],
            'estimated_cost_cny':cost['per_group'][g]['cost']['known_part_normalized_peak_cny'],
            'estimated_known_part_cost_cny':cost['per_group'][g]['cost']['known_part_normalized_peak_cny'],
            'cost_complete':cost['per_group'][g]['cost']['unknown_requests']==0,
            'elapsed_seconds':cost['per_group'][g]['elapsed_seconds']}
    pairs=[];pair_counts=Counter()
    for tid in experiment.SELECTED:
        for rep in (1,2):
            qi=by_id[f'r{rep}-{tid}-QUOTE']['items']
            ri=by_id[f'r{rep}-{tid}-REF']['items']
            q=all(i['status']=='supported' for i in qi)
            r=all(i['status']=='supported' for i in ri)
            missing=any(i['status']=='not_scored' for i in qi+ri)
            category='unscored_pair' if missing else 'both_supported' if q and r else 'QUOTE_only' if q else 'REF_only' if r else 'neither_supported'
            pair_counts[category]+=1;pairs.append({'source':tid,'repeat':rep,'checklist_category':category})
    comparison={'at':utc_now(),'groups':groups,'paired_records':pairs,'paired_checklist_categories':dict(pair_counts),
        'independent_sources':5,'all_development_regression':True,'planned_checklist_items':108,
        'unscored_checklist_items':sum(g['semantic_statuses'].get('not_scored',0) for g in groups.values()),
        'actual_requests':summary['actual_model_requests'],'known_tokens':summary['known_tokens'],
        'unknown_usage_requests':summary['unknown_usage_requests'],
        'official_task_accuracy':None,'complete_agent_runs':0,'published_cards':0,
        'reviewer_kind':'development_assistant','independent_human_review':False,
        'historical_object_structure':{'QUOTE':0,'REF':0},'historical_bound':{'QUOTE':0,'REF':0},
        'history_boundary':'Cross-day regression after common prompt clarification, not contemporaneous old/new causal comparison.',
        'decision':'keep_formation_candidate_unpublished_no_task_effect_claim'}
    reviewed=copy.deepcopy(summary)
    reviewed['semantic_review']=[{'slot_id':r['slot_id'],'reviewer_kind':'development_assistant','status':r['overall'],
        'findings':r['findings'] if isinstance(r['findings'],str) else '\n'.join(
            f"{x.get('kind','核查')} / {x.get('path','整份')}：{x.get('reason',str(x))}" if isinstance(x,dict) else str(x)
            for x in r['findings']) or '固定核查范围内未发现问题，不代表全面可靠。',
        'scope':'固定清单与所选原文核查；非独立人审，未发布，不是Agent任务正确率。'} for r in reviews]
    _validate_public(reviewed)
    write_new(OUT/'comparison.public.json',comparison)
    write_new(OUT/'semantic-review.public.json',{'reviewer_kind':'development_assistant','records':reviews,'independent_human_review':False})
    write_new(OUT/'formation-reviewed.public.json',reviewed);_read_public(ROOT,public=SCHEMA_PUBLIC)
    table='| 指标 | QUOTE复制原句 | REF选择编号 |\n|---|---:|---:|\n'
    for label,key,denom in [('object结构通过','object_structure','/10'),('完整格式与引用绑定','bound','/10'),('首请求完成','completed','/10'),('实际请求（含重试）','actual_requests',''),('已知token（含重试）','tokens',''),('用量未知请求','unknown_usage_requests',''),('已知部分费用估算/元','estimated_cost_cny','')]:
        table+=f"| {label} | {groups['QUOTE'][key]}{denom} | {groups['REF'][key]}{denom} |\n"
    for g in groups:assert groups[g]['semantic_items']==54
    table+=f"| 助手原文清单支持 | {groups['QUOTE']['semantic_statuses'].get('supported',0)}/54 | {groups['REF']['semantic_statuses'].get('supported',0)}/54 |\n"
    checks=read(OUT/'checks-full/result.public.json')
    assert checks['pytest_returncode']==checks['ruff_returncode']==0 and checks['root_databases_unchanged']
    failures=[]
    for r in reviews:
        for i in r['items']:
            if i['status']!='supported':failures.append(f"- {r['slot_id']} / {i['id']} / {i['status']}：{i['reason']}")
    report=f'''# 2026-11-27：共同结构提示修复与引用方式对照

本轮20个固定形成槽已执行，实际{summary['actual_model_requests']}次请求（含预登记重试），5份独立公开指南各两组两次，均为开发回归。主结果保留首请求失败；重试只作恢复记录，不替换首请求评分。不是20道独立任务，也没有执行后续Agent采用。原始请求和旧失败完整保留，未发布新卡片。

{table}

## 改了什么

昨日两组object都返回字符串，本轮仅向两组共同系统提示追加：object本身必须包含text/evidence，并给非空的object结构片段；没有提供条件空值示例、实际答案或原文正确规则。原模型、完整资料、编号、调用预算、解析器和权限检查不变。昨日20份失败离线仍全部被拒绝，未自动补证据。今日结果与昨日的差异是跨天工程回归，缺少同日旧提示组，不能严格归因为该提示，更不能当作知识沉淀提高任务正确率。

## 论文与实际采用

精读GCD（EMNLP2023，官方commit d45378338131a7fc08fc06aeec5eee26238cb25d）。其语法解析器在每步生成时限制合法token；本轮只澄清提示结构，没有控制服务端解码，因此不是GCD复现。继续借鉴ALCE的编号引用，程序在输出后验证来源。结构合法、引用真实、语义支持、Agent采用、任务效果分开验收。版本、原文、代码出处及未实现部分见papers-20261127.md。

## 数据与检查

固定LongMemEval-V2来源提交f152293e235517d504809563c833d7190b8c713b中5份完整指南；官方答案与评分标签不进入模型。原文检查清单仍为昨日27项，每组两次形成54项，固定108项中{comparison['unscored_checklist_items']}项因首请求无完整输出未评分，其余由开发助手读原文核对；不是独立人审或官方基准成绩。引用语义单列，每个非空object/condition/action/exception必须检查所选证据是否足够；无输出槽无法建立子句分母，不能凭空算通过；分母随实际可见子句数变化，详见comparison.public.json。pending/uncertain/not_scored不计通过，绑定通过不等于内容正确。

按固定清单，10个来源×重复配对为{json.dumps(dict(pair_counts),ensure_ascii=False)}。只有5独立来源，不能宣称显著优势。耗时、缓存和成本在formation.public.cost.json，费用为官方当日空闲价下的usage估算，不是账户账单；{summary['unknown_usage_requests']}次请求用量未知，估算仅代表已知部分，不把未知费用记零。接口恢复、缓存热度、测试通过不归因于机制收益。

## 实际失败与待核

{chr(10).join(failures) if failures else '固定清单项均支持，仍不代表整份所有陈述已覆盖或Agent采用成功。'}

结构和绑定异常详见format-diagnostics.public.json；逐条引用与未建立项冲突记录保留在semantic-review.public.json。本轮保持草稿未发布，下一步先验证内容一致性与新任务按条件采用，不能仅因结构通过就接入正式记忆。

## 工程与展示

新增独立执行器/协议/回归测试，原应用增加白名单版本入口“共同格式修复”，旧页面仍保留。全量离线{checks['junit_counts']['passed']}通过、{checks['junit_counts']['skipped']}项因环境条件未运行；Ruff通过，正式根数据库哈希未变。系统界面展示保存结果和真实引用，不生成内部思考。

运行原项目 `streamlit run app.py`，进入知识库与经验流程，查看新版本。当前界面为历史结果回放，不消耗模型。PPT另在本轮展示目录生成，最近几轮不同定义不能串成一条任务准确率提升曲线。

所有新输出在artifacts/memory_research/mr-v11/20261127-explicit-schema-v1；原始模型输入/输出在runtime同版本。旧目录不可删除重跑。prepare→preflight→run仅用于另起冻结的新版本；既有版本如跨日续跑，只执行缺失槽并保留独立累计账本。同步以github-sync.public.json为准。
'''
    text_new(ROOT/'docs/memory-research-mr11/results-20261127.md',report)
    latest=ROOT/'docs/research-latest.md';text_new(OUT/'research-latest.before.md',latest.read_text(encoding='utf-8'))
    latest.write_text('# 最新研究成果\n\n2026-11-27：共同object结构说明修复，20个真实形成槽已执行；重试不替换首请求失败。\n\n'+table+'\n形成工程、语义核查、实际采用、任务效果分别记录。无新卡片发布、无Agent任务正确率成绩。\n\n- [本轮完整报告](memory-research-mr11/results-20261127.md)\n- [论文采用边界](memory-research-mr11/papers-20261127.md)\n- [固定协议](memory-research-mr11/explicit-schema-protocol-20261127.md)\n- [昨日失败报告](memory-research-mr11/results-20261126.md)\n',encoding='utf-8')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams['font.sans-serif']=['Microsoft YaHei'];plt.rcParams['axes.unicode_minus']=False
    fig,axes=plt.subplots(1,3,figsize=(13,4.6))
    for ax,(title,vals,cap) in zip(axes,[('完整格式与引用绑定 / 10',[groups[g]['bound'] for g in groups],10),('原文清单支持 / 54',[groups[g]['semantic_statuses'].get('supported',0) for g in groups],54),('已知token（含重试）',[groups[g]['tokens'] for g in groups],max(g['tokens'] for g in groups.values()))]):
        bars=ax.bar(['QUOTE','REF'],vals,color=['#4573AA','#119B91'],width=.52)
        ax.set_title(title);ax.set_ylim(0,cap*1.18);ax.bar_label(bars,padding=5);ax.spines[['top','right']].set_visible(False);ax.grid(axis='y',alpha=.15);ax.set_axisbelow(True)
    fig.suptitle('共同结构修复后的真实对照：形成质量与任务效果分开判断',fontsize=15)
    fig.text(.5,.025,'5份公开开发回归指南，各两次；清单是助手原文核查，不是官方任务准确率。未发布新知识。',ha='center',fontsize=10)
    fig.tight_layout(rect=(0,.08,1,.92));fig.savefig(OUT/'comparison.png',dpi=170);fig.savefig(OUT/'comparison.svg');plt.close(fig)
    write_new(OUT/'acceptance.public.json',{'at':utc_now(),'public_calls':summary['actual_model_requests'],'slots':20,'complete_agent_runs':0,'published_cards':0,
        'official_task_accuracy':None,'pytest':checks['junit_counts'],'ruff_passed':True,'root_databases_unchanged':True,
        'decision':comparison['decision'],'groups':groups})
    print(json.dumps(comparison,ensure_ascii=False))

if __name__=='__main__':main()
