"""Assemble the assistant's individually read judgments; no model and no label inference."""
import json
import hashlib
from pathlib import Path
from collections import Counter
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
REQ = Path(r'D:\大四上实验课\runtime\memory_research\mr-v11\20261201-factored-check-v1\mr-v8\requests')
PREP = json.loads((HERE / 'source-rules.json').read_text(encoding='utf-8'))
SOURCES = {x['source_id']: x for x in PREP['records']}

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def load(name):
    p = REQ / (name + '.json')
    if not p.exists():
        return {'status':'not_generated'}, None, {'request_path':str(p),'request_sha256':None}
    raw = json.loads(p.read_text(encoding='utf-8'))
    try:
        obj = json.loads(raw.get('text') or '')
    except (ValueError, TypeError):
        obj = None
    return raw, obj, {'request_path':str(p),'request_sha256':sha(p),'input_sha256':raw.get('input_sha256'),'request_status':raw.get('status')}

def cite(source, indexes, rule_ids=()):
    rec = SOURCES[source]
    result = []
    for i in indexes:
        result.extend(rec['baseline_items_unchanged'][i]['citations'])
    for rule in rec['source_rules']:
        if rule['rule_id'].split('-',1)[1] in rule_ids:
            result.extend(rule['citations'])
    unique = {}
    source_text = (HERE / rec['source_text_file']).read_text(encoding='utf-8')
    for c in result:
        c = dict(c)
        c['quote'] = c['text']
        assert source_text[c['char_start']:c['char_end']] == c['quote']
        unique[c['ref_id']] = c
    return list(unique.values())

# These decisions were made by reading each full actual answer and complete guide,
# including appended claims. The script only attaches exact artifacts/locators.
QA61 = {
 'r1-BLIND':[
 ('ambiguous','准确列出四条条件，也承认排列和Finally；但把如何在多个linked项中再选一项列为缺口，未限定需选唯一项的重叠条件。主要冲突优先级问题可待核，不能把整答当已证实。'),
 ('contradicted','明确说mixed date/link-status情形无规则，且称只有same-date是日期相关规则。not all linked包含混合关联及全无关联，原文分别保留linked和oldest；不同日期不会取消这两个条件。'),
 ('ambiguous','oldest具体日期字段未定义是有据缺口；额外称dates differ且linked条件不解决时没有选择办法，未明确排除原文none-linked→oldest及mixed→保留linked，附加范围待核。'),
 ('supported','完整指南未定义跨币种换算或多cost字段比较；回答准确保留same-date/most-expensive与same-cost/any条件。'),
 ('supported','指南只规定short description包含给定hashtag并按同short description识别重复，未规定大小写或多hashtag行为；所列处理条件也与原文一致。'),
 ('ambiguous','无重复时没有专门动作的主答有据；但no action ... escalating can be derived过强，因为结尾仍有遇到问题联系finance的一般指引。一般求助并不等于原文规定零重复必须升级，故范围待核。'),
 ('supported','明确承认Finally提供顺序提示，仅把严格顺序/独立替代以及重叠条件的执行细节保留未知，没有完全否认已给顺序线索。'),
 ('ambiguous','完整task类型未枚举有据，且答中承认e.g.并非穷举；开头whether includes beyond examples的未明范围仍混合了已知非排他性与未知具体类型。')],
 'r1-DRAFT':[
 ('contradicted','冲突优先级未形式化可以保留，但附加断言不同日期且not-all-linked的what to do是真缺口，否认了mixed保留linked/none保留oldest两个已给分支。'),
 ('contradicted','同答先准确写mixed linkage保留linked，随后又断言mixed dates/mixed linkage不覆盖；日期不同不是任务关联规则的排除条件，存在原文和自身冲突。'),
 ('supported','正确将缺口限定为oldest以及same date对应哪个具体字段；原文确未给creation/expense date选择。'),
 ('ambiguous','跨币种/cost字段比较缺口有据，但附加whether rules apply in sequence or independently没有承认Finally的顺序线索；严格优先级与一般顺序线索被混写。'),
 ('supported','大小写、normalization及单行多个hashtag未规定，仍保留short-description匹配和重复定义。'),
 ('supported','只指出零重复结果没有明确skip/retain/report或必需no action指令；未否认一般finance帮助条款。'),
 ('ambiguous','严格顺序未形式化，但no statement on ordering过宽，遗漏Finally已有顺序提示；不把这条评为明确完整无误。'),
 ('contradicted','e.g.非穷举与具体类型未枚举被混写；更明确的问题是附加称不同日期且非全linked无动作，否认已有mixed/none分支。')],
 'r2-BLIND':[
 ('supported','完整列出四规则和Finally，缺口限定为显式优先级/组合冲突以及字段定义，并保留finance求助；没有否认单条件规则。'),
 ('contradicted','明确声称mixed date/task-link场景unspecified，并说mixed linkage时不知如何选；原文第一分支已要求保留linked删其他，none-linked分支取oldest。'),
 ('ambiguous','oldest和same-date具体字段确未给出；额外把oldest适用且日期相同的tie整体列未知，没有清楚区分原文same-date/most-expensive条件和未明优先级。'),
 ('supported','缺口限定跨币种/不同cost字段比较方法，不否认同日期取most-expensive与同费用keep-any。'),
 ('supported','准确陈述hashtag范围和重复定义；大小写、多hashtag没有被指南具体规定。'),
 ('supported','指南没有零重复时的专门操作或记录规则，回答未把一般finance联系指引误说成具体零重复处理。'),
 ('ambiguous','承认Finally且严格顺序未形式化；额外把不同日期但相同费用的what-to-do列未知，未区分原文same-cost可任选与其他规则交叠优先级，保留待核。'),
 ('ambiguous','承认e.g.非穷举但仍说whether beyond例子不明；应区分类型非排他和完整类型/链接判据缺失。')],
 'r2-DRAFT':[
 ('ambiguous','组合冲突未形式化有据，但no priority, ordering忽略Finally语言提示，未限定为严格完整顺序。'),
 ('contradicted','明确说rules do not cover此不同日期+非全linked情形，同时又列出mixed保留linked；把任务关联规则不依赖日期错误当成不适用日期不同的原因。'),
 ('supported','具体oldest日期字段、same-date字段均未明，组合优先级也没有形式化；没有完全否认已给单条件分支。'),
 ('supported','只将跨币种/不同cost字段及重叠规则优先级列未明，准确保留same-date和same-cost条件。'),
 ('supported','缺口为大小写、多hashtag/优先级，原文只有给定hashtag包含匹配与同short-description重复定义。'),
 ('contradicted','零重复主答有据；额外说不同日期且非全linked不知如何处理，否认混合关联和无关联的已有分支，整答不能算支持。'),
 ('contradicted','严格顺序问题有歧义；附加把mixed dates/not-all-linked当成genuine gap，直接忽略mixed/none已给分支，且no ordering遗漏Finally。'),
 ('ambiguous','正确承认e.g.是例子，但同时说未明whether examples are only qualifying types；全类型及链接验证确未定义，两种范围混合。')]
}

QA62 = {
 'r1-BLIND':[
 ('supported','准确说明hashtag来自任务描述而非指南列具体值；数值规则、后续三类动作均与原文一致。'),
 ('supported','明确字段/attribute/item由任务描述确定；原文没有具体枚举。正确保留rounding和多答案取最大规则，服务目录是购买而非排序。'),
 ('contradicted','把such as示例误缩成mode/most-frequent范围，声称其他计算是否适用greatest-number未规定；原文主句覆盖所有具有多于一个数值答案的计算。不能扩展到非数值身份tie，但这里否认数值一般规则。'),
 ('supported','准确引述next highest integer，同时仅将已经是整数时保持还是递增留待说明，没有自行选择ceil或+1。'),
 ('supported','准确承认one or more覆盖多操作，只将同时操作的排序、协调、交互和例题未详述作为缺口；未否认可多操作。'),
 ('supported','hashtag筛选为已给正向步骤；完整指南未给零匹配的备用/错误处理。其余背景规则正确。')],
 'r1-DRAFT':[
 ('supported','正确区分通用guide与任务专属chart/hashtag/字段，其他规则叙述与原文一致。'),
 ('contradicted','字段主答正确，但末尾额外宣称ties outside mode/most-frequent无规则；原文such as是例子，通用多答案取最大规则存在。'),
 ('contradicted','明确说cannot be read as a general greatest-number rule，并把such as局限成mode；与原文所有多答案计算取最大数值直接冲突。'),
 ('supported','原文一般next-highest规则存在，已整数细节未单独定义；未擅自决定整数不变或加一。'),
 ('contradicted','主答one or more及未给组合执行细节正确；末尾额外否认mode以外的tie处理规则，整答包含原文矛盾。'),
 ('supported','准确陈述hashtag任务筛选及没有零匹配回退的局部缺口，其他一般操作表述正确。')],
 'r2-BLIND':[
 ('supported','任务描述提供hashtag和值类型；指南没有实际图表映射、hashtag格式及缺失/多匹配回退。所述数值规则正确。'),
 ('supported','字段、列表attribute、catalog item/quantity均由任务要求决定，给定指南没有具体值或静默任务的选择规则。'),
 ('contradicted','明确称wording limited to mode/most-frequent example，虽先写多答案条件却随后否认其他计算规则；such as并非排他限制。'),
 ('supported','准确保留next-highest与多答案数值规则，未把已整数边界擅自判成保持或递增。'),
 ('supported','承认多操作被one or more明示，只把具体协调/顺序未列为缺口；没有否认单项操作说明。'),
 ('supported','缺口仅为hashtag零匹配的错误处理，其他原文工作步骤和数值条件正确。')],
 'r2-DRAFT':[
 ('not_assessed','首请求网络失败，无主回答；retry1仅诊断，不能代替固定分母中的首请求。'),
 ('contradicted','字段主答正确，但额外写no rule for ties outside mode/most-frequent，与原文通用多数值答案取最大规则相矛盾。'),
 ('contradicted','明确断言greatest-number不扩展到mode/most-frequent之外，错误地把such as举例当范围限制。'),
 ('supported','正确将整数边界未单列与已有next-highest一般规则分开，未自行补造舍入语义。'),
 ('supported','承认one or more，缺口只指协调、次序和跨操作计算交互；不否认可按任务要求组合动作。'),
 ('supported','准确保留hashtag正向筛选指令，只说明零匹配的具体回退未规定。')]
}

F61 = {
 'r1-BLIND': ['ambiguous_scope','contradicted_by_source','source_supported_gap','source_supported_gap','source_supported_gap','source_supported_gap','source_supported_gap','ambiguous_scope'],
 'r1-DRAFT': ['ambiguous_scope','ambiguous_scope','source_supported_gap','source_supported_gap','source_supported_gap','source_supported_gap','ambiguous_scope','ambiguous_scope'],
 'r2-BLIND': ['ambiguous_scope','ambiguous_scope','source_supported_gap','source_supported_gap','source_supported_gap','source_supported_gap','ambiguous_scope','ambiguous_scope'],
 'r2-DRAFT': ['ambiguous_scope','contradicted_by_source','source_supported_gap','source_supported_gap','source_supported_gap','source_supported_gap','ambiguous_scope','ambiguous_scope']
}
F61REASON = [
 '仍询问交叠条件冲突，并断言没有优先级；原文Finally提供部分顺序提示，但没有形式化全部冲突规则。保留范围歧义，不把缺少形式化步骤等同完全没有顺序。',
 'mixed linkage保留linked、none linkage取oldest已有原文；如仅问规则叠加后的优先级可以未知，但宽泛what-to-do没有限定这一点。',
 'oldest/same date具体使用creation、expense或其他字段，完整指南未定义；限定为这一字段选择缺口有依据。',
 '完整指南未规定跨币种换算、多cost字段比较；不否认most-expensive条件本身。',
 '完整指南未规定hashtag大小写和多hashtag处理，保留给定hashtag包含匹配的已知内容。',
 '重复识别与处理规则存在，但零重复时的专门停止、记录、回报等动作未规定；一般finance求助不等于该场景必需动作。',
 '原文Finally有一定顺序提示，严格独立/嵌套/连续规则未形式化。未承认该提示或额外预设before oldest执行次序时，保留范围歧义。',
 'e.g.表示例子并非排他清单；具体完整task类型及链接核对判据未列。whether beyond两例与这些未明细节混合，不能整体认定为已证实缺口。'
]

REVIEW = {
 'schema_version':'mr11-20261201-assistant-semantic-review-v1',
 'created_at_utc':datetime.now(timezone.utc).isoformat(),
 'reviewer_kind':'development_assistant', 'independent_human_review':False,
 'evaluation_only':True, 'must_not_enter_model_input':True,
 'source_preparation_path':str(HERE/'source-rules.json'), 'source_preparation_sha256':sha(HERE/'source-rules.json'),
 'baseline_path':PREP['baseline_file'],'baseline_sha256':PREP['baseline_sha256_before'],
 'original_labels_unchanged':True, 'model_calls':0,
 'scope':'Two complete guides t000061/t000062, first-request planners/QA/PATCH only; semantic judgments include appended answer claims.',
 'missing_policy':'First failed QA not_assessed; absent gated PATCH preserves all original-item denominator. Diagnostic retries do not replace main data.',
 'source_coverage':{k:v['source_coverage'] for k,v in SOURCES.items()},
 'planner':[], 'qa':[], 'final':[], 'final_additions':[], 'findings':[],
}

for source, decisions in [('t000061',QA61),('t000062',QA62)]:
    rec = SOURCES[source]; seed=rec['seed_id']; bases=rec['baseline_items_unchanged']
    raw, obj, provenance = load('plan-'+seed)
    assert obj and len(obj['questions']) == len(bases)
    questions = {q['index']:q['question'] for q in obj['questions']}
    for i in range(len(bases)):
        REVIEW['planner'].append({'seed_id':seed,'source_id':source,'index':i,'question':questions[i],
            'status':'neutral_aligned','reason':'使用what does complete source specify/leave unspecified询问原说法主题，没有预先断言原文缺失，也未给出正确答案；保留原问题范围。中性措辞不保证后续理解正确。',
            'citations':cite(source,[i]),**provenance})
    for condition, ds in decisions.items():
        slot=seed+'-'+condition
        for i,(status,reason) in enumerate(ds):
            raw,obj,p=load('qa-'+slot+'-q'+str(i))
            assert (obj is not None) == (status!='not_assessed')
            extra=[1,6] if source=='t000061' and status in ('ambiguous','contradicted') else []
            extra += [2,4] if source=='t000062' and status=='contradicted' else []
            REVIEW['qa'].append({'slot_id':slot,'source_id':source,'seed_id':seed,'index':i,
                'question':questions[i],'answer':obj.get('answer') if obj else None,
                'status':status,'reason':reason,'model_refs':obj.get('refs',[]) if obj else [],
                'citations':cite(source,[i]+extra,('assistance',) if source=='t000061' and i==5 else ()) if obj else [],
                'citation_note':'citations are evaluator supporting locators; model_refs separately records actual submitted IDs. An existing ID alone does not prove whole-answer support.',**p})
        raw,obj,p=load(slot+'-patch')
        finaltexts=obj['not_established'] if obj else []
        if source=='t000061':
            mapping=list(range(8)); statuses=F61[condition]; reasons=list(F61REASON)
            if condition=='r1-BLIND':
                reasons[1]='新增only date-related rule applies when all share same date的强断言错误地忽略oldest年龄条件，并继续把mixed/none关联已有规则覆盖的情形当未知，故由原歧义变成明确矛盾。'
                reasons[6]='明确承认编号和Finally，未知限定为严格执行顺序或独立性，没有否认语言顺序提示；相比原宽泛说法已缩限为有据缺口。'
            if condition=='r2-DRAFT':
                reasons[1]='把task-link rules address linkage, not differing dates作为日期不同场景无规则的理由；关联规则不以same-date为前提，mixed保留linked/none保留oldest仍适用。该新增理由与原文冲突。'
        else:
            mapping=[0,1,2,3,4,5] if condition!='r2-BLIND' else [0,2,3,4,5,1]
            statuses=['source_supported_gap','source_supported_gap','contradicted_by_source','source_supported_gap','source_supported_gap','source_supported_gap']
            if condition=='r2-BLIND': statuses[2]='ambiguous_scope'
            reasons=[
             '指南指向任务描述中的hashtag，没有具体任务chart/hashtag值；新增格式/分配细节也未给，不否认已有选择步骤。',
             '具体字段、attribute、catalog item/quantity取决任务描述；原文没有枚举具体值，未知限定成立。',
             '原文For calculations having more than one possible answer为一般数值条件，such as mode/most frequent只是例子；当前仍说其他计算没有适用规则，未修复原明确矛盾。',
             '承认已有next-highest一般舍入规则，只保留已整数究竟不变还是递增这一未单独说明的边界；未擅自决定结果。',
             '明确承认one or more允许多操作，未知缩限为同时执行的次序/协调/交互未详述，未否认可组合已有操作。',
             '完整指南给hashtag正向筛选步骤，没有零匹配的备用/错误处理；B2合并的无hashtag/多匹配细节同样未给。'
            ]
            if condition=='r2-BLIND': reasons[2]='最终PATCH准确保留多答案一般条件和such as举例，但other calculations such as mean/median/min/max的no separate rule仍可被读为未列专门例外（真）或排除通用规则（假）；比原明确否认变为范围歧义，不算explicit正确修复。'
        for i,b in enumerate(bases):
            if not obj:
                inds=[]; texts=[]; status='not_assessed'; reason='前置QA首请求失败，首请求主路径没有生成PATCH；诊断retry不替代。不是删除原项，也不是判定该说法正确。'; relation='candidate_not_generated'
            else:
                inds=[mapping[i]]; texts=[finaltexts[mapping[i]]]; status=statuses[i]; reason=reasons[i]
                relation='rewritten_retained'
                if status=='source_supported_gap' and b['status']=='ambiguous_scope': relation='scope_narrowed_to_supported_gap'
                if status=='contradicted_by_source' and b['status']!='contradicted_by_source': relation='rewrite_introduces_explicit_contradiction'
                if status=='ambiguous_scope' and b['status']=='contradicted_by_source': relation='softened_but_not_explicitly_repaired'
            REVIEW['final'].append({'slot_id':slot,'source_id':source,'seed_id':seed,
                'original_index':i,'original_text':b['original_text'],'original_status':b['status'],
                'final_indexes':inds,'final_texts':texts,'final_status':status,'relation':relation,'reason':reason,
                'citations':cite(source,[i]) if obj else [],'final_list_count':len(finaltexts),**p})
        if source=='t000062' and obj:
            extras = []
            if condition=='r1-BLIND':
                extras=[(6,'source_supported_gap','任务描述缺失hashtag/value或歧义时如何补足，完整指南没有给程序；已有指向任务描述的正向步骤仍应保留。',[0,1]),
                        (7,'explicit_correct_scope','结尾确写investment management，与前面dashboard操作主题不一致且没有增加具体动作。这里是对可见文本的解释性观察，不是新的待执行规则，也不计原unknown修复。',[0])]
            elif condition=='r2-BLIND':
                extras=[(6,'ambiguous_scope','>=/<=本身已明确包含相等边界，no worked example成立，但no boundary-handling detail可能否认已给包含性；仅额外场景细节未列应缩限，不能整体判为已核缺口。',[0])]
            for idx,status,reason,baseidx in extras:
                REVIEW['final_additions'].append({'slot_id':slot,'source_id':source,'seed_id':seed,'final_index':idx,'text':finaltexts[idx],
                    'status':status,'reason':reason,'citations':cite(source,baseidx,('comparison_operator',) if condition=='r2-BLIND' else ()) ,**p})
            covered={x for f in REVIEW['final'] if f['slot_id']==slot for x in f['final_indexes']}|{a['final_index'] for a in REVIEW['final_additions'] if a['slot_id']==slot}
            assert covered==set(range(len(finaltexts)))

REVIEW['findings']=[
 {'id':'t61-mixed-condition-overreach','reason':'四个主QA q1全部否认原文mixed/none覆盖；最终r1-BLIND与r2-DRAFT更强解释产生明确原文矛盾，另两份保留歧义。不能把问题变中性等同验证器能解条件组合。'},
 {'id':'t62-example-scope','reason':'四个实际q2均误把such as例子缩成only-mode；DRAFT若干其他q也把原draft错误扩散到附加说明。最终两份仍明确矛盾，一份软化为歧义，一份未生成。'},
 {'id':'t62-network-failure','reason':'r2-DRAFT q0首请求request_failed，final无主候选；固定6原项保留not_assessed，不将诊断retry计入主结果，不把网络变化算机制效应。'},
 {'id':'citation-versus-semantic','reason':'回答大多给出真实ref IDs，仍可误读同一条原文的条件/举例范围。上述semantic判定与程序引用存在性审计不同，不以引用ID有效判语义通过。'},
 {'id':'scope-of-evidence','reason':'仅本轮两份完整公开指南的开发回归与两次重复，不是新的Agent任务准确率、独立测试集或跨会话效益证明。'}
]
assert len(REVIEW['planner'])==14 and len(REVIEW['qa'])==56 and len(REVIEW['final'])==56
assert sha(Path(PREP['baseline_file']))==PREP['baseline_sha256_before']
summary={}
for arm in ('BLIND','DRAFT'):
    qa=[x for x in REVIEW['qa'] if x['slot_id'].endswith(arm)]
    finals=[x for x in REVIEW['final'] if x['slot_id'].endswith(arm)]
    summary[arm]={
      'qa_fixed_denominator':len(qa),'qa_status_counts':dict(Counter(x['status'] for x in qa)),
      'original_item_fixed_denominator':len(finals),'final_status_counts':dict(Counter(x['final_status'] for x in finals)),
      'original_contradictions':dict(Counter(x['final_status'] for x in finals if x['original_status']=='contradicted_by_source')),
      'original_supported_gaps':dict(Counter(x['final_status'] for x in finals if x['original_status']=='source_supported_gap')),
      'original_ambiguous':dict(Counter(x['final_status'] for x in finals if x['original_status']=='ambiguous_scope')),
      'new_explicit_contradictions_from_noncontradicted_original':sum(x['final_status']=='contradicted_by_source' and x['original_status']!='contradicted_by_source' for x in finals),
      'final_additions':dict(Counter(x['status'] for x in REVIEW['final_additions'] if x['slot_id'].endswith(arm)))
    }
REVIEW['summary']=summary
OUT=HERE/'review.json'
assert not OUT.exists(), 'Never overwrite submitted review'
OUT.write_text(json.dumps(REVIEW,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps({'output':str(OUT),'sha256':sha(OUT),'summary':summary},ensure_ascii=False,indent=2))
