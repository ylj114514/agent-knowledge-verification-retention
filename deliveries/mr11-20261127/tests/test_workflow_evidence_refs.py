"""Offline controlled fixtures for reference integrity; not public task scores."""

import copy
import hashlib
import json

import pytest

from enterprise_agent import workflow_rule_schema_v2 as v2
from enterprise_agent.workflow_evidence_refs import (
    build_evidence_refs, model_evidence_refs, parse_reference_draft, bind_reference_draft,
)
from enterprise_agent.workflow_source_adapter import RegisteredWorkflowSource, WorkflowSourceError


@pytest.fixture
def sample(tmp_path):
    prefix = "Outside the visible window.\n"
    text = ("Header units: USD\r\nRepeated sentence.\nMiddle note.\nRepeated sentence.\n"
            + "\n\t \r\n" + "长🙂" * 951 + "\r\n"
            + "".join(f"Line {i}: retain this context.\n" for i in range(24)) + "Tail  ")
    full = prefix + text + "\nOutside suffix."
    source = {"trajectory_id": "fixture", "states": [
        {"state_index": 0, "url": "https://example.invalid/guide", "action": None,
         "accessibility_tree": full}]}
    path = tmp_path / "source.json"
    path.write_text(json.dumps(source, ensure_ascii=False), encoding="utf-8")
    manifest = [{"trajectory_id": "fixture", "relative_path": "source.json",
                 "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "version": "fixture-v1"}]
    adapter = RegisteredWorkflowSource(tmp_path, manifest, {"fixture"})
    window = {"source_id": "visible", **adapter.metadata("fixture"), "state_index": 0,
              "field": "accessibility_tree", "char_start": len(prefix),
              "char_end": len(prefix) + len(text), "text": text}
    refs = build_evidence_refs([window])
    repeated = [r for r in refs if r["text"] == "Repeated sentence.\n"]
    def clause(body, ref):
        return {"text": body, "evidence": [{"ref_id": ref["ref_id"]}]}
    payload = {"object": clause("Header unit context", refs[0]),
               "rules": [{"condition": clause("Condition at first location", repeated[0]),
                          "action": clause("Action at later location", repeated[1]), "exceptions": []}],
               "not_established": [], "method_steps": ["Check current original context."]}
    return {"windows": [window], "refs": refs, "payload": payload,
            "adapter": adapter, "path": path, "manifest": manifest, "full": full}


def bind(sample, callback=None):
    return bind_reference_draft(sample["payload"], sample["windows"], sample["refs"],
                                callback or sample["adapter"].verify_quote, formation_id="offline-fixture")


def test_exact_coverage_keeps_unicode_crlf_blank_lines_and_spaces(sample):
    window, refs = sample["windows"][0], sample["refs"]
    assert len(refs) > 16
    assert "".join(r["text"] for r in refs) == window["text"]
    assert any(not r["text"].strip() for r in refs)
    cursor = window["char_start"]
    for ref in refs:
        assert ref["char_start"] == cursor
        assert 1 <= len(ref["text"]) <= 900
        assert ref["char_end"] - ref["char_start"] == len(ref["text"])
        assert sample["full"][ref["char_start"]:ref["char_end"]] == ref["text"]
        assert hashlib.sha256(ref["text"].encode("utf-8")).hexdigest() == ref["text_sha256"]
        cursor = ref["char_end"]
    assert cursor == window["char_end"]
    assert [len(r["text"]) for r in refs if "长" in r["text"]] == [900, 900, 104]


def test_ids_are_stable_and_bind_each_source_identity_component(sample):
    original = sample["refs"]
    assert build_evidence_refs(sample["windows"]) == original
    assert len({r["ref_id"] for r in original}) == len(original)
    assert all(len(r["ref_id"].split("-")[-1]) >= 24 for r in original)
    changes = {"source_id": "other-window", "trajectory_id": "other-trajectory",
               "source_version": "fixture-v2", "source_hash": "0" * 64, "state_index": 1,
               "field": "url"}
    for field, value in changes.items():
        windows = copy.deepcopy(sample["windows"])
        windows[0][field] = value
        assert build_evidence_refs(windows)[0]["ref_id"] != original[0]["ref_id"]
    windows = copy.deepcopy(sample["windows"])
    windows[0]["char_start"] += 1
    windows[0]["char_end"] += 1
    assert build_evidence_refs(windows)[0]["ref_id"] != original[0]["ref_id"]


def test_projection_exposes_only_ids_and_unchanged_text(sample):
    projected = model_evidence_refs(sample["refs"])
    assert all(set(r) == {"ref_id", "text"} for r in projected)
    assert "".join(r["text"] for r in projected) == sample["windows"][0]["text"]
    assert all("quote" not in r and "source_hash" not in r for r in projected)
    projected[0]["text"] = "caller mutation"
    assert sample["refs"][0]["text"] != "caller mutation"


def test_equal_text_at_distinct_positions_is_unambiguous(sample):
    result = bind(sample)
    condition = result["rules"][0]["condition"]["evidence"][0]
    action = result["rules"][0]["action"]["evidence"][0]
    assert condition["quote"] == action["quote"] == "Repeated sentence.\n"
    assert condition["char_start"] < action["char_start"]
    for locator in (condition, action):
        assert sample["adapter"].verify_quote(locator)["source_integrity"] is True
    assert result["status"] == "draft" and result["publication_authorized"] is False
    assert result["semantic_status"] == "pending"
    assert result["applicability"] == result["task_effect"] == "not_evaluated"


def test_identical_bound_output_to_v2_when_quotes_are_unique(sample):
    refs = sample["refs"]
    sample["payload"]["rules"][0]["condition"] = None
    middle = next(r for r in refs if r["text"] == "Middle note.\n")
    sample["payload"]["rules"][0]["action"]["evidence"] = [{"ref_id": middle["ref_id"]}]
    literal = copy.deepcopy(sample["payload"])
    lookup = {r["ref_id"]: r for r in refs}
    for clause in [literal["object"], literal["rules"][0]["action"]]:
        clause["evidence"] = [{"source_id": lookup[e["ref_id"]]["source_id"],
                               "quote": lookup[e["ref_id"]]["text"]} for e in clause["evidence"]]
    expected = v2.bind_draft(literal, sample["windows"], sample["adapter"].verify_quote,
                             formation_id="offline-fixture")
    assert bind(sample) == expected


@pytest.mark.parametrize("change", ["hash", "text", "position", "bool_position", "extra", "remove", "reorder"])
def test_ref_catalog_must_match_rebuilt_windows_exactly(sample, change):
    if change == "hash":
        sample["refs"][0]["source_hash"] = "0" * 64
    elif change == "text":
        sample["refs"][0]["text"] = "invented"
    elif change == "position":
        sample["refs"][0]["char_start"] += 1
    elif change == "bool_position":
        sample["refs"][0]["state_index"] = False
    elif change == "extra":
        sample["refs"][0]["answer"] = "forbidden"
    elif change == "remove":
        sample["refs"].pop()
    else:
        sample["refs"].reverse()
    with pytest.raises(ValueError):
        bind(sample, lambda locator: pytest.fail("Untrusted ref catalog reached source reader"))


@pytest.mark.parametrize("identity", ["source_hash", "source_version"])
def test_forged_window_and_rebuilt_ids_still_fail_real_source_verification(sample, identity):
    sample["windows"][0][identity] = "0" * 64 if identity == "source_hash" else "fake-v2"
    sample["refs"] = build_evidence_refs(sample["windows"])
    sample["payload"]["object"]["evidence"] = [{"ref_id": sample["refs"][0]["ref_id"]}]
    with pytest.raises(ValueError, match="did not verify"):
        bind(sample)


def test_source_drift_and_permissions_use_existing_adapter(sample):
    denied = RegisteredWorkflowSource(sample["path"].parent, sample["manifest"], set())
    with pytest.raises(WorkflowSourceError, match="^source_unavailable$"):
        bind(sample, denied.verify_quote)
    sample["path"].write_text("source was changed", encoding="utf-8")
    with pytest.raises(WorkflowSourceError, match="^source_changed$"):
        bind(sample)


@pytest.mark.parametrize("value", ["", "  ", "unknown-ref", None, 1, [], "x" * 81])
def test_empty_unknown_and_invalid_reference_id_is_rejected(sample, value):
    sample["payload"]["object"]["evidence"] = [{"ref_id": value}]
    with pytest.raises(ValueError):
        bind(sample)


@pytest.mark.parametrize("where", ["root", "rule", "clause", "evidence"])
@pytest.mark.parametrize("field", ["status", "answer"])
def test_extra_state_or_answer_cannot_enter_any_model_layer(sample, where, field):
    p = sample["payload"]
    targets = {"root": p, "rule": p["rules"][0], "clause": p["object"],
               "evidence": p["object"]["evidence"][0]}
    targets[where][field] = "forbidden"
    with pytest.raises(ValueError):
        bind(sample)


def test_model_cannot_supply_its_own_quote_or_locator(sample):
    sample["payload"]["object"]["evidence"][0]["quote"] = "invented"
    with pytest.raises(ValueError):
        bind(sample)


@pytest.mark.parametrize("limit", ["zero_refs", "five_refs", "repeat_ref", "nine_rules",
                                   "nine_exceptions", "nine_steps", "empty_steps", "long_clause"])
def test_original_clause_rule_and_shared_limits_remain_bounded(sample, limit):
    p = sample["payload"]
    if limit == "zero_refs":
        p["object"]["evidence"] = []
    elif limit == "five_refs":
        p["object"]["evidence"] = [{"ref_id": r["ref_id"]} for r in sample["refs"][:5]]
    elif limit == "repeat_ref":
        p["object"]["evidence"] *= 2
    elif limit == "nine_rules":
        p["rules"] *= 9
    elif limit == "nine_exceptions":
        p["rules"][0]["exceptions"] = [copy.deepcopy(p["object"]) for _ in range(9)]
    elif limit == "nine_steps":
        p["method_steps"] *= 9
    elif limit == "empty_steps":
        p["method_steps"] = []
    else:
        p["object"]["text"] = "x" * 2001
    with pytest.raises(ValueError):
        bind(sample)


def test_blank_reference_is_retained_but_cannot_evade_v1_nonblank_quote_requirement(sample):
    blank = next(r for r in sample["refs"] if not r["text"].strip())
    sample["payload"]["object"]["evidence"] = [{"ref_id": blank["ref_id"]}]
    with pytest.raises(ValueError):
        bind(sample)


def test_reference_parser_rejects_duplicates_wrappers_and_oversized_output(sample):
    text = json.dumps(sample["payload"])
    assert parse_reference_draft(text) == sample["payload"]
    for malformed in (text.replace('"ref_id":', '"ref_id":"duplicate","ref_id":', 1),
                      "```json\n" + text + "\n```", " " * 24001):
        with pytest.raises(ValueError):
            parse_reference_draft(malformed)


@pytest.mark.parametrize("field,value", [("char_start", True), ("char_end", -1),
    ("state_index", False), ("field", []), ("source_hash", "not-a-hash"), ("text", 1)])
def test_invalid_window_shape_and_scalar_types_are_rejected(sample, field, value):
    sample["windows"][0][field] = value
    with pytest.raises(ValueError):
        build_evidence_refs(sample["windows"])


def test_all_inputs_remain_unmodified_and_no_semantic_approval_is_inferred(sample):
    before = copy.deepcopy((sample["payload"], sample["windows"], sample["refs"]))
    first = bind(sample)
    assert bind(sample) == first
    assert before == (sample["payload"], sample["windows"], sample["refs"])
    sample["payload"]["rules"][0]["condition"]["text"] = "Only this situation permits any operation"
    result = bind(sample)
    assert result["rules"][0]["condition"]["semantic_status"] == "pending"
    assert result["draft_id"] != first["draft_id"]
