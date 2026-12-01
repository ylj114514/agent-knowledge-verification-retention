"""Offline interface/permission checks; these fixtures are not public scores."""
import copy
import json

import pytest

from enterprise_agent.workflow_evidence_refs import build_evidence_refs, model_evidence_refs
from enterprise_agent.workflow_factored_check import (
    answer_messages, bind_answer, parse_plan, planning_messages, revision_messages,
)


def seed():
    windows = [{"trajectory_id": "synthetic-test", "state_index": 3,
                "field": "accessibility_tree", "char_start": 0, "char_end": 16,
                "source_hash": "a" * 64, "source_version": "fixture-v1",
                "source_id": "source-1", "text": "Controlled test\n"}]
    refs = build_evidence_refs(windows)
    return {"windows": windows, "refs": refs,
            "source_content": {"source_windows": [{"source_id": "source-1",
                                                   "fragments": model_evidence_refs(refs)}]},
            "seed_text": json.dumps({"not_established": ["UNTRUSTED_DRAFT_SENTINEL"]})}


def test_only_answer_draft_visibility_changes():
    data = seed()
    question = {"index": 0, "question": "Which condition does the source specify?"}
    visible = answer_messages(data, question, "DRAFT")
    blind = answer_messages(data, question, "BLIND")
    assert visible[0] == blind[0]
    a, b = (json.loads(x[1]["content"]) for x in (visible, blind))
    assert a.pop("seed_draft") == data["seed_text"]
    assert a == b
    assert "UNTRUSTED_DRAFT_SENTINEL" not in str(blind)
    assert "UNTRUSTED_DRAFT_SENTINEL" in str(planning_messages(data))


@pytest.mark.parametrize("extra", ["answer", "label", "gold", "expected_answer"])
def test_plan_rejects_extra_fields(extra):
    item = {"index": 0, "question": "What is stated?", extra: "forbidden"}
    with pytest.raises(ValueError):
        parse_plan(json.dumps({"questions": [item]}), 1)


@pytest.mark.parametrize("indexes", [[0, 0], [0], [0, 2], [False, 1]])
def test_plan_requires_exact_original_coverage(indexes):
    with pytest.raises(ValueError):
        parse_plan(json.dumps({"questions": [{"index": i, "question": "Which rule?"}
                                             for i in indexes]}), 2)


def test_plan_rejects_duplicate_json_keys():
    with pytest.raises(ValueError):
        parse_plan('{"questions":[],"questions":[]}', 1)


def test_source_projection_rejects_extra_nested_labels():
    data = seed()
    data["source_content"]["source_windows"][0]["gold"] = "hidden"
    with pytest.raises(ValueError):
        planning_messages(data)


def test_answer_stays_unapproved_and_checks_source_permission():
    data = seed()
    question = {"index": 0, "question": "Which rule?"}
    text = json.dumps({"answer": "Offline fixture answer.", "refs": [data["refs"][0]["ref_id"]]})
    with pytest.raises(ValueError):
        bind_answer(text, data, question, lambda quote: {"status": "denied"})
    bound = bind_answer(text, data, question,
                        lambda quote: {"status": "matched", "source_integrity": True})
    assert bound["semantic_status"] == "pending"
    assert bound["publication_authorized"] is False
    assert bound["evidence"][0]["quote"] == data["windows"][0]["text"]


@pytest.mark.parametrize("refs", [["fake"], ["DUP", "DUP"]])
def test_answer_rejects_unknown_or_duplicate_references(refs):
    data = seed()
    refs = [data["refs"][0]["ref_id"] if x == "DUP" else x for x in refs]
    with pytest.raises(ValueError):
        bind_answer(json.dumps({"answer": "test", "refs": refs}), data,
                    {"index": 0, "question": "Rule?"},
                    lambda q: {"status": "matched", "source_integrity": True})


def test_revision_excludes_evaluator_and_binds_complete_unapproved_answers():
    data = seed()
    answer = bind_answer('{"answer":"Not specified in this source.","refs":[]}', data,
                         {"index": 0, "question": "Rule?"}, lambda q: None)
    answer["evaluation_label"] = "SECRET_EVALUATOR_SENTINEL"
    before = copy.deepcopy(answer)
    result = revision_messages(data, [answer], system="same patch instruction")
    assert "SECRET_EVALUATOR_SENTINEL" not in str(result)
    assert answer == before
    with pytest.raises(ValueError):
        revision_messages(data, [], system="same patch instruction")
    answer["publication_authorized"] = True
    with pytest.raises(ValueError):
        revision_messages(data, [answer], system="same patch instruction")
