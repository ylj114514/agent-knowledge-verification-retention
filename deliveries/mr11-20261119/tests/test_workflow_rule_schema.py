import copy
import json

import pytest

from enterprise_agent.workflow_rule_schema import bind_draft, parse_model_draft


@pytest.fixture
def sample():
    # Controlled engineering fixture, not a public benchmark or live response.
    text = "For a critical problem, set the duplicate description."
    window = {"source_id": "s1", "trajectory_id": "fixture", "state_index": 1,
              "field": "accessibility_tree", "char_start": 10, "char_end": 10 + len(text),
              "source_hash": "a" * 64, "source_version": "fixture-v1", "text": text}
    def part(value, quote):
        return {"text": value, "evidence": [{"source_id": "s1", "quote": quote}]}
    payload = {"object": part("problem", "problem"),
               "condition": part("critical", "critical"),
               "action": part("set description", "set the duplicate description"),
               "exceptions": [], "not_established": ["Other priorities are not established."],
               "method_steps": ["Check current priority against original evidence."]}
    return payload, [window]


def bind(sample, callback=lambda value: {"source_integrity": True, "status": "matched"}):
    return bind_draft(*sample, callback, formation_id="offline_fixture")


def test_bind_offsets_not_semantics(sample):
    calls = []
    def verify(locator):
        calls.append(locator)
        return {"source_integrity": True, "status": "matched"}
    result = bind(sample, verify)
    assert len(calls) == 3
    assert calls[0]["char_start"] == 25
    assert result["status"] == "draft"
    assert result["semantic_status"] == "pending"
    assert result["applicability"] == "not_evaluated"
    assert result["publication_authorized"] is False


def test_no_explicit_condition_remains_none(sample):
    sample[0]["condition"] = None
    assert bind(sample)["condition"] is None


@pytest.mark.parametrize("field", ["status", "approved_by", "answer", "score", "published"])
def test_model_cannot_add_authority_or_labels(sample, field):
    sample[0][field] = "approved"
    with pytest.raises(ValueError):
        bind(sample)


def test_source_change_denies_binding(sample):
    with pytest.raises(ValueError):
        bind(sample, lambda locator: {"source_integrity": "changed"})


def test_acl_failure_is_not_hidden(sample):
    def forbidden(locator):
        raise PermissionError("Source unavailable")
    with pytest.raises(PermissionError):
        bind(sample, forbidden)


@pytest.mark.parametrize("quote", ["not present", "", "a" * 6001])
def test_bad_quote_rejected(sample, quote):
    sample[0]["action"]["evidence"][0]["quote"] = quote
    with pytest.raises(ValueError):
        bind(sample)


def test_ambiguous_quote_not_silently_first(sample):
    sample[1][0]["text"] += " problem"
    sample[1][0]["char_end"] += 8
    with pytest.raises(ValueError, match="ambiguous"):
        bind(sample)


def test_duplicate_window_and_unprovided_id_denied(sample):
    with pytest.raises(ValueError):
        bind((sample[0], sample[1] + copy.deepcopy(sample[1])))
    sample[0]["object"]["evidence"][0]["source_id"] = "outside"
    with pytest.raises(ValueError):
        bind(sample)


def test_position_boolean_and_mismatch_rejected(sample):
    sample[1][0]["char_start"] = True
    with pytest.raises(ValueError):
        bind(sample)


def test_semantic_claim_is_not_proved_by_exact_quote(sample):
    sample[0]["condition"]["text"] = "Only critical problems may be edited"
    result = bind(sample)
    assert result["source_integrity"] == "verified"
    assert result["condition"]["semantic_status"] == "pending"


def test_json_must_be_exact_and_unique(sample):
    assert parse_model_draft(json.dumps(sample[0])) == sample[0]
    with pytest.raises(ValueError):
        parse_model_draft('{"object":1,"object":2}')
    with pytest.raises(ValueError):
        parse_model_draft("```json\n" + json.dumps(sample[0]) + "\n```")


def test_stable_identity_and_changes(sample):
    first = bind(sample)
    assert bind(sample) == first
    sample[0]["method_steps"].append("Read the current original again.")
    assert bind(sample)["draft_id"] != first["draft_id"]
