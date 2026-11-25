"""Source-bound, unpublished workflow drafts; no approval or semantic classifier."""

from __future__ import annotations

import hashlib
import json


FIELDS = {"object", "condition", "action", "exceptions", "not_established", "method_steps"}
CLAUSE_FIELDS = {"text", "evidence"}
WINDOW_FIELDS = {"source_id", "trajectory_id", "state_index", "field", "char_start",
                 "char_end", "source_hash", "source_version", "text"}


def _text(value, cap=2000):
    if not isinstance(value, str) or not value.strip() or len(value) > cap:
        raise ValueError("Expected bounded nonempty text")
    return value


def _texts(value, cap=8):
    if not isinstance(value, list) or len(value) > cap:
        raise ValueError("Expected a bounded text list")
    return [_text(item) for item in value]


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field")
        result[key] = value
    return result


def parse_model_draft(text):
    """Reject wrappers, duplicate keys and extra model-supplied state fields."""
    _text(text, 24000)
    value = json.loads(text, object_pairs_hook=_unique_object)
    if not isinstance(value, dict) or set(value) != FIELDS:
        raise ValueError("Unexpected draft fields")
    return value


def bind_draft(payload, windows, verify_quote, *, formation_id):
    """Bind exact quotes to registered windows using an independent source reader.

    String equality proves only source alignment. Model assertions remain pending.
    The callback must enforce source registration, version and current read access.
    """
    _text(formation_id, 180)
    if not isinstance(payload, dict) or set(payload) != FIELDS:
        raise ValueError("Unexpected draft fields")
    if not isinstance(windows, list) or not 1 <= len(windows) <= 16:
        raise ValueError("Expected registered source windows")
    sources = {}
    for window in windows:
        if not isinstance(window, dict) or set(window) != WINDOW_FIELDS:
            raise ValueError("Unexpected source window fields")
        identifier = _text(window["source_id"], 80)
        if identifier in sources:
            raise ValueError("Duplicate source window")
        start, end = window["char_start"], window["char_end"]
        if (type(start) is not int or type(end) is not int or not 0 <= start < end
                or not isinstance(window["text"], str) or len(window["text"]) != end - start):
            raise ValueError("Invalid source window extent")
        sources[identifier] = window

    def clause(value):
        if not isinstance(value, dict) or set(value) != CLAUSE_FIELDS:
            raise ValueError("Unexpected clause fields")
        text = _text(value["text"])
        evidence = value["evidence"]
        if not isinstance(evidence, list) or not 1 <= len(evidence) <= 4:
            raise ValueError("Every asserted clause needs bounded source evidence")
        bound = []
        for item in evidence:
            if not isinstance(item, dict) or set(item) != {"source_id", "quote"}:
                raise ValueError("Unexpected evidence fields")
            identifier, quote = _text(item["source_id"], 80), _text(item["quote"], 6000)
            window = sources.get(identifier)
            if window is None:
                raise ValueError("Evidence source was not provided")
            position = window["text"].find(quote)
            if position < 0 or window["text"].find(quote, position + 1) >= 0:
                raise ValueError("Quote is absent or ambiguous in its source window")
            locator = {key: window[key] for key in
                       ("trajectory_id", "state_index", "field", "source_hash", "source_version")}
            locator.update(char_start=window["char_start"] + position,
                           char_end=window["char_start"] + position + len(quote), quote=quote)
            checked = verify_quote(locator)
            if not isinstance(checked, dict) or (checked.get("source_integrity") is not True or checked.get("status") != "matched"):
                raise ValueError("Source reader did not verify the quote")
            bound.append(locator)
        return {"text": text, "evidence": bound, "semantic_status": "pending"}

    exceptions = payload["exceptions"]
    if not isinstance(exceptions, list) or len(exceptions) > 8:
        raise ValueError("Expected a bounded exception list")
    result = {"schema_version": "workflow-rule-draft-v1", "formation_id": formation_id,
              "status": "draft", "publication_authorized": False,
              "source_integrity": "verified", "semantic_status": "pending",
              "applicability": "not_evaluated", "task_effect": "not_evaluated",
              "object": clause(payload["object"]),
              "condition": None if payload["condition"] is None else clause(payload["condition"]),
              "action": clause(payload["action"]),
              "exceptions": [clause(item) for item in exceptions],
              "not_established": _texts(payload["not_established"]),
              "method_steps": _texts(payload["method_steps"])}
    if not result["method_steps"]:
        raise ValueError("Expected at least one proposed method step")
    encoded = json.dumps(result, ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf-8")
    result["draft_id"] = "workflow-draft-" + hashlib.sha256(encoded).hexdigest()[:24]
    return result
