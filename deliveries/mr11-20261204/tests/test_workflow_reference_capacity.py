"""Controlled capacity regression. No model calls or semantic scores."""
import json

import pytest

from enterprise_agent import workflow_reference_capacity as capacity
from enterprise_agent.workflow_evidence_refs import build_evidence_refs, model_evidence_refs


def sample():
    text = "".join(f"Line {i}\n" for i in range(30))
    windows = [{"trajectory_id": "fixture", "state_index": 3, "field": "accessibility_tree",
                "source_hash": "a" * 64, "source_version": "v1", "source_id": "fixture",
                "char_start": 0, "char_end": len(text), "text": text}]
    refs = build_evidence_refs(windows)
    seed = {"windows": windows, "refs": refs, "source_content": {"source_windows": [
        {"source_id": "fixture", "fragments": model_evidence_refs(refs)}]}}
    ids = [r["ref_id"] for r in refs]
    fields = {"known": [{"statement": f"Claim {i}", "refs": ids[i:i + 6]}
                        for i in range(0, 24, 6)], "not_specified": []}
    return seed, fields


def bind(seed, fields, arm, *, denied=False):
    def verify(locator):
        return {"source_integrity": not denied, "status": "matched"}
    return capacity.bind_answer(json.dumps(fields), seed, {"index": 0, "question": "What?"}, arm, verify)


def test_24_distinct_and_legacy_boundaries():
    seed, fields = sample()
    with pytest.raises(ValueError):
        bind(seed, fields, "CAP6")
    result = bind(seed, fields, "CAP24")
    assert json.loads(result["answer"]) == fields
    assert len(result["refs"]) == len(result["evidence"]) == 24
    assert result["semantic_status"] == "pending" and result["publication_authorized"] is False
    fields["known"] = fields["known"][:1]
    assert bind(seed, fields, "CAP6") == bind(seed, fields, "CAP24")


@pytest.mark.parametrize("invalid", ["foreign", "duplicate", "seven", "fifth", "oversize", "denied", "tampered"])
def test_capacity_keeps_rejections(invalid):
    seed, fields = sample()
    refs = fields["known"][-1]["refs"]
    if invalid == "foreign":
        refs[-1] = "unregistered"
    elif invalid == "duplicate":
        refs[-1] = refs[0]
    elif invalid == "seven":
        refs.append(seed["refs"][-1]["ref_id"])
    elif invalid == "fifth":
        fields["known"].append(fields["known"][0])
    elif invalid == "oversize":
        fields["not_specified"] = [{"aspect": "x", "limitation": "x" * 799}] * 4
    elif invalid == "tampered":
        seed["refs"][-1]["source_version"] = "v2"
    with pytest.raises(ValueError):
        bind(seed, fields, "CAP24", denied=invalid == "denied")
