"""Controlled schema/isolation tests, not public benchmark results."""
import copy
import json

import pytest

from enterprise_agent import workflow_factored_check as previous
from enterprise_agent import workflow_scope_check as scope
from enterprise_agent.workflow_evidence_refs import build_evidence_refs, model_evidence_refs


def seed():
    text = "Controlled scope fixture.\nRead the supplied source.\n"
    windows = [{"trajectory_id": "synthetic-test", "state_index": 3,
        "field": "accessibility_tree", "char_start": 0, "char_end": len(text),
        "source_hash": "a" * 64, "source_version": "fixture-v1",
        "source_id": "source-1", "text": text}]
    refs = build_evidence_refs(windows)
    return {"windows": windows, "refs": refs,
        "source_content": {"source_windows": [{"source_id": "source-1", "fragments": model_evidence_refs(refs)}]},
        "seed_text": json.dumps({"not_established": ["HIDDEN_SEED_SENTINEL"]})}


QUESTION = {"index": 0, "question": "What does this source establish?"}


def fields(data):
    return {"known": [{"statement": "Controlled fixture statement.", "refs": [data["refs"][0]["ref_id"]]}],
            "not_specified": [{"aspect": "Fixture detail", "limitation": "Not specified in the supplied fixture."}]}


def bind(value, data=None, verify=None):
    return scope.bind_answer(json.dumps(value), data or seed(), QUESTION, "FIELDS",
        verify or (lambda q: {"status": "matched", "source_integrity": True}))


def test_common_source_question_and_semantic_requirements_are_identical():
    data = seed()
    data["gold"] = "LABEL_SENTINEL"
    free, structured = [scope.answer_messages(data, QUESTION, arm) for arm in ("FREE", "FIELDS")]
    assert free == previous.answer_messages(data, QUESTION, "BLIND")
    assert free[1] == structured[1]
    common = previous.ANSWER_SYSTEM.split("Return JSON only:")[0]
    assert structured[0]["content"].startswith(common)
    assert "HIDDEN_SEED_SENTINEL" not in str(free + structured)
    assert "LABEL_SENTINEL" not in str(free + structured)


def test_preserves_every_field_verbatim_and_semantics_remain_pending():
    data = seed()
    value = fields(data)
    before = copy.deepcopy(value)
    result = bind(value, data)
    assert json.loads(result["answer"]) == value == before
    assert result["response_fields"] == value
    assert result["semantic_status"] == "pending" and result["publication_authorized"] is False
    assert result["field_check"] == "structure_and_source_locations_only"
    result["evaluator_only"] = "DO_NOT_EXPOSE"
    patch = scope.revision_messages(data, [result], system="same patch")
    assert "DO_NOT_EXPOSE" not in str(patch)
    passed = json.loads(json.loads(patch[1]["content"])["source_check"])["question_answers"][0]
    assert json.loads(passed["answer"]) == value


def test_unknown_only_does_not_create_proof_or_require_irrelevant_quote():
    result = bind({"known": [], "not_specified": [{"aspect": "Missing field", "limitation": "Not given here."}]})
    assert result["evidence"] == [] and result["semantic_status"] == "pending"


@pytest.mark.parametrize("transform", [
    lambda x: {**x, "approved": True},
    lambda x: {**x, "known": [], "not_specified": []},
    lambda x: {**x, "known": x["known"] * 5},
    lambda x: {**x, "not_specified": x["not_specified"] * 5},
    lambda x: {**x, "known": [{"statement": "x", "refs": []}]},
    lambda x: {**x, "known": [{"statement": "x", "refs": ["invented"]}]},
    lambda x: {**x, "known": [{**x["known"][0], "refs": x["known"][0]["refs"] * 2}]},
    lambda x: {**x, "known": [{**x["known"][0], "statement": "x" * 801}]},
    lambda x: {**x, "not_specified": [{"aspect": "x" * 181, "limitation": "Not given."}]},
    lambda x: {**x, "not_specified": [{"aspect": "x", "limitation": "x" * 801}]},
    lambda x: {**x, "not_specified": [{**x["not_specified"][0], "label": "no"}]},
])
def test_rejects_extra_unbounded_or_unbound_fields(transform):
    data = seed()
    with pytest.raises(ValueError):
        bind(transform(fields(data)), data)


def test_total_output_limit_rejects_without_silently_truncating():
    data = seed()
    value = {"known": [{"statement": "k" * 700, "refs": [data["refs"][0]["ref_id"]]} for _ in range(4)],
             "not_specified": [{"aspect": "a", "limitation": "l" * 700} for _ in range(4)]}
    with pytest.raises(ValueError):
        bind(value, data)


def test_source_permission_failure_is_not_schema_success():
    data = seed()
    with pytest.raises(ValueError, match="permission"):
        bind(fields(data), data, lambda q: {"status": "denied"})


def test_duplicate_json_and_nonfinite_values_rejected():
    for text in ('{"known":[],"known":[],"not_specified":[]}',
                 '{"known":[],"not_specified":NaN}'):
        with pytest.raises(ValueError):
            scope.bind_answer(text, seed(), QUESTION, "FIELDS", lambda q: None)


def test_scope_schema_does_not_claim_to_detect_semantic_falsehood():
    data = seed()
    value = fields(data)
    value["known"][0]["statement"] = "Deliberately unsupported engineering claim."
    result = bind(value, data)
    assert result["semantic_status"] == "pending"  # A matched source ID is not entailment.
