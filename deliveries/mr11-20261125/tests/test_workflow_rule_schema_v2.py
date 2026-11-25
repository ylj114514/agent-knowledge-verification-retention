"""Controlled engineering fixtures; these are not public-benchmark/model results."""

import copy
import hashlib
import json

import pytest

from enterprise_agent import workflow_rule_schema as v1
from enterprise_agent import workflow_rule_schema_v2 as v2
from enterprise_agent.workflow_source_adapter import RegisteredWorkflowSource, WorkflowSourceError


@pytest.fixture
def sample(tmp_path):
    text = ("Tickets require reading the header. For urgent tickets, use priority 1. "
            "For ordinary tickets, use priority 3. Never alter the requester.")
    source = {"trajectory_id": "fixture", "states": [
        {"state_index": 0, "url": "https://example.invalid/protocol", "action": None,
         "accessibility_tree": text}]}
    path = tmp_path / "fixture.json"
    path.write_text(json.dumps(source), encoding="utf-8")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    manifest = [{"trajectory_id": "fixture", "relative_path": "fixture.json",
                 "sha256": digest, "version": "controlled-fixture-v1"}]
    adapter = RegisteredWorkflowSource(tmp_path, manifest, {"fixture"})
    window = {"source_id": "s1", **adapter.metadata("fixture"), "state_index": 0,
              "field": "accessibility_tree", "char_start": 0, "char_end": len(text), "text": text}

    def clause(body, quote):
        return {"text": body, "evidence": [{"source_id": "s1", "quote": quote}]}

    payload = {"object": clause("Ticket priority guidelines", "Tickets require reading the header."),
               "rules": [
                   {"condition": clause("Urgent ticket", "urgent tickets"),
                    "action": clause("Set priority 1", "use priority 1"),
                    "exceptions": [clause("Do not change requester", "Never alter the requester.")]},
                   {"condition": clause("Ordinary ticket", "ordinary tickets"),
                    "action": clause("Set priority 3", "use priority 3"), "exceptions": []}],
               "not_established": ["Other priorities are not established by this source window."],
               "method_steps": ["Read the header, check the current condition, then apply its action."]}
    return payload, [window], adapter, path, manifest


def bind(sample, callback=None):
    payload, windows, adapter, _, _ = sample
    return v2.bind_draft(payload, windows, callback or adapter.verify_quote,
                         formation_id="offline-controlled-fixture")


def test_two_branches_bind_original_locations_without_approval(sample):
    result = bind(sample)
    assert result["schema_version"] == "workflow-rule-draft-v2"
    assert result["status"] == "draft"
    assert result["publication_authorized"] is False
    assert result["source_integrity"] == "verified"
    assert result["semantic_status"] == "pending"
    assert result["applicability"] == result["task_effect"] == "not_evaluated"
    original = sample[1][0]["text"]
    for rule in result["rules"]:
        assert rule["semantic_status"] == "pending"
        for clause in [rule["condition"], rule["action"], *rule["exceptions"]]:
            assert clause["semantic_status"] == "pending"
            for evidence in clause["evidence"]:
                assert original[evidence["char_start"]:evidence["char_end"]] == evidence["quote"]
                assert sample[2].verify_quote(evidence)["source_integrity"] is True


def test_null_condition_does_not_establish_universal_applicability(sample):
    sample[0]["rules"][0]["condition"] = None
    result = bind(sample)
    assert result["rules"][0]["condition"] is None
    assert result["rules"][0]["semantic_status"] == "pending"
    assert result["applicability"] == "not_evaluated"


def test_exact_quote_does_not_prove_exclusive_semantic_rewrite(sample):
    sample[0]["rules"][0]["condition"]["text"] = "Only urgent tickets may ever be edited"
    assert bind(sample)["rules"][0]["condition"]["semantic_status"] == "pending"


@pytest.mark.parametrize("where", ["root", "rule", "clause", "evidence"])
@pytest.mark.parametrize("field", ["status", "approved_by", "answer"])
def test_model_cannot_add_publication_or_scoring_fields(sample, where, field):
    payload = sample[0]
    targets = {"root": payload, "rule": payload["rules"][0],
               "clause": payload["rules"][0]["action"],
               "evidence": payload["rules"][0]["action"]["evidence"][0]}
    targets[where][field] = "forbidden"
    with pytest.raises(ValueError):
        bind(sample)


@pytest.mark.parametrize("field", ["condition", "action", "exceptions"])
def test_missing_rule_field_is_rejected(sample, field):
    del sample[0]["rules"][1][field]
    with pytest.raises(ValueError):
        bind(sample)


@pytest.mark.parametrize("count", [0, 9])
def test_rule_count_is_bounded(sample, count):
    sample[0]["rules"] = [copy.deepcopy(sample[0]["rules"][0]) for _ in range(count)]
    with pytest.raises(ValueError):
        bind(sample)


@pytest.mark.parametrize("change", ["empty_action", "missing_evidence", "unprovided_source",
                                    "invented_quote", "long_clause", "long_quote"])
def test_bad_second_rule_rejects_whole_draft_instead_of_partial_success(sample, change):
    action = sample[0]["rules"][1]["action"]
    if change == "empty_action":
        sample[0]["rules"][1]["action"] = None
    elif change == "missing_evidence":
        action["evidence"] = []
    elif change == "unprovided_source":
        action["evidence"][0]["source_id"] = "private-not-provided"
    elif change == "invented_quote":
        action["evidence"][0]["quote"] = "Invented content"
    elif change == "long_clause":
        action["text"] = "x" * 2001
    elif change == "long_quote":
        action["evidence"][0]["quote"] = "x" * 6001
    with pytest.raises(ValueError):
        bind(sample)


def test_source_file_drift_is_detected_by_real_registered_reader(sample):
    sample[3].write_text("changed source", encoding="utf-8")
    with pytest.raises(WorkflowSourceError, match="^source_changed$"):
        bind(sample)


def test_acl_cannot_be_expanded_by_multiple_rules(sample):
    forbidden = RegisteredWorkflowSource(sample[3].parent, sample[4], set())
    with pytest.raises(WorkflowSourceError, match="^source_unavailable$"):
        bind(sample, forbidden.verify_quote)


@pytest.mark.parametrize("field,value", [("source_version", "unregistered-version"),
                                         ("source_hash", "0" * 64), ("char_start", True)])
def test_tampered_window_is_not_accepted(sample, field, value):
    sample[1][0][field] = value
    with pytest.raises(ValueError):
        bind(sample)


def test_duplicate_windows_and_false_reader_success_are_rejected(sample):
    with pytest.raises(ValueError):
        bind(sample, lambda locator: {"source_integrity": True, "status": "mismatch"})
    sample[1].append(copy.deepcopy(sample[1][0]))
    with pytest.raises(ValueError):
        bind(sample)


@pytest.mark.parametrize("field", ["method_steps", "not_established"])
def test_shared_text_capacity_does_not_multiply_with_rule_count(sample, field):
    sample[0][field] = ["proposed text"] * 9
    with pytest.raises(ValueError):
        bind(sample)


def test_total_exception_capacity_remains_the_v1_limit(sample):
    exception = sample[0]["rules"][0]["exceptions"][0]
    sample[0]["rules"][0]["exceptions"] = [copy.deepcopy(exception)] * 4
    sample[0]["rules"][1]["exceptions"] = [copy.deepcopy(exception)] * 5
    with pytest.raises(ValueError, match="across all rules"):
        bind(sample)


def test_json_duplicates_at_every_level_wrappers_and_extra_state_are_rejected(sample):
    body = json.dumps(sample[0])
    assert v2.parse_model_draft(body) == sample[0]
    malformed = [body.replace('"rules":', '"rules": [], "rules":', 1),
                 body.replace('"condition":', '"condition": null, "condition":', 1),
                 body.replace('"text":', '"text": "duplicate", "text":', 1),
                 body.replace('"quote":', '"quote": "duplicate", "quote":', 1),
                 "```json\n" + body + "\n```", " " * 24001,
                 json.dumps({**sample[0], "status": "published"})]
    for text in malformed:
        with pytest.raises(ValueError):
            v2.parse_model_draft(text)


def test_old_schema_unchanged_and_inputs_not_mutated(sample):
    payload, windows = sample[:2]
    before = copy.deepcopy((payload, windows))
    single = {"object": payload["object"], **payload["rules"][0],
              "not_established": payload["not_established"], "method_steps": payload["method_steps"]}
    old = v1.bind_draft(v1.parse_model_draft(json.dumps(single)), windows,
                        sample[2].verify_quote, formation_id="offline-controlled-fixture")
    new = bind(sample)
    assert old["schema_version"] == "workflow-rule-draft-v1"
    for field in ("object", "not_established", "method_steps"):
        assert new[field] == old[field]
    for field in ("condition", "action", "exceptions"):
        assert new["rules"][0][field] == old[field]
    assert (payload, windows) == before
    with pytest.raises(ValueError):
        v1.parse_model_draft(json.dumps(payload))
    with pytest.raises(ValueError):
        v2.parse_model_draft(json.dumps(single))


def test_identity_tracks_each_rule_and_is_stable(sample):
    first = bind(sample)
    assert bind(sample) == first
    sample[0]["rules"][1]["action"]["text"] = "Assign ordinary priority from current source"
    assert bind(sample)["draft_id"] != first["draft_id"]
