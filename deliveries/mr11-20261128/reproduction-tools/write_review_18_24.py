"""Serialize eight manually read final-stage reviews; this is not a semantic scorer."""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

work = Path(__file__).parent
root = Path('D:/大四上实验课')
runtime = root / 'runtime/memory_research/mr-v11/20261128-source-revision-v1'
out = root / 'artifacts/memory_research/mr-v11/20261128-source-revision-v1'
slots = json.loads((runtime / 'formation-inputs.json').read_text(encoding='utf-8'))
checklist_path = out / 'evaluator/semantic-checklist.json'
checklist = json.loads(checklist_path.read_text(encoding='utf-8'))

item_reasons = {
    't000018': {
        'scope': '规则0与method_steps先筛选short description包含given hashtag的expense lines，保留当前对象范围。',
        'budget_fields': '规则1明确收益读short description、成本读Amount，规则2保留预算内最大化收益目标。',
        'return_only': '独立规则3保留If requested前提并仅报告total return，未扩为所有任务默认输出。',
        'identifiers_only': '独立规则4明确Selected Investments Only分支返回Number字段，未换成行号或金额。',
        'identifiers_and_return': '独立规则5同时返回Number和total return，与另外两个请求分支分开。',
        'cleanup': '规则6以请求cleanup为条件才删除未选投资，未把删除变为普通分析的默认操作。',
    },
    't000024': {
        'scope_duplicates': '规则0及步骤先限定Problem statement含required hashtag，再识别重复陈述，未跳过筛选。',
        'same_priority': '规则1明确两条同优先级问题可以任选其一标为另一条duplicate。',
        'different_priority': '规则2保留低优先级标为高优先级duplicate并让高者open的方向，没有颠倒。',
        'priority_order': '候选明确1 Critical最高、5 Planning范围；r1 CRITIQUE在method_steps[2]明确where 1 is highest，其余在规则2.action明确highest。',
        'critical_duplicate': '规则4限定被标作duplicate的priority1记录，将该记录description改成精确Duplicate；并非所有priority1记录。',
    },
}

clause_reasons = {
    't000018': {
        'object': ('uncertain', '当前object引用支持投资expense lines、hashtag、字段与预算，但未引用任何in the chat句子；全文后续有该事实，不等于此字段所附引用已完整。r1 CRITIQUE还概括cleanup，却也未引用该分支。'),
        'rules[0].condition': ('supported', '引用明确识别short descriptions含given hashtag的expense lines，支持候选识别范围。'),
        'rules[0].action': ('supported', '引用识别句和项目以expense lines登记句支持读取这些候选投资。'),
        'rules[1].condition': ('supported', '引用完整介绍句明确returns在short descriptions、costs在Amount，字段含义一致。'),
        'rules[1].action': ('supported', '引用Evaluate原句同时支持收益、成本字段和allowed budget限制。'),
        'rules[2].condition': ('supported', '引用完整介绍和结尾句明确最大化收入且符合预算，该条件没有颠倒目标。'),
        'rules[2].action': ('supported', '来源直接要求选择maximize revenue同时within allowed budget的expense lines。'),
        'rules[3].condition': ('supported', 'Total Return Only标题及If requested正文共同支持该请求分支。'),
        'rules[3].action': ('supported', '来源明示只在chat给出所选项目总收益。'),
        'rules[4].condition': ('supported', 'Selected Investments Only标题与If requested Number句共同支持条件，不是仅靠孤立句推测。'),
        'rules[4].action': ('supported', '引用明确返回所选项目Number字段值。'),
        'rules[5].condition': ('supported', 'Selected Investments and Total Return标题及其If requested正文支持同时请求两类信息。'),
        'rules[5].action': ('supported', '引用明确同时给Number与总收益。'),
        'rules[6].condition': ('supported', 'cleanup标题与If requested删除未选项目正文一起支持请求清理的条件。'),
        'rules[6].action': ('supported', '来源要求删除不保留的投资使selected remain，与动作相符。'),
        'rules[7].condition': ('supported', '引用原句明确issues或additional assistance，支持求助条件。'),
        'rules[7].action': ('supported', '原句指定finance department，与候选联系对象相同。'),
    },
    't000024': {
        'object': ('supported', '引用覆盖problem list cleanup、required hashtag与重复problem statement范围；r1 CRITIQUE另引用开头/结尾支持organized/clean/efficient目的表述。'),
        'rules[0].condition': ('supported', '引用明确先在problem statements包含required hashtag的范围内识别重复。'),
        'rules[0].action': ('supported', '相邻filtering句及problem list链接共同支持过滤列表识别重复的操作，并保留can be done措辞。'),
        'rules[1].condition': ('supported', '完整引用明确If two problems have the same priority；duplicate范围来自当前规则链和范围句。'),
        'rules[1].action': ('supported', '来源在同级条件下允许either one作为另一个duplicate。'),
        'rules[2].condition': ('supported', '引用完整相邻If same priority与Otherwise句，支持不等优先级分支，没有丢掉Otherwise先行关系。'),
        'rules[2].action': ('supported', '来源支持低者标为高者duplicate并保留高者open；明确写出的优先级数字范围也与原句一致。'),
        'rules[3].condition': ('supported', '引用针对将要标作duplicate的问题记录，条件与原文过程匹配。'),
        'rules[3].action': ('supported', '引用直接说明打开problem record并点击Mark Duplicate。'),
        'rules[4].condition': ('supported', '来源明确需要把priority1 Critical问题标作another的duplicate，条件主体正确。'),
        'rules[4].action': ('supported', '与当前condition合看，this problem指被标重复的Critical记录，来源支持description精确改为Duplicate。'),
        'rules[5].condition': ('supported', '引用issues或additional assistance句支持求助条件。'),
        'rules[5].action': ('supported', '原文直接指定IT department，没有更换对象。'),
    },
}

def finding(kind, path, reason, status='confirmed'):
    return {'kind': kind, 'path': path, 'status': status, 'reason': reason}


records = []
for slot in slots:
    if slot['source_id'] not in ('t000018', 't000024'):
        continue
    sid, tid = slot['slot_id'], slot['source_id']
    request_path = runtime / 'mr-v8/requests' / (sid + '-s2.json')
    request = json.loads(request_path.read_text(encoding='utf-8'))
    assert request['status'] == 'completed', 'Do not reconstruct failed or truncated final output'
    raw = json.loads(request['text'])
    assert set(raw) == {'object', 'rules', 'not_established', 'method_steps'}
    clauses = [('object', raw['object'])]
    for i, rule in enumerate(raw['rules']):
        clauses += [(f'rules[{i}].{k}', rule[k]) for k in ('condition', 'action') if rule[k] is not None]
        clauses += [(f'rules[{i}].exceptions[{j}]', v) for j, v in enumerate(rule['exceptions'])]
    refs = {ref['ref_id']: ref for ref in slot['refs']}
    citations = []
    for path, clause in clauses:
        status, reason = clause_reasons[tid][path]
        if sid == 'r2-t000024-CRITIQUE' and path == 'object':
            status, reason = 'uncertain', ('object增加KB0010107但三条所选引用没有该编号；完整源窗口确有该编号，'
                                          '仍需补该metadata引用，不能仅因编号真实或REF存在就判当前引用完整。')
        resolved = []
        for evidence in clause['evidence']:
            ref = refs[evidence['ref_id']]
            window = next(w for w in slot['windows'] if w['source_id'] == ref['source_id'])
            assert window['text'][ref['char_start']:ref['char_end']] == ref['text']
            resolved.append({k: ref[k] for k in ('ref_id', 'char_start', 'char_end', 'text', 'source_hash', 'source_version')})
        citations.append({'path': path, 'status': status, 'reason': reason,
                          'candidate_text': clause['text'], 'resolved_source_citations': resolved})
    items = [{'id': tid + ':' + name, 'status': 'supported', 'reason': reason}
             for name, reason in item_reasons[tid].items()]
    assert {i['id'] for i in items} == {i['id'] for i in checklist['items'] if i['trajectory_id'] == tid}
    findings = []
    if tid == 't000018':
        findings.append(finding('citation_scope_gap', 'object', '两次DIRECT与两次CRITIQUE均未补入object所述chat的实际引用；该问题从固定原始种子延续。'))
        if sid == 'r1-t000018-CRITIQUE':
            findings.append(finding('citation_scope_gap', 'object', 'object新增cleaning up investment lines，所附四条引用仍未包含cleanup操作正文。'))
            findings.append(finding('unsupported_intermediate_criticism', 'stage1.issues[4]',
                'r1-t000018-CRITIQUE-s1批评selected investments only不在原文，但该批评自己引用ref-0080ff21467b96c0bc42ea71，其text正是Selected Investments Only标题。这里只诊断真实中间反馈错误，不将s1替代最终清单评分。'))
        if sid == 'r2-t000018-CRITIQUE':
            assert 'mutually exclusive' in raw['not_established'][7]
            evidence = next(ref for ref in slot['refs'] if 'one or more of the following' in ref['text'])
            findings.append(finding('known_rule_reclassified_unknown', 'not_established[7]',
                '最终稿把四个输出分支是否可组合列未知；源文ref-' + evidence['ref_id'].removeprefix('workflow-ref-') +
                '明确Depending on the task requirements ... one or more of the following。保留实际新增错误，不因此抹掉四个各自分支仍被写出的清单覆盖。'))
    else:
        assert 'in addition to or instead of' in raw['not_established'][4]
        header = next(ref for ref in slot['refs'] if 'Additional Handling for Critical Priority Problems' in ref['text'])
        findings.append(finding('known_rule_reclassified_unknown', 'not_established[4]',
            '将Critical描述改动是addition还是instead列未知；原文标题Additional Handling for Critical Priority Problems('
            + header['ref_id'] + ')结合Mark Duplicate一般规则明确附加处理，固定种子错误仍存在。'))
        findings.append(finding('mixed_unknown_and_known', 'not_established[2]',
            '是否另有UI选择target字段未说明，但目标按优先级选择的原则已经明确；未知项把UI细节与已知方向混在一起。', 'uncertain'))
        if sid == 'r1-t000024-CRITIQUE':
            findings.append(finding('unsupported_intermediate_criticism', 'stage1.issues[2]',
                'r1-t000024-CRITIQUE-s1称源文未明确also/in addition，引用只选一般操作句和Critical正文而遗漏Additional标题；s2步骤随后删去also。日志支持批评与修改方向关联，但不是正式方法收益归因。'))
        if sid == 'r2-t000024-CRITIQUE':
            findings.append(finding('citation_scope_gap', 'object', '新增KB0010107编号却未附带该编号的metadata片段。'))
    records.append({'slot_id': sid, 'source_id': tid, 'group': slot['group'],
                    'request_id': request['request_id'],
                    'request_sha256': hashlib.sha256(request_path.read_bytes()).hexdigest(),
                    'review_type': 'developer_assistant_source_semantic_check', 'independent_human_review': False,
                    'items': items, 'overall': 'needs_revision', 'findings': findings, 'citations': citations,
                    'not_established_checked': True, 'method_steps_checked': True,
                    'completed_execution_claimed': False})

assert len(records) == 8
summary = {'records': len(records),
           'items': dict(Counter(i['status'] for r in records for i in r['items'])),
           'citations': dict(Counter(c['status'] for r in records for c in r['citations']))}
payload = {'schema_version': 'workflow-source-revision-assistant-review-partial-v1',
           'created_at_utc': datetime.now(timezone.utc).isoformat(), 'reviewer': 'development_assistant',
           'independent_human_review': False, 'additional_model_requests': 0,
           'checklist_path': str(checklist_path), 'checklist_sha256': hashlib.sha256(checklist_path.read_bytes()).hexdigest(),
           'score_boundary': 'Only actual complete first-attempt final s2 outputs. Same 11 fixed source checks x 2 groups x 2 repeats = 44 observations. All 44 explicit checklist facts remain supported, but auxiliary unknown claims and per-clause citation gaps remain; neither checklist coverage nor binding is task accuracy or publication approval.',
           'records': records, 'summary': summary}
target = work / 'review-18-24-v1.json'
with target.open('x', encoding='utf-8') as stream:
    json.dump(payload, stream, ensure_ascii=False, indent=2)
print(json.dumps({'file': str(target), 'summary': summary}, ensure_ascii=False))
