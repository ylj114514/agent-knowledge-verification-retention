import importlib.util
import json
import sys
from pathlib import Path

import pytest


def module():
    root = Path(__file__).resolve().parents[1]
    path = root / "scripts/run_memory_research_v11_evidence_refs.py"
    sys.path.insert(0, str(root / "scripts"))
    spec = importlib.util.spec_from_file_location("mr11_refs", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def windows(m):
    # Controlled transport fixture, never a public performance example.
    text = "\nFirst paragraph.\nRepeated.\nRepeated.\n"
    return {
        tid: [
            {
                "source_id": "source-1",
                "trajectory_id": tid,
                "state_index": 3,
                "field": "accessibility_tree",
                "char_start": 7,
                "char_end": 7 + len(text),
                "source_hash": "a" * 64,
                "source_version": "fixture-v1",
                "text": text,
            }
        ]
        for tid in m.SELECTED
    }


def test_same_complete_input_twenty_slots_and_balanced_order():
    m = module()
    ww = windows(m)
    slots = m.make_slots(ww)
    assert len(slots) == 20 and len({r["slot_id"] for r in slots}) == 20
    for i in range(0, 20, 2):
        a, b = slots[i : i + 2]
        assert a["messages"][1] == b["messages"][1]
        value = json.loads(a["messages"][1]["content"])
        assert set(value) == {"source_windows"}
        parts = value["source_windows"][0]["fragments"]
        assert all(set(p) == {"ref_id", "text"} for p in parts)
        assert "".join(p["text"] for p in parts) == ww[a["source_id"]][0]["text"]
        assert a["group"] != slots[i + 10 if i < 10 else i - 10]["group"]
    assert all(v.startswith(m.COMMON) for v in m.systems().values())
    assert m.MAX_OUTPUT_TOKENS == 3000 and m.LIMITS["model_requests"] == 40


def test_authority_and_unregistered_groups_are_rejected(tmp_path):
    m = module()
    slot = m.make_slots(windows(m))[0]
    with pytest.raises(ValueError):
        m.bind_output(slot, '{"published":true}', lambda x: True)
    slot["group"] = "INVENTED"
    with pytest.raises(ValueError):
        m.bind_output(slot, "{}", lambda x: True)
    f = m.Formation(tmp_path)
    assert f.archive.is_relative_to(
        tmp_path / "runtime/memory_research/mr-v11/20261126-evidence-refs-v1"
    )
    assert "evidence-refs-20261126" in f.authorization(f.ledger)["experiment_id"]


def test_new_runner_reuses_frozen_accounted_request_path():
    m = module()
    from run_memory_research_v11_multirule import Formation as Base

    assert m.Formation.run is Base.run
    assert m.Formation.verify is Base.verify
