"""Controlled engineering fixtures; these are not public benchmark results."""
import copy
import json

import pytest

from test_workflow_evidence_refs import sample as evidence_sample
from enterprise_agent.workflow_unknown_patch import (
    apply_not_established_patch, parse_not_established_patch, parse_unknown_check,
    protected_hash, validate_unknown_check,
)


@pytest.fixture
def sample(tmp_path):
    return evidence_sample.__wrapped__(tmp_path)


def patch(s, replacement=None, callback=None):
    return apply_not_established_patch(s["payload"], {"not_established": replacement or []},
        s["windows"], s["refs"], callback or s["adapter"].verify_quote, formation_id="fixture")


def check(s, items):
    return validate_unknown_check({"items": items}, s["payload"], s["windows"], s["refs"],
        s["adapter"].verify_quote, formation_id="fixture")


def test_patch_preserves_all_other_fields_without_mutating_caller(sample):
    original = copy.deepcopy(sample)
    result = patch(sample, ["Rounding is not specified in this supplied window."])
    assert sample["payload"] == original["payload"]
    assert result["protected_fields"] == {"before_sha256": protected_hash(sample["payload"]),
        "after_sha256": protected_hash(sample["payload"]), "unchanged": True}
    assert result["not_established"] == ["Rounding is not specified in this supplied window."]
    assert result["semantic_status"] == "pending" and result["publication_authorized"] is False


@pytest.mark.parametrize("text", ['{"not_established":[],"not_established":[]}',
    '{"not_established":[],"rules":[]}', '{"op":"replace","path":"/rules"}',
    '{"not_established":[NaN]}', '```json\n{"not_established":[]}\n```',
    '{"not_established":null}', '{"not_established":[""]}',
    json.dumps({"not_established": ["gap"] * 9})])
def test_patch_parser_rejects_ambiguous_or_unbounded_edit(text):
    with pytest.raises(ValueError):
        parse_not_established_patch(text)


def test_even_empty_patch_rechecks_original_acl_and_source_version(sample):
    from enterprise_agent.workflow_source_adapter import RegisteredWorkflowSource, WorkflowSourceError
    denied = RegisteredWorkflowSource(sample["path"].parent, sample["manifest"], set())
    with pytest.raises(WorkflowSourceError):
        patch(sample, callback=denied.verify_quote)
    sample["path"].write_text("changed", encoding="utf-8")
    with pytest.raises(WorkflowSourceError):
        patch(sample)


def test_checker_ref_binds_to_actual_offset_and_keeps_model_assessment_pending(sample):
    sample["payload"]["not_established"] = ["Unit is unknown.", "Unknown UI steps."]
    items = [{"index": 1, "assessment": "supported_gap", "reason": "No UI procedure here.", "refs": []},
        {"index": 0, "assessment": "contradicted", "reason": "Header says USD.",
         "refs": [sample["refs"][0]["ref_id"]]}]
    result = check(sample, items)
    assert [i["index"] for i in result["items"]] == [0, 1]
    assert result["items"][0]["evidence"][0]["quote"] == "Header units: USD\r\n"
    assert result["assessment_origin"] == "model_proposal"
    assert result["semantic_status"] == "pending"
    assert result["publication_authorized"] is False


@pytest.mark.parametrize("change", ["missing", "repeat", "boolean", "negative", "extra", "no_ref",
    "fake_ref", "repeat_ref", "long_reason", "bad_assessment"])
def test_checker_rejects_missing_duplicate_or_unsupported_entries(sample, change):
    sample["payload"]["not_established"] = ["Unit is unknown."]
    item = {"index": 0, "assessment": "contradicted", "reason": "Header says USD.",
            "refs": [sample["refs"][0]["ref_id"]]}
    items = [item]
    if change == "missing":
        items = []
    elif change == "repeat":
        items *= 2
    elif change == "boolean":
        item["index"] = False
    elif change == "negative":
        item["index"] = -1
    elif change == "extra":
        item["approved"] = True
    elif change == "no_ref":
        item["refs"] = []
    elif change == "fake_ref":
        item["refs"] = ["fake"]
    elif change == "repeat_ref":
        item["refs"] *= 2
    elif change == "long_reason":
        item["reason"] = "x" * 1601
    else:
        item["assessment"] = "approved"
    with pytest.raises(ValueError):
        check(sample, items)


def test_checker_recursive_duplicate_keys_rejected():
    with pytest.raises(ValueError):
        parse_unknown_check('{"items":[{"index":0,"index":1}]}')


def test_empty_unknown_seed_is_valid_and_does_not_create_approval(sample):
    assert check(sample, [])["items"] == []
    assert patch(sample)["semantic_status"] == "pending"
