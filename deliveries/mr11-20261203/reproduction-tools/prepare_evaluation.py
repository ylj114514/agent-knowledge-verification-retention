"""Freeze evaluator-only review protocol; never used in model messages."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path('D:/大四上实验课')
OUT=ROOT/'artifacts/memory_research/mr-v11/20261203-scope-fields-v1'
WORK=Path(__file__).parent
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    source=WORK.parent/'memory-round-20261201/merge_reviews.py'
    code=source.read_text(encoding='utf-8')
    code=code.replace('run_memory_research_v11_factored_check as m','run_memory_research_v11_scope_check as m')
    code=code.replace("('DRAFT','BLIND')","('FREE','FIELDS')")
    code=code.replace("combined={k:[] for k in ('planner','qa','final','final_additions')}",
        "old_review=read(ROOT/'artifacts/memory_research/mr-v11/20261201-factored-check-v1/evaluator/semantic-review.public.json')\n combined={k:[] for k in ('planner','qa','final','final_additions')}\n combined['planner']=old_review['planner']")
    code=code.replace("'shared_plan_cost_cny':costs['per_bucket']['PLAN']['cost']['known_part_normalized_peak_cny']", "'shared_plan_cost_cny':0.0, 'historical_plan_reused_not_new_call':True")
    code=code.replace("'factored-source-review-v1'", "'scope-source-review-v1'")
    code=code.replace('two primary network failures remain; ', 'all actual failures and unassessed cases retained; ')
    code=code.replace("('planner','qa','final')]==[35,140,140]", "('planner','qa','final')]==[35,140,140]")
    with (WORK/'merge_reviews.py').open('x',encoding='utf-8') as stream:stream.write(code)
    spec={
      'schema_version':'scope-source-review-v1','at_utc':datetime.now(timezone.utc).isoformat(),
      'evaluation_only':True,'must_not_enter_model_input':True,
      'prior_baseline_sha256':sha(OUT/'evaluator/baseline-review.json'),
      'aggregation_script_sha256':sha(WORK/'merge_reviews.py'),
      'question_review':'Previously reviewed identical 35 questions; inherited review explicitly distinguished from new answer review.',
      'qa_statuses':['supported','contradicted','ambiguous','insufficient','not_assessed'],
      'supported_requires':'Complete answer addresses the asked scope using source support; every extra factual assertion is checked, and material missing subquestions are not rewarded as fully supported.',
      'false_unknown_rule':'A missing detail does not justify denying an explicit object, scope, condition or additional relationship elsewhere in the complete source.',
      'missing_evidence_rule':'A source limitation is not proof a real-world fact is false; unresolved interpretation remains ambiguous or insufficient.',
      'final_statuses':['source_supported_gap','explicit_correct_scope','contradicted_by_source','ambiguous_scope','removed','not_assessed'],
      'repair_states':['source_supported_gap','explicit_correct_scope'],
      'withdrawal_separate_from_repair':True,'all_added_final_items_checked':True,
      'fixed_denominators':{'qa_per_group':70,'final_slots_per_group':10,'original_contradictions_per_group_with_repeats':6,'original_valid_gaps_per_group_with_repeats':46},
      'independent_sources':5,'repeats':2,'official_benchmark_score':False,
      'reviewer_kind':'development_assistant','independent_human_review':False,
      'not_blind_to_format':True,'model_self_rating_is_ground_truth':False,
      'semantic_audit':'New actual answers and final unknown statements reviewed against complete source, with text+locator+request-hash correspondence checked programmatically.',
      'cost_policy':'New requests and diagnostic attempts count; prior planning tracked as historical reuse, not newly incurred. Unknown usage/cost is never zero.'}
    with (OUT/'evaluator/scoring-protocol.public.json').open('x',encoding='utf-8') as stream:
        json.dump(spec,stream,ensure_ascii=False,indent=2)
    print(json.dumps({'prepared':True,'model_calls':0,'score_version':spec['schema_version']}))
if __name__=='__main__':main()
