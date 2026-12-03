"""Offline controlled experiment checks; no live requests or accuracy scores."""
import importlib.util
import json
import sys
from datetime import datetime
from pathlib import Path

import pytest


def module():
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / "scripts"))
    spec = importlib.util.spec_from_file_location("scope_experiment_test", root / "scripts/run_memory_research_v11_scope_check.py")
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def fixture_plan(m, counts=(8, 7, 7, 7, 6)):
    from enterprise_agent.workflow_evidence_refs import build_evidence_refs, model_evidence_refs
    seeds, questions = [], {}
    for number, count in enumerate(counts):
        text = "Inspect only the selected group.\nRead the complete supplied source.\n"
        windows = [{"source_id": "source-1", "trajectory_id": "t000018", "state_index": 3,
            "field": "accessibility_tree", "char_start": 0, "char_end": len(text), "text": text,
            "source_hash": "a" * 64, "source_version": "engineering-fixture"}]
        refs = build_evidence_refs(windows)
        clause = {"text": "Only inspect the selected group.", "evidence": [{"ref_id": refs[0]["ref_id"]}]}
        draft = {"object": clause, "rules": [{"condition": None, "action": clause, "exceptions": []}],
            "method_steps": ["Read the current group."],
            "not_established": [f"Unknown fixture aspect {i}." for i in range(count)]}
        seed_id = f"fixture-{number}"
        seeds.append({"seed_id": seed_id, "source_id": f"fixture-source-{number}",
            "seed_text": json.dumps(draft), "windows": windows, "refs": refs,
            "source_content": {"source_windows": [{"source_id": "source-1", "fragments": model_evidence_refs(refs)}]}})
        questions[seed_id] = [{"index": i, "question": f"What does the fixture say about aspect {i}?"} for i in range(count)]
    return {"seeds": seeds, "slots": m.make_slots(seeds), "questions": questions}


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
    ref = content["source_windows"][0]["fragments"][0]["ref_id"]
    if expected[0]["content"] == m.previous.core.ANSWER_SYSTEM:
        return json.dumps({"answer": "Engineering fixture only.", "refs": [ref]})
    if expected[0]["content"] == m.core.FIELDS_SYSTEM:
        return json.dumps({"known": [{"statement": "Engineering fixture only.", "refs": [ref]}],
            "not_specified": [{"aspect": "Unknown fixture aspect", "limitation": "Not specified in this source."}]})
    assert expected[0]["content"] == m.bounded.PATCH_SYSTEM
    return json.dumps({"not_established": json.loads(content["seed_draft"])["not_established"]})


def test_160_requests_no_new_planning_and_identical_patch():
    m = module()
    plan = fixture_plan(m)
    f = formation(m, Path("unused-offline-root"))
    calls = []
    def fake(rid, expected, budget, transport):
        calls.append((rid, expected))
        return response(rid, fixture_text(m, expected), expected)
    f.request_primary = fake
    f.execute_slots(plan, None, object())
    assert len(calls) == len({rid for rid, _ in calls}) == 160
    assert sum(rid.startswith("qa-") for rid, _ in calls) == 140
    assert sum(rid.endswith("-patch") for rid, _ in calls) == 20
    assert all(not rid.startswith("plan-") for rid, _ in calls)
    for rid, expected in calls:
        content = json.loads(expected[1]["content"])
        if rid.startswith("qa-"):
            assert set(content) == {"source_windows", "question"}
            assert len(expected) == 2
        else:
            assert expected[0]["content"] == m.bounded.PATCH_SYSTEM
            answers = json.loads(content["source_check"])["question_answers"]
            assert len(answers) == len(json.loads(content["seed_draft"])["not_established"])
            assert all(set(q) == {"index", "question", "answer", "refs"} for q in answers)


def test_counterbalance_is_fixed_by_source_and_repeat():
    m = module()
    plan = fixture_plan(m)
    for seed in plan["seeds"]:
        selected = [s for s in plan["slots"] if s["seed_id"] == seed["seed_id"]]
        first = [s["group"] for s in selected if s["repeat"] == 1]
        second = [s["group"] for s in selected if s["repeat"] == 2]
        assert first == list(reversed(second))
        assert {s["group"] for s in selected} == {"FREE", "FIELDS"}


def test_invalid_fields_block_only_that_patch_and_are_not_reasked(tmp_path):
    m = module()
    plan = fixture_plan(m, (2,))
    f = formation(m, tmp_path)
    target = next(s for s in plan["slots"] if s["group"] == "FIELDS")
    calls = []
    def fake(rid, expected, budget, transport):
        calls.append(rid)
        text = '{"known":[],"not_specified":[],"approved":true}' if rid == m.qa_id(target, 0) else fixture_text(m, expected)
        return response(rid, text, expected)
    f.request_primary = fake
    f.execute_slots(plan, None, object())
    assert len(calls) == 11
    assert calls.count(m.qa_id(target, 0)) == 1
    assert m.qa_id(target, 1) in calls and m.patch_id(target) not in calls


def test_failed_primary_not_replaced_by_successful_diagnostic(tmp_path):
    m = module()
    plan = fixture_plan(m, (1,))
    f = formation(m, tmp_path)
    f.archive.mkdir(parents=True)
    seed, slot = plan["seeds"][0], plan["slots"][0]
    q = plan["questions"][seed["seed_id"]][0]
    rid, expected = m.qa_id(slot, 0), m.core.answer_messages(seed, q, slot["group"])
    for raw in (response(rid, None, expected, failed=True), response(rid + "-retry1", fixture_text(m, expected), expected)):
        (f.archive / (raw["request_id"] + ".json")).write_text(json.dumps(raw), encoding="utf-8")
    result = f.request_primary(rid, expected, None, lambda p: pytest.fail("No model request"))
    state, answer = m.validate_answer(seed, q, slot["group"], result, verifier)
    assert state["status"] == "request_failed" and answer is None
    assert len(list(f.archive.glob("*.json"))) == 2


def test_stop_after_three_new_network_errors_not_old_saved_failures(tmp_path):
    m = module()
    plan = fixture_plan(m)
    f = formation(m, tmp_path)
    seed, slot = plan["seeds"][0], plan["slots"][0]
    old = {m.qa_id(slot, i) for i in range(3)}
    new = []
    def fake(rid, expected, budget, transport):
        f._primary_new_in_call = rid not in old
        if rid not in old:
            new.append(rid)
        return response(rid, None, expected, failed=True)
    f.request_primary = fake
    f.execute_slots(plan, None, object())
    assert new == [m.qa_id(slot, i) for i in (3, 4, 5)]
    assert seed["seed_id"] == slot["seed_id"]


def test_summary_keeps_denominators_unknown_cost_and_no_source_in_ui(tmp_path):
    m = module()
    plan = fixture_plan(m)
    f = formation(m, tmp_path)
    f.out.mkdir(parents=True)
    f.archive.mkdir(parents=True)
    f.inputs.write_text(json.dumps(plan), encoding="utf-8")
    seed, slot = plan["seeds"][0], plan["slots"][0]
    q = plan["questions"][seed["seed_id"]][0]
    expected = m.core.answer_messages(seed, q, slot["group"])
    raw = response(m.qa_id(slot, 0), None, expected, failed=True)
    (f.archive / (raw["request_id"] + ".json")).write_text(json.dumps(raw), encoding="utf-8")
    summary = f.summarize()
    assert summary["status"] == "partial" and len(summary["records"]) == 20
    assert summary["actual_model_requests"] == summary["unknown_usage_requests"] == 1
    assert sum(len(r["qa"]) for r in summary["records"]) == 140
    ui = m.read(f.out / "ui-summary.public.json")
    assert all(g["qa_planned"] == 70 and g["final_planned"] == 10 for g in ui["groups"])
    assert "Inspect only the selected group" not in json.dumps(ui)
    assert all(r["semantic_status"] == "pending" and not r["final_bound"] for r in ui["records"])
    cost = m.read(f.out / "formation.public.cost.json")
    assert cost["cost"]["normalized_peak_cny"] is None
    before = (f.out / "formation.public.json").read_bytes()
    f.summarize()
    assert (f.out / "formation.public.json").read_bytes() == before
    assert len(list(f.out.glob("ui-summary-checkpoint-*.public.json"))) == 1


def test_rejected_completed_results_remain_rejected_not_correct(tmp_path):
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
    assert summary["status"] == "completed"
    assert summary["validation_summary"]["final_structure_or_binding_rejected"] == 20
    ui = m.read(f.out / "ui-summary.public.json")
    assert all(r["final_status"] == "rejected" and not r["final_bound"] for r in ui["records"])
    assert all(g["final_completed"] == 10 and g["final_bound"] == 0 for g in ui["groups"])
    assert ui["official_task_accuracy"] is None


def test_summary_rejects_unearned_patch_without_primary_answers(tmp_path):
    m = module()
    plan = fixture_plan(m, (2,))
    f = formation(m, tmp_path)
    f.out.mkdir(parents=True)
    f.archive.mkdir(parents=True)
    f.inputs.write_text(json.dumps(plan), encoding="utf-8")
    slot = plan["slots"][0]
    raw = response(m.patch_id(slot), '{}', [])
    (f.archive / (raw["request_id"] + ".json")).write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(ValueError, match="without valid primary"):
        f.summarize()


def test_new_ledger_limits_and_os_lock_are_separate(tmp_path):
    m = module()
    f = m.Formation(tmp_path)
    assert m.VERSION in str(f.archive) and m.VERSION in str(f.ledger)
    assert f.authorization(f.ledger)["limits"] == {"agent_runs": 1, "model_requests": 320, "tokens": 6000000}
    assert f.authorization(f.ledger)["experiment_id"] == "mr-v8-mr11-scope-fields-20261203"
    with f.run_lock():
        with pytest.raises(RuntimeError, match="active runner"):
            with m.Formation(tmp_path).run_lock():
                pytest.fail("Competing runner admitted")


def test_real_request_window_cannot_be_bypassed_by_repeat_or_retry():
    m = module()
    tz = m.runtime_base.TZ
    assert m.runtime_base.window_timeout("request", datetime(2026, 12, 3, 18, 9, tzinfo=tz)) == 0
    assert m.runtime_base.window_timeout("request", datetime(2026, 12, 3, 20, 40, tzinfo=tz)) == 0
    assert m.runtime_base.window_timeout("task", datetime(2026, 12, 3, 20, 30, tzinfo=tz)) == 0
    assert 0 < m.runtime_base.window_timeout("request", datetime(2026, 12, 3, 18, 10, tzinfo=tz)) <= 45
