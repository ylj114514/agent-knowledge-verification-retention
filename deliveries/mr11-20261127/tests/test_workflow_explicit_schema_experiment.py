import importlib.util
import json
import sys
from pathlib import Path

import pytest


def module():
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / "scripts"))
    spec = importlib.util.spec_from_file_location(
        "mr11_explicit", root / "scripts/run_memory_research_v11_explicit_schema.py"
    )
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def windows(m):
    # Controlled interface fixture only; it is not an effect-evaluation sample.
    text = "Scope sentence.\nA rule.\n"
    return {
        tid: [
            {
                "source_id": "source-1",
                "trajectory_id": tid,
                "state_index": 3,
                "field": "accessibility_tree",
                "char_start": 0,
                "char_end": len(text),
                "source_hash": "a" * 64,
                "source_version": "fixture-v1",
                "text": text,
            }
        ]
        for tid in m.SELECTED
    }


def test_only_common_structure_suffix_changes_no_source_or_order_change():
    m = module()
    old = m.previous.make_slots(windows(m))
    new = m.make_slots(windows(m))
    assert len(new) == 20
    for baseline, candidate in zip(old, new, strict=True):
        assert {k: v for k, v in candidate.items() if k != "messages"} == {
            k: v for k, v in baseline.items() if k != "messages"
        }
        assert candidate["messages"][1] == baseline["messages"][1]
        assert candidate["messages"][0]["content"].startswith(baseline["messages"][0]["content"])
        suffix = candidate["messages"][0]["content"][len(baseline["messages"][0]["content"]) :]
        assert suffix.startswith(m.SCHEMA_CLARIFICATION)
        example = json.loads(suffix[len(m.SCHEMA_CLARIFICATION) :])
        assert set(example) == {"object"} and set(example["object"]) == {"text", "evidence"}
        assert example["object"]["text"] and len(example["object"]["evidence"]) == 1
        assert "condition" not in example
    assert new[0]["messages"][1] == new[1]["messages"][1]


@pytest.mark.parametrize("group", ["QUOTE", "REF"])
@pytest.mark.parametrize("broken_object", ["scope without evidence", None, {"text": "scope"}])
def test_no_silent_evidence_repair_for_malformed_object(group, broken_object):
    m = module()
    slot = next(s for s in m.make_slots(windows(m)) if s["group"] == group)
    evidence = (
        [{"source_id": "source-1", "quote": "Scope sentence."}]
        if group == "QUOTE"
        else [{"ref_id": slot["refs"][0]["ref_id"]}]
    )
    clause = {"text": "fixture action", "evidence": evidence}
    payload = {
        "object": broken_object,
        "rules": [{"condition": None, "action": clause, "exceptions": []}],
        "not_established": [],
        "method_steps": ["fixture check"],
    }
    calls = []
    with pytest.raises(ValueError):
        m.previous.bind_output(slot, json.dumps(payload), lambda q: calls.append(q))
    assert calls == []
    assert payload["object"] == broken_object


def test_new_ledger_and_missing_replay_cannot_call_live_transport(tmp_path):
    m = module()
    f = m.Formation(tmp_path)
    assert f.inputs.is_relative_to(tmp_path / "runtime/memory_research/mr-v11" / m.VERSION)
    assert f.archive.parent.parent == f.inputs.parent
    assert f.authorization(f.ledger)["experiment_id"] == "mr-v8-mr11-explicit-schema-20261127"
    assert f.authorization(f.ledger)["limits"] == m.LIMITS
    with pytest.raises(FileNotFoundError):
        f.run()
    assert not f.ledger.exists()
    assert not f.auth.exists()
