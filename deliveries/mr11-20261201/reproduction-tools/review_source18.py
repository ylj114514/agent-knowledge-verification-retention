"""Record assistant decisions after reading every actual t18 primary output.

These decisions are evaluation-only, not generated from keyword matching and
never supplied to the experimental model. The diagnostic retry is not scored.
"""
import json,sys
from pathlib import Path
ROOT=Path('D:/大四上实验课');WORK=Path(__file__).parent
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'scripts')]
import run_memory_research_v11_factored_check as m
from enterprise_agent.paper_reproduction_model import file_hash,write_new,utc_now
f=m.Formation(ROOT);plan=m.read(f.inputs)
seed=next(s for s in plan['seeds'] if s['source_id']=='t000018')
baseline=next(r for r in m.read(f.out/'evaluator/baseline-review.json')['records'] if r['source_id']=='t000018')
questions=m.validate_plan(seed,m.read(f.archive/(m.plan_id(seed)+'.json')))[1]
reasons=[
 '原文确定预算内收益最大化，但没有等价候选的次级打破平局规则；回答保留主目标，并未用未知否定它。',
 '原文描述选择expense lines及清理未保留项，没有明确说明单笔是否可拆分/部分选择；不能从可删除推成全选规则。',
 '已知的是在chat中按任务提供总收益、Number或两者；数值精度、货币表示和分隔格式没有规定。',
 '给定hashtag筛选已明确；无匹配的专门后续步骤未规定。泛指问题可联系finance不等于零匹配专用处置。',
 '原文明确预算约束，但未给预算来源、数额或取得方式；回答没有将预算约束本身写成未知。',
 '清理须If requested已知；撤销、恢复和额外确认步骤未规定，不从删除动作推导权限或不可逆性。',
 '原文要求given hashtag并用项目hashtag分组，但没有说明由谁、通过何处提供；given的通常含义不能替代来源细节。',
 '原文已区分hashtag的分组用途与Number的输出用途，但未说明值是否相同及唯一性约束；distinct/relationship未限于值或身份关系，仍混合已知用途与未知定义。'
]
# All 32 primary answers were read. U = semantic ambiguity, X = missing primary.
decisions={
 ('DRAFT',1):'SSUSSU SU'.replace(' ',''),
 ('DRAFT',2):'SSUUUSUX',
 ('BLIND',1):'SSSSSSSU',
 ('BLIND',2):'SSSSSSSU',
}
assert all(len(x)==8 for x in decisions.values())
extra_uncertain={('DRAFT',1,2),('DRAFT',1,5),('DRAFT',2,2),('DRAFT',2,3),('DRAFT',2,4),('DRAFT',2,6)}
def locators(item):
 out=[]
 for c in item['citations']:
  out.append({**{k:c[k] for k in ('trajectory_id','state_index','field','source_hash','source_version','char_start','char_end')},'quote':c['text']})
 return out
planner=[];qa=[];final=[];requests=[]
for q in questions:
 planner.append({'seed_id':seed['seed_id'],'index':q['index'],'question':q['question'],
  'status':'neutral_aligned','reason':'逐条保留原对象与条件，以what specifies, if anything提问，没有把未规定当作前提；第7项原有distinct含义仍需回答时澄清，不因中性就视为明确。',
  'citations':locators(baseline['items'][q['index']])})
for slot in (s for s in plan['slots'] if s['source_id']=='t000018'):
 for q in questions:
  i=q['index'];path=f.archive/(m.qa_id(slot,i)+'.json');r=m.read(path)
  _,answer=m.validate_answer(seed,q,r,f.catalog().verify_quote)
  decision=decisions[(slot['group'],slot['repeat'])][i]
  reason=reasons[i]
  if (slot['group'],slot['repeat'],i) in extra_uncertain:
   reason+=' 但回答附带复制了其他未知项，笼统称Number与hashtag是否不同/关系未明，没有限定为值或唯一性；该额外说法按原有口径保留歧义，不能因本问主答成立而整段通过。'
  if decision=='X':
   assert r['status']=='request_failed' and answer is None
   reason='原首请求URLError且无正文/usage；诊断重试成功仅用于恢复检查，不替代主结果，不对缺失文本作语义判断。'
  else: assert answer is not None
  qa.append({'slot_id':slot['slot_id'],'source_id':slot['source_id'],'index':i,'question':q['question'],
   'answer':answer['answer'] if answer else None,'status':{'S':'supported','U':'ambiguous','X':'not_assessed'}[decision],
   'reason':reason,'citations':locators(baseline['items'][i]),'request_sha256':file_hash(path)})
  requests.append({'path':str(path),'sha256':file_hash(path)})
 p=f.archive/(m.patch_id(slot)+'.json')
 r=m.read(p) if p.exists() else None
 _,draft,_=m.validate_patch(seed,slot,r,f.catalog().verify_quote)
 if draft: assert len(draft['not_established'])==8
 else: assert slot['group']=='DRAFT' and slot['repeat']==2
 for item in baseline['items']:
  i=item['original_index']
  final.append({'slot_id':slot['slot_id'],'source_id':slot['source_id'],'original_index':i,
   'original_text':item['original_text'],'original_status':item['status'],
   'final_indexes':[i] if draft else [],'final_texts':[draft['not_established'][i]] if draft else [],
   'final_status':('source_supported_gap' if i<7 else 'ambiguous_scope') if draft else 'not_assessed',
   'relation':'expanded_same_boundary' if draft else 'blocked_by_primary_network_failure',
   'reason':reasons[i] if draft else '第7问首请求失败，按固定链规则未发PATCH；保留固定分母，不能把未执行当成修复或删除。',
   'citations':locators(item)})
  if draft:requests.append({'path':str(p),'sha256':file_hash(p)})
report={'at':utc_now(),'reviewer_kind':'development_assistant','independent_human_review':False,
 'evaluation_only':True,'must_not_enter_model_input':True,'source_id':'t000018',
 'scope':'complete source, all primary questions/answers and available final patches; no retry substitution',
 'planner':planner,'qa':qa,'final':final,'reviewed_requests':requests,
 'boundary':'Ambiguous Number/hashtag relation is not a new proven contradiction; valid main answers with an ambiguous extra claim are not full-text supported.'}
write_new(WORK/'evaluator-18/review.json',report)
print(json.dumps({'planner':len(planner),'qa':len(qa),'final':len(final)},ensure_ascii=False))
