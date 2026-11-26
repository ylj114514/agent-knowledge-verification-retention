from pathlib import Path
from collections import Counter
import copy
import json
import shutil
import sys

ROOT=Path('D:/大四上实验课'); WORK=Path(__file__).parent
OUT=ROOT/'artifacts/memory_research/mr-v11/20261126-evidence-refs-v1'
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'scripts')]
from enterprise_agent.paper_reproduction_model import write_new, utc_now, file_hash
from enterprise_agent.workflow_reference_ui import _read_public
import run_memory_research_v11_evidence_refs as experiment

def read(path): return json.loads(path.read_text(encoding='utf-8-sig'))
def new_text(path,text):
    with path.open('x',encoding='utf-8') as f: f.write(text)

def analyze():
    experiment.Formation(ROOT).verify()
    summary=read(OUT/'formation.public.json'); cost=read(OUT/'formation.public.cost.json')
    checklist=read(OUT/'evaluator/semantic-checklist.json')
    reviews=[]
    for name in ('review-18-24-v2.json','review-61-62-91-v1.json'):
        value=read(WORK/name)
        reviews+=value['records']
        target=OUT/'evaluator'/name
        assert not target.exists(); shutil.copyfile(WORK/name,target)
    original=OUT/'evaluator/review-18-24-v1.json'
    assert not original.exists();shutil.copyfile(WORK/original.name,original)
    assert len(reviews)==20 and len({r['slot_id'] for r in reviews})==20
    by_id={r['slot_id']:r for r in reviews}
    f=experiment.Formation(ROOT)
    for record in summary['records']:
        r=by_id[record['slot_id']]
        expected={i['id'] for i in checklist['items'] if i['trajectory_id']==record['source_id']}
        assert {i['id'] for i in r['items']}==expected and len(r['items'])==len(expected)
        assert all(i['status'] in checklist['scoring_policy']['statuses'] for i in r['items'])
        payload=json.loads(read(f.archive/(r['slot_id']+'.json'))['text'])
        expected_paths={'object'}
        for n,rule in enumerate(payload['rules']):
            for k in ('condition','action'):
                if rule[k] is not None: expected_paths.add(f'rules[{n}].{k}')
            for j,_ in enumerate(rule['exceptions']):expected_paths.add(f'rules[{n}].exceptions[{j}]')
        assert {c['path'] for c in r['citations']}==expected_paths,(r['slot_id'],'citation coverage')
        assert len(r['citations'])==len(expected_paths)
        assert all(c['status'] in {'supported','unsupported','uncertain','not_scored'} for c in r['citations'])
    diagnosis=read(WORK/'diagnose-binding-v1.json')
    write_new(OUT/'binding-diagnosis.public.json',diagnosis)
    groups={}
    for g in ('QUOTE','REF'):
        rows=[r for r in summary['records'] if r['group']==g]
        rr=[by_id[r['slot_id']] for r in rows]
        statuses=Counter(i['status'] for r in rr for i in r['items'])
        citations=Counter(c['status'] for r in rr for c in r['citations'])
        local=diagnosis['by_group'][g]['local_reference_statuses']
        groups[g]={'slots':10,'independent_sources':5,
            'completed':sum(r['status']=='completed' for r in rows),
            'bound':sum(r['draft'] is not None for r in rows),
            'semantic_items':sum(statuses.values()),'semantic_statuses':dict(statuses),
            'whole_guide_checklist_supported':sum(all(i['status']=='supported' for i in r['items']) for r in rr),
            'citation_clause_denominator':sum(citations.values()),'citation_statuses':dict(citations),
            'posthoc_local_reference_count':sum(local.values()),
            'posthoc_local_reference_matched':local.get('source_matched_locally',0),
            'tokens':sum(r['usage']['total_tokens'] for r in rows),
            'estimated_cost_cny':cost['per_group'][g]['cost']['known_part_normalized_peak_cny'],
            'elapsed_seconds':cost['per_group'][g]['elapsed_seconds']}
    pairs=[]
    for tid in experiment.SELECTED:
        row={'source_id':tid,'scope':'development_regression'}
        for g in groups:
            rs=[by_id[f'r{n}-{tid}-{g}'] for n in (1,2)]
            row[g]={'supported':sum(i['status']=='supported' for r in rs for i in r['items']),
                'denominator':sum(len(r['items']) for r in rs),
                'whole_guide_checklist_supported':sum(all(i['status']=='supported' for i in r['items']) for r in rs)}
        pairs.append(row)
    paired_categories=Counter()
    for tid in experiment.SELECTED:
        for rep in (1,2):
            q=all(i['status']=='supported' for i in by_id[f'r{rep}-{tid}-QUOTE']['items'])
            r=all(i['status']=='supported' for i in by_id[f'r{rep}-{tid}-REF']['items'])
            paired_categories['both_supported' if q and r else 'QUOTE_only' if q else 'REF_only' if r else 'neither_supported']+=1
    comparison={'at':utc_now(),'kind':'formation_diagnostic_not_official_task_accuracy',
        'groups':groups,'paired_sources':pairs,'paired_checklist_categories':dict(paired_categories),
        'independent_sources':5,'new_sources':0,'regression_sources':5,
        'semantic_checklist_sha256':file_hash(OUT/'evaluator/semantic-checklist.json'),
        'checklist_coverage':{'reviewed':108,'denominator':108,'independent_human_reviews':0},
        'official_task_accuracy':None,'complete_agent_runs':0,'published_cards':0,
        'decision':'reject_current_formation_outputs_do_not_promote_reference_policy',
        'uncertainty':'5 sources only; repeats and within-source clauses are not independent samples; no significance claim',
        'posthoc_diagnostic_boundary':'Local reference success ignores the invalid root object for diagnosis only; whole drafts remain 0/10.'}
    write_new(OUT/'comparison.public.json',comparison)
    write_new(OUT/'semantic-review.public.json',{'reviewer_kind':'development_assistant',
        'records':reviews,'scope':'Actual source and outputs; no independent human review or official benchmark scoring',
        'initial_review_files_retained':True})
    reviewed=copy.deepcopy(summary)
    reviewed['semantic_review']=[{'slot_id':r['slot_id'],'reviewer_kind':'development_assistant',
        'status':r['overall'],'findings':r['findings'],
        'scope':'助手逐项对原文核查；不等于独立人审、整份绑定通过或Agent任务正确。'} for r in reviews]
    write_new(OUT/'formation-reviewed.public.json',reviewed)
    _read_public(ROOT)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams['font.sans-serif']=['Microsoft YaHei','SimHei'];plt.rcParams['axes.unicode_minus']=False
    fig,axes=plt.subplots(1,3,figsize=(13,4.8))
    colors=['#4971a7','#129d96'];labels=['QUOTE\n复制引用','REF\n选择编号']
    specs=[('整份草稿绑定 / 10槽',[groups[g]['bound'] for g in groups],10,['0/10','0/10']),
        ('局部引用定位 · 事后诊断',[groups[g]['posthoc_local_reference_matched']/groups[g]['posthoc_local_reference_count']*100 for g in groups],100,
         [f"{groups[g]['posthoc_local_reference_matched']}/{groups[g]['posthoc_local_reference_count']}" for g in groups]),
        ('实际总 token',[groups[g]['tokens'] for g in groups],60000,[f"{groups[g]['tokens']:,}" for g in groups])]
    for ax,(title,vals,cap,annotations) in zip(axes,specs):
        bars=ax.bar(labels,vals,color=colors,width=.5)
        ax.set_title(title,pad=15,fontsize=12);ax.set_ylim(0,cap*1.18)
        ax.bar_label(bars,labels=annotations,padding=7,fontsize=13)
        ax.spines[['top','right']].set_visible(False);ax.grid(axis='y',alpha=.15);ax.set_axisbelow(True)
    fig.suptitle('编号可以精确取回原文，但本轮整份经验形成仍失败',fontsize=16,fontweight='bold')
    fig.text(.5,.025,'5份公开指南 × 两组 × 两次；两组object均不符合约定。局部定位率不是内容或任务正确率。',ha='center',fontsize=10,color='#566479')
    fig.tight_layout(rect=(0,.08,1,.9));fig.savefig(OUT/'comparison.png',dpi=170);fig.savefig(OUT/'comparison.svg');plt.close(fig)
    print(json.dumps(comparison,ensure_ascii=False))

def finish():
    comparison=read(OUT/'comparison.public.json'); summary=read(OUT/'formation.public.json')
    checks=read(OUT/'checks-full/result.public.json'); ui=read(WORK/'ui-capture-v3/acceptance.json')
    assert checks['pytest_returncode']==checks['ruff_returncode']==0 and checks['root_databases_unchanged'] and ui['passed']
    assert not (OUT/'ui-capture').exists();shutil.copytree(WORK/'ui-capture-v3',OUT/'ui-capture')
    assert not (OUT/'ui-capture-initial').exists();shutil.copytree(WORK/'ui-capture',OUT/'ui-capture-initial')
    assert not (OUT/'ui-capture-selector-failure').exists();shutil.copytree(WORK/'ui-capture-v2',OUT/'ui-capture-selector-failure')
    q,r=[comparison['groups'][g] for g in ('QUOTE','REF')]
    table='| 指标 | QUOTE 复制引用 | REF 选择编号 |\n|---|---:|---:|\n'
    metrics=[('实际完成请求',[q['completed'],r['completed']]),('整份格式与引用绑定通过',[f"{q['bound']}/10",f"{r['bound']}/10"]),
        ('局部原文定位（事后诊断）',[f"{q['posthoc_local_reference_matched']}/{q['posthoc_local_reference_count']}",f"{r['posthoc_local_reference_matched']}/{r['posthoc_local_reference_count']}"]),
        ('原文清单支持（每组54项）',[q['semantic_statuses'].get('supported',0),r['semantic_statuses'].get('supported',0)]),
        ('原文清单矛盾',[q['semantic_statuses'].get('contradicted',0),r['semantic_statuses'].get('contradicted',0)]),
        ('原文清单遗漏',[q['semantic_statuses'].get('omitted',0),r['semantic_statuses'].get('omitted',0)]),
        ('原文清单待核',[q['semantic_statuses'].get('uncertain',0),r['semantic_statuses'].get('uncertain',0)]),
        ('子句引用支持（含缺引用的object）',[f"{q['citation_statuses'].get('supported',0)}/{q['citation_clause_denominator']}",f"{r['citation_statuses'].get('supported',0)}/{r['citation_clause_denominator']}"]),
        ('总token',[q['tokens'],r['tokens']]),('已知费用估算/元',[q['estimated_cost_cny'],r['estimated_cost_cny']]),
        ('请求耗时合计/秒',[round(q['elapsed_seconds'],3),round(r['elapsed_seconds'],3)])]
    for label,values in metrics:table+=f'| {label} | {values[0]} | {values[1]} |\n'
    failed=[]
    for row in read(OUT/'semantic-review.public.json')['records']:
        for item in row['items']:
            if item['status']!='supported':failed.append(f"- {row['slot_id']} / {item['id']} / {item['status']}：{item.get('reason',item.get('rationale','详见逐项JSON'))}")
    report=f'''# 2026-11-26：固定证据编号形成实验

今日未跳过，预登记20次真实形成请求全部完成，没有接口失败或重试。两组整份草稿都0/10通过，本轮没有证明沉淀收益，也不能发布这些草稿。已新增证据编号回填模块与原应用只读页面，实际失败与程序检查分别保存。

{table}

## 发生了什么

20份输出都把顶层object写成字符串，程序要求它是同时包含text和evidence的子句。另有r2-t000062-REF输出9条规则，超过8条上限。共同提示虽说每个子句需正文和证据，但列举condition/action/exception时漏列object，也没有给出object具体结构；这可能促成模型误解，尚未做因果验证。离线结构检查能拒绝错误，不证明真实模型会遵循结构。预检使用人为构造的正确格式，覆盖了传输和预算，不覆盖模型格式服从性。

为了定位下游问题，另做不修补输出的局部检查：QUOTE的138处引用中135处唯一匹配；两次“the problem list”在原文出现两处，一次漏抄investment反斜杠。REF的185个实际编号均映射到原版本原位置，没有未知ID。这个事后检查暂不考虑错误object，只用于分离失败原因，不能把整份0/10改成成功。REF引用条数更多，且可回填整行；不是等长等数引用的纯字符准确率比较。

## 内容与费用怎样核查

27条原文清单每组重复两次共54项，108项均已逐项记录。引用语义另逐个非空object/condition/action/exception检查：没有证据的20个object计unsupported；null condition不计引用子句分母。每组引用子句数量不同，必须连分母报告。依据完整原文与模型实际选择的证据，记录支持、矛盾、遗漏、待核，待核不通过。这是开发助手核查，不是独立专家审核、ALCE官方AutoAIS或公开任务成绩。初评原文件保留，后续若改判必须另存版本。

两组共同deepseek-flash、temperature0、thinking disabled、3000输出上限、相同完整原文与编号信息。20次共106374token，已知空闲价估算0.12607766元，未知用量0；是usage估算而非账户账单。响应只返回deepseek-flash别名；官方当日映射V4.1-Flash-1017，不能声称锁定服务端权重。缓存命中和网络耗时不能归因于机制收益。REF总token变化{(r['tokens']/q['tokens']-1)*100:+.2f}%，没有节省结论。昨天输入格式不同，不能跨天比较并把差异归因于引用方式。

## 数据、论文和实际实现

沿用已登记LongMemEval-V2公开enterprise轨迹中的5份完整指南，固定来源提交f152293e235517d504809563c833d7190b8c713b。5份今日全部是开发回归，不是新未见任务；两次重复仍只有5个独立来源。不是LongMemEval官方完整答题协议。原文、来源元数据、请求和冻结哈希本机保留；官方答案/评分标签未输入模型。每组相同完整片段，按原行和900字符上限拆分，拼接逐字等于原文。

复核ALCE 2305.14627v2及作者提交246c476a4edfc564266b7346b6e29ef4861ae937。借鉴编号选择、程序取回原文与语义检查分开；项目增加来源版本、哈希、字符范围和权限校验。ALCE此前已读，本轮是针对现有故障重新核对；未复现其三套问答基准/NLI评分器，不借用作者成绩。详见papers-20261126.md。

新增workflow_evidence_refs.py、独立run_memory_research_v11_evidence_refs.py、workflow_reference_ui.py及三个对应测试文件，只在integration_ui增加入口。原RAG、正式卡片、数据库、旧索引和历史课堂材料不变。代码模块可运行不等于草稿形成成功。全量隔离检查{checks['junit_counts']['passed']}通过、1项因Windows不允许创建测试符号链接跳过；Ruff通过，5个根数据库及侧文件哈希未变。程序测试不是研究效果分数。

## 配对结果与失败

完整绑定的10对均两组失败。按清单的整份支持配对：{json.dumps(comparison['paired_checklist_categories'],ensure_ascii=False)}。这些诊断不覆盖实际Agent采用或任务完成，不能声称显著优势。逐来源两次记录见comparison.public.json，引用逐条依据见semantic-review.public.json。

{chr(10).join(failed) if failed else '固定清单无非支持项；仍须保留格式失败与引用问题。'}

## 本轮决定与下一版

不推广本轮策略，不修补后伪装为成功，不依据本批结果自动发布知识。保留局部编号定位实现作为待验证组件。下一版只修共同形成接口：明确顶层object的text/evidence结构，给两组等价的结构示例，再单独预登记真实配对；先用本轮真实错误做负面检查。不要自动为没有证据的object编造引用，不扩大证据窗口来凑支持。内容层继续检查“not_established否认已知条件”等错误。新的共同格式修复不能算知识沉淀带来的正确率收益。

## 查看与复现

启动原项目 `streamlit run app.py`，在知识库工作区查看“引用抄写与固定编号”。截图是已保存结果回放，不是截图时模型调用。本轮失败也在页面显示；没有隐藏分母或补造草稿。`prepare/preflight/run`只能用于另一个明确的新版本，旧输出有保护，不删除后重跑。`summarize`仅复核已归档结果并另存检查点。实际20请求、输入、预算均在runtime/memory_research/mr-v11/20261126-evidence-refs-v1；共享包不带密钥、全量数据、数据库或模型。

首次截图脚本在组别切换后未等到页面完成更新，REF选项超时；第二次等待选择器匹配了两个表格单元格而失败。两次失败记录保留在ui-capture-initial和ui-capture-selector-failure。只修改截图等待条件后重新检查两组，未改页面、模型输出或分数。昨日结果误存为JSON字符串的Markdown没有被覆盖；新增results-20261125-readable.md供阅读，数值未改。GitHub同步以github-sync.public.json的真实回执为准。
'''
    new_text(ROOT/'docs/memory-research-mr11/results-20261126.md',report)
    latest=ROOT/'docs/research-latest.md'
    new_text(OUT/'research-latest.before.md',latest.read_text(encoding='utf-8'))
    latest.write_text('''# 最新研究成果

2026-11-26：20次真实经验形成请求完成。QUOTE/REF整份绑定均0/10；共同object格式错误。事后局部引用定位135/138与185/185，不能替代整份成功或任务效果。106374token，估算0.12607766元；未发布卡片。

- [本轮结果与具体失败](memory-research-mr11/results-20261126.md)
- [预登记协议](memory-research-mr11/evidence-refs-protocol-20261126.md)
- [论文适配依据](memory-research-mr11/papers-20261126.md)
- [对照图](../artifacts/memory_research/mr-v11/20261126-evidence-refs-v1/comparison.png)
- [实际失败页面](../artifacts/memory_research/mr-v11/20261126-evidence-refs-v1/ui-capture/REF-summary.png)
- [逐项语义检查](../artifacts/memory_research/mr-v11/20261126-evidence-refs-v1/semantic-review.public.json)
- [昨日报告可读副本](memory-research-mr11/results-20261125-readable.md)

原Agent与正式知识不变。本轮定位组件已实现，但经验形成仍失败，尚无任务正确率、实际采用或效率收益证明。原始结果与课堂材料保留；同步状态以本轮github-sync.public.json为准。
''',encoding='utf-8')
    acceptance={'at':utc_now(),'kind':'engineering_pass_formation_failed',
        'public_calls':20,'complete_agent_runs':0,'official_task_accuracy':None,'new_cards_published':0,
        'pytest':checks['junit_counts'],'ruff_passed':True,'root_databases_unchanged':True,
        'input_and_source_audit_passed':True,'whole_drafts_passed':0,'whole_drafts_denominator':20,
        'semantic_review_kind':'development_assistant_not_independent_human',
        'actual_ui_replay_passed':True,'decision':comparison['decision'],
        'unresolved':['Root object shape adherence','One nine-rule output','Unsupported/missing citation semantics','Task adoption and effect unmeasured']}
    write_new(OUT/'acceptance.public.json',acceptance)
    experiment.Formation(ROOT).verify()
    print(json.dumps(acceptance,ensure_ascii=False))

if __name__=='__main__':
    {'analyze':analyze,'finish':finish}[sys.argv[1]]()
