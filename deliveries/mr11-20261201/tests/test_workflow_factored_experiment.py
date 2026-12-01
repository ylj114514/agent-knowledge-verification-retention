"""No-network experiment checks: isolation, prerequisites, resume and denominators."""
import copy
import importlib.util
import json
import sys
from pathlib import Path

import pytest


def module():
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / "scripts"))
    spec = importlib.util.spec_from_file_location("factored_experiment_test", root / "scripts/run_memory_research_v11_factored_check.py")
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def fixture_plan(m, counts=(8, 7, 7, 7, 6)):
    from enterprise_agent.workflow_evidence_refs import build_evidence_refs, model_evidence_refs
    seeds = []
    for number, count in enumerate(counts):
        text = "Only inspect the selected group.\nMultiple selected rows may be combined.\n"
        windows = [{"source_id": "source-1", "trajectory_id": "t000018", "state_index": 3,
                    "field": "accessibility_tree", "char_start": 0, "char_end": len(text),
                    "text": text, "source_hash": "a" * 64, "source_version": "engineering-fixture"}]
        refs = build_evidence_refs(windows)
        clause = {"text": "Only inspect the selected group.", "evidence": [{"ref_id": refs[0]["ref_id"]}]}
        draft = {"object": clause, "rules": [{"condition": None, "action": clause, "exceptions": []}],
                 "method_steps": ["Read the current group."],
                 "not_established": [f"Unknown engineering fixture {i}." for i in range(count)]}
        seeds.append({"seed_id": f"fixture-{number}", "source_id": "t000018", "seed_text": json.dumps(draft),
            "windows": windows, "refs": refs,
            "source_content": {"source_windows": [{"source_id": "source-1", "fragments": model_evidence_refs(refs)}]}})
    return {"seeds": seeds, "slots": m.make_slots(seeds)}


def verifier(_):
    return {"source_integrity": True, "status": "matched"}


def formation(m, tmp_path):
    f = m.Formation(tmp_path)
    f.verify = lambda: None
    f.catalog = lambda: type("Catalog", (), {"verify_quote": staticmethod(verifier)})()
    return f


def response(rid, text, messages, *, failed=False):
    return {"request_id": rid, "status": "request_failed" if failed else "completed", "text": text,
            "input": {"messages": messages}, "error_type": "URLError" if failed else None,
            "actual_model_requests": 1, "usage": None, "billing_usage": {"status": "unknown"}}


def fixture_text(m, expected):
    content = json.loads(expected[1]["content"])
    if expected[0]["content"] == m.core.PLAN_SYSTEM:
        count = len(json.loads(content["seed_draft"])["not_established"])
        return json.dumps({"questions": [{"index": i, "question": f"What does the source say about fixture {i}?"} for i in range(count)]})
    if expected[0]["content"] == m.core.ANSWER_SYSTEM:
        return json.dumps({"answer": "Engineering source check fixture only.",
                           "refs": [content["source_windows"][0]["fragments"][0]["ref_id"]]})
    assert expected[0]["content"] == m.previous.PATCH_SYSTEM
    return json.dumps({"not_established": json.loads(content["seed_draft"])["not_established"]})


def test_seed_selection_uses_ids_not_quality_or_input_order():
    m = module()
    seeds = [{"source_id": "B", "seed_id": "z", "quality": "best"},
             {"source_id": "A", "seed_id": "b", "quality": "best"},
             {"source_id": "B", "seed_id": "a", "quality": "worst"},
             {"source_id": "A", "seed_id": "a", "quality": "worst"}]
    assert [(s["source_id"], s["seed_id"]) for s in m.select_seeds(seeds)] == [("A", "a"), ("B", "a")]
    selected = m.select_seeds(seeds)
    selected[0]["quality"] = "changed"
    assert seeds[-1]["quality"] == "worst"


def test_complete_pipeline_has_165_requests_and_independent_question_contexts(tmp_path):
    m = module()
    plan = fixture_plan(m)
    f = formation(m, tmp_path)
    calls = []
    def fake(rid, expected, budget, transport):
        calls.append((rid, expected))
        return response(rid, fixture_text(m, expected), expected)
    f.request_primary = fake
    f.execute_slots(plan, None, object())
    assert len(calls) == 165
    assert len({rid for rid, _ in calls}) == 165
    assert sum(rid.startswith("plan-") for rid, _ in calls) == 5
    assert sum(rid.startswith("qa-") for rid, _ in calls) == 140
    assert sum(rid.endswith("-patch") for rid, _ in calls) == 20
    for rid, messages in calls:
        content = json.loads(messages[1]["content"])
        if rid.startswith("qa-"):
            assert len(messages) == 2 and messages[0]["content"] == m.core.ANSWER_SYSTEM
            assert set(content) == ({"source_windows", "question", "seed_draft"} if "-DRAFT-" in rid else {"source_windows", "question"})
        elif rid.endswith("-patch"):
            assert messages[0]["content"] == m.previous.PATCH_SYSTEM
            qa = json.loads(content["source_check"])["question_answers"]
            assert len(qa) == len(json.loads(content["seed_draft"])["not_established"])
            assert all(set(row) == {"index", "question", "answer", "refs"} for row in qa)


def test_same_source_and_question_only_draft_field_differs():
    m = module()
    seed = fixture_plan(m, (2,))["seeds"][0]
    seed["evaluation_answer"] = "MUST_NOT_BE_EXPOSED"
    question = {"index": 0, "question": "Which source conditions apply?"}
    draft = m.core.answer_messages(seed, question, "DRAFT")
    blind = m.core.answer_messages(seed, question, "BLIND")
    assert draft[0] == blind[0]
    a, b = (json.loads(v[1]["content"]) for v in (draft, blind))
    assert a.pop("seed_draft") == seed["seed_text"] and a == b
    assert "MUST_NOT_BE_EXPOSED" not in json.dumps(draft + blind + m.core.planning_messages(seed))


@pytest.mark.parametrize("invalid", ['{"questions":[]}', '{"questions":[],"published":true}', 'not-json'])
def test_invalid_shared_plan_blocks_all_answers_and_patches(tmp_path, invalid):
    m = module()
    plan = fixture_plan(m, (2,))
    f = formation(m, tmp_path)
    calls = []
    def fake(rid, expected, budget, transport):
        calls.append(rid)
        return response(rid, invalid, expected)
    f.request_primary = fake
    f.execute_slots(plan, None, object())
    assert calls == [m.plan_id(plan["seeds"][0])]


def test_one_invalid_answer_blocks_only_its_patch_and_never_reasks_format(tmp_path):
    m = module()
    plan = fixture_plan(m, (2,))
    f = formation(m, tmp_path)
    target = plan["slots"][0]
    calls = []
    def fake(rid, expected, budget, transport):
        calls.append(rid)
        text = '{"answer":"bad reference","refs":["invented"]}' if rid == m.qa_id(target, 0) else fixture_text(m, expected)
        return response(rid, text, expected)
    f.request_primary = fake
    f.execute_slots(plan, None, object())
    assert len(calls) == 12  # One plan, eight independent QAs, three valid-chain patches.
    assert calls.count(m.qa_id(target, 0)) == 1
    assert m.qa_id(target, 1) in calls
    assert m.patch_id(target) not in calls


def test_saved_failed_primary_and_successful_retry_cannot_advance_plan(tmp_path):
    m = module()
    plan = fixture_plan(m, (2,))
    f = formation(m, tmp_path)
    f.archive.mkdir(parents=True)
    seed = plan["seeds"][0]
    rid, expected = m.plan_id(seed), m.core.planning_messages(seed)
    for value in (response(rid, None, expected, failed=True), response(rid + "-retry1", fixture_text(m, expected), expected)):
        (f.archive / (value["request_id"] + ".json")).write_text(json.dumps(value), encoding="utf-8")
    f.execute_slots(plan, None, lambda p: pytest.fail("Do not call model"))
    assert len(list(f.archive.glob("*.json"))) == 2


def test_resume_ignores_old_network_faults_and_stops_after_three_new_faults(tmp_path):
    m = module()
    plan = fixture_plan(m, (1, 1, 1, 1, 1, 1, 1))
    f = formation(m, tmp_path)
    old = {m.plan_id(s) for s in plan["seeds"][:3]}
    new_calls = []
    def fake(rid, expected, budget, transport):
        f._primary_new_in_call = rid not in old
        if rid not in old:
            new_calls.append(rid)
        return response(rid, None, expected, failed=True)
    f.request_primary = fake
    f.execute_slots(plan, None, object())
    assert new_calls == [m.plan_id(s) for s in plan["seeds"][3:6]]


def test_summary_keeps_twenty_denominator_and_unknown_plan_cost(tmp_path):
    m = module()
    plan = fixture_plan(m)
    f = formation(m, tmp_path)
    f.out.mkdir(parents=True)
    f.archive.mkdir(parents=True)
    f.inputs.write_text(json.dumps(plan), encoding="utf-8")
    seed = plan["seeds"][0]
    rid = m.plan_id(seed)
    value = response(rid, None, m.core.planning_messages(seed), failed=True)
    (f.archive / (rid + ".json")).write_text(json.dumps(value), encoding="utf-8")
    summary = f.summarize()
    assert summary["status"] == "partial" and len(summary["records"]) == 20
    assert summary["actual_model_requests"] == summary["unknown_usage_requests"] == 1
    assert sum(len(r["qa"]) for r in summary["records"]) == 140
    assert all(r["draft"] is None for r in summary["records"])
    cost = m.read(f.out / "formation.public.cost.json")
    assert cost["per_bucket"]["PLAN"]["actual_requests"] == 1
    assert cost["cost"]["normalized_peak_cny"] is None
    before = (f.out / "formation.public.json").read_bytes()
    f.summarize()
    assert (f.out / "formation.public.json").read_bytes() == before
    assert len(list(f.out.glob("formation-checkpoint-*.public.json"))) == 1


def test_summary_rejects_patch_without_all_valid_primary_answers(tmp_path):
    m = module()
    plan = fixture_plan(m, (2,))
    f = formation(m, tmp_path)
    f.out.mkdir(parents=True)
    f.archive.mkdir(parents=True)
    f.inputs.write_text(json.dumps(plan), encoding="utf-8")
    seed, slot = plan["seeds"][0], plan["slots"][0]
    expected = m.core.planning_messages(seed)
    value = response(m.plan_id(seed), fixture_text(m, expected), expected)
    (f.archive / (value["request_id"] + ".json")).write_text(json.dumps(value), encoding="utf-8")
    (f.archive / (m.patch_id(slot) + ".json")).write_text(json.dumps(response(m.patch_id(slot), '{}', [])), encoding="utf-8")
    with pytest.raises(ValueError, match="without valid primary"):
        f.summarize()


def test_patch_validates_only_not_established_and_keeps_seed_protected():
    m = module()
    plan = fixture_plan(m, (2,))
    seed, slot = plan["seeds"][0], plan["slots"][0]
    before = copy.deepcopy(seed)
    raw = response(m.patch_id(slot), '{"not_established":["A scoped remaining gap."]}', [])
    state, bound, protection = m.validate_patch(seed, slot, raw, verifier)
    assert state["validation_status"] == "source_bound_semantics_pending"
    assert protection["unchanged"] and seed == before
    assert bound["formation_id"] == m.patch_id(slot)
    assert bound["publication_authorized"] is False and bound["semantic_status"] == "pending"


def test_new_version_runtime_and_authorization_do_not_touch_prior_paths(tmp_path):
    m = module()
    f = m.Formation(tmp_path)
    assert m.VERSION in str(f.inputs) and m.VERSION in str(f.archive)
    assert m.VERSION in str(f.ledger) and m.VERSION in str(f.out)
    auth = f.authorization(f.ledger)
    assert auth["limits"] == {"agent_runs": 1, "model_requests": 330, "tokens": 6000000}
    assert auth["experiment_id"] == "mr-v8-mr11-factored-check-20261201"


def test_os_run_lock_prevents_competing_runner_and_releases_without_deleting_file(tmp_path):
    m = module()
    first, second = m.Formation(tmp_path), m.Formation(tmp_path)
    with first.run_lock():
        with pytest.raises(RuntimeError, match="active runner"):
            with second.run_lock():
                pytest.fail("Concurrent runner was admitted")
    assert (first.runtime / "runner.lock").exists()
    with second.run_lock():
        pass  # Retained lock file is not a stale-process block.


def test_summary_exposes_rejected_completed_patch_without_calling_it_valid(tmp_path):
    m = module()
    plan = fixture_plan(m)
    f = formation(m, tmp_path)
    f.out.mkdir(parents=True)
    f.archive.mkdir(parents=True)
    f.inputs.write_text(json.dumps(plan), encoding="utf-8")
    def fake(rid, expected, budget, transport):
        text = '{"not_established":[],"approved":true}' if rid.endswith("-patch") else fixture_text(m, expected)
        raw = response(rid, text, expected)
        (f.archive / (rid + ".json")).write_text(json.dumps(raw), encoding="utf-8")
        return raw
    f.request_primary = fake
    f.execute_slots(plan, None, object())
    summary = f.summarize()
    assert summary["status"] == "completed"  # Execution ended, not a quality claim.
    assert summary["validation_summary"]["final_structure_or_binding_rejected"] == 20
    assert summary["validation_summary"]["final_source_bound"] == 0
    assert all(r["draft"] is None and r["binding_status"] == "rejected" for r in summary["records"])
