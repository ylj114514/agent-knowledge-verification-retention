"""Bounded edits of unpublished workflow unknowns, never semantic approval.

Checker assessments are model proposals. Source matching proves provenance only;
only the protected-fields hash gives an automatic preservation guarantee.
"""

from __future__ import annotations

import copy
import hashlib
import json

from enterprise_agent import workflow_rule_schema as v1
from enterprise_agent.workflow_evidence_refs import bind_reference_draft

PROTECTED_FIELDS = ("object", "rules", "method_steps")


def protected_hash(payload):
    value = {key: payload[key] for key in PROTECTED_FIELDS}
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _parse(text, fields):
    v1._text(text, 24000)
    def invalid_constant(value):
        raise ValueError("Non-finite JSON constant")
    value = json.loads(text, object_pairs_hook=v1._unique_object,
                       parse_constant=invalid_constant)
    if not isinstance(value, dict) or set(value) != fields:
        raise ValueError("Unexpected bounded-edit fields")
    return value


def parse_unknown_check(text):
    return _parse(text, {"items"})


def parse_not_established_patch(text):
    value = _parse(text, {"not_established"})
    v1._texts(value["not_established"])
    return value


def apply_not_established_patch(seed_payload, patch_payload, windows, refs,
                                verify_quote, *, formation_id):
    """Replace one list on a copy; validate original and resulting source bindings."""
    if not isinstance(patch_payload, dict) or set(patch_payload) != {"not_established"}:
        raise ValueError("Only not_established may be edited")
    replacement = v1._texts(patch_payload["not_established"])
    bind_reference_draft(seed_payload, windows, refs, verify_quote, formation_id=formation_id)
    before = protected_hash(seed_payload)
    updated = copy.deepcopy(seed_payload)
    updated["not_established"] = list(replacement)
    after = protected_hash(updated)
    if before != after:
        raise ValueError("Protected fields changed")
    result = bind_reference_draft(updated, windows, refs, verify_quote, formation_id=formation_id)
    result["protected_fields"] = {"before_sha256": before, "after_sha256": after,
                                  "unchanged": True}
    return result


def validate_unknown_check(payload, seed_payload, windows, refs, verify_quote, *, formation_id):
    """Require one scoped proposal per original unknown and real positional refs."""
    bind_reference_draft(seed_payload, windows, refs, verify_quote, formation_id=formation_id)
    if not isinstance(payload, dict) or set(payload) != {"items"}:
        raise ValueError("Unexpected unknown-check fields")
    items = payload["items"]
    count = len(seed_payload["not_established"])
    if not isinstance(items, list) or len(items) != count:
        raise ValueError("Every original unknown needs exactly one check")
    lookup = {ref["ref_id"]: ref for ref in refs}
    bound, seen = [], set()
    for item in items:
        if not isinstance(item, dict) or set(item) != {"index", "assessment", "reason", "refs"}:
            raise ValueError("Unexpected unknown-check item fields")
        index = item["index"]
        if type(index) is not int or not 0 <= index < count or index in seen:
            raise ValueError("Unknown index missing, repeated or invalid")
        seen.add(index)
        assessment = item["assessment"]
        if not isinstance(assessment, str) or assessment not in {"supported_gap", "contradicted", "uncertain"}:
            raise ValueError("Unknown assessment")
        reason = v1._text(item["reason"], 1600)
        identifiers = item["refs"]
        if not isinstance(identifiers, list) or len(identifiers) > 4:
            raise ValueError("Expected up to four references")
        if assessment == "contradicted" and not identifiers:
            raise ValueError("A contradiction proposal needs source evidence")
        quotes, ref_seen = [], set()
        for identifier in identifiers:
            v1._text(identifier, 80)
            if identifier not in lookup or identifier in ref_seen:
                raise ValueError("Unknown or repeated evidence reference")
            ref_seen.add(identifier)
            ref = lookup[identifier]
            locator = {key: ref[key] for key in ("trajectory_id", "state_index", "field",
                        "source_hash", "source_version", "char_start", "char_end")}
            locator["quote"] = v1._text(ref["text"], 6000)
            checked = verify_quote(locator)
            if not isinstance(checked, dict) or checked.get("status") != "matched" or checked.get("source_integrity") is not True:
                raise ValueError("Source reader did not verify the check quote")
            quotes.append(locator)
        bound.append({"index": index, "original_text": seed_payload["not_established"][index],
                      "assessment": assessment, "reason": reason, "evidence": quotes,
                      "semantic_status": "pending"})
    return {"schema_version": "workflow-unknown-check-v1", "formation_id": formation_id,
            "items": sorted(bound, key=lambda item: item["index"]),
            "source_integrity": "verified", "semantic_status": "pending",
            "publication_authorized": False, "assessment_origin": "model_proposal"}
