"""Position-bound evidence IDs for unpublished workflow drafts.

Original text is never stripped or normalized. IDs replace model-copied quotes;
source permissions and semantic/publishing boundaries remain unchanged.
"""

from __future__ import annotations

import hashlib
import json
import re

from enterprise_agent import workflow_rule_schema as v1
from enterprise_agent import workflow_rule_schema_v2 as v2

MAX_FRAGMENT_CHARS = 900
REF_FIELDS = v1.WINDOW_FIELDS | {"ref_id", "text_sha256"}


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf-8")


def _reference_id(value):
    return "workflow-ref-" + hashlib.sha256(_canonical(value)).hexdigest()[:24]


def build_evidence_refs(windows):
    """Cover each registered window exactly, by original lines then 900-char pieces.

    Registration/access must come from the trusted source adapter. This pure
    transformation does not establish source integrity or grant read access.
    Offsets count Python Unicode characters, not UTF-8 bytes.
    """
    if not isinstance(windows, list) or not 1 <= len(windows) <= 16:
        raise ValueError("Expected registered source windows")
    seen, result = set(), []
    for window in windows:
        if not isinstance(window, dict) or set(window) != v1.WINDOW_FIELDS:
            raise ValueError("Unexpected source window fields")
        identifier = v1._text(window["source_id"], 80)
        if identifier in seen:
            raise ValueError("Duplicate source window")
        seen.add(identifier)
        v1._text(window["trajectory_id"], 180)
        v1._text(window["source_version"])
        if (type(window["state_index"]) is not int or window["state_index"] < 0
                or not isinstance(window["field"], str)
                or window["field"] not in {"url", "accessibility_tree"}
                or not isinstance(window["source_hash"], str)
                or re.fullmatch(r"[0-9a-f]{64}", window["source_hash"]) is None):
            raise ValueError("Invalid source identity")
        start, end = window["char_start"], window["char_end"]
        if (type(start) is not int or type(end) is not int or not 0 <= start < end
                or not isinstance(window["text"], str) or len(window["text"]) != end - start):
            raise ValueError("Invalid source window extent")
        cursor = start
        for line in window["text"].splitlines(keepends=True):
            for local in range(0, len(line), MAX_FRAGMENT_CHARS):
                text = line[local:local + MAX_FRAGMENT_CHARS]
                ref = {**window, "char_start": cursor, "char_end": cursor + len(text),
                       "text": text, "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}
                result.append({**ref, "ref_id": _reference_id(ref)})
                cursor += len(text)
        if cursor != end:
            raise ValueError("Source window coverage mismatch")
    return result


def model_evidence_refs(refs):
    """Project trusted generated references to only IDs and exact visible text."""
    if not isinstance(refs, list) or not refs:
        raise ValueError("Expected evidence references")
    result = []
    for ref in refs:
        if not isinstance(ref, dict) or set(ref) != REF_FIELDS:
            raise ValueError("Unexpected evidence reference fields")
        identity = {key: value for key, value in ref.items() if key != "ref_id"}
        if ref["ref_id"] != _reference_id(identity):
            raise ValueError("Evidence reference identity mismatch")
        result.append({"ref_id": ref["ref_id"], "text": ref["text"]})
    return result


def parse_reference_draft(text):
    """Reuse v2's outer shape, size bound and recursive duplicate-key rejection."""
    return v2.parse_model_draft(text)


def bind_reference_draft(payload, windows, refs, verify_quote, *, formation_id):
    """Resolve exact positional references, producing the unchanged v2 bound shape.

    Rebuild the entire ref list from current windows before resolving IDs. Every
    cited fragment still passes the independent reader's current ACL/hash check.
    Local windows make a repeated sentence unambiguous without weakening v1.
    """
    rules = v2._validate_structure(payload)
    v1._text(formation_id, 180)
    expected = build_evidence_refs(windows)
    if not isinstance(refs, list) or _canonical(refs) != _canonical(expected):
        raise ValueError("Evidence references differ from current source windows")
    lookup = {ref["ref_id"]: ref for ref in expected}
    not_established = v1._texts(payload["not_established"])
    method_steps = v1._texts(payload["method_steps"])
    if not method_steps:
        raise ValueError("Expected at least one proposed method step")

    def clause(value):
        if not isinstance(value, dict) or set(value) != v1.CLAUSE_FIELDS:
            raise ValueError("Unexpected reference clause fields")
        text = v1._text(value["text"])
        evidence = value["evidence"]
        if not isinstance(evidence, list) or not 1 <= len(evidence) <= 4:
            raise ValueError("Every asserted clause needs one to four references")
        local_windows, quotes, seen = [], [], set()
        for item in evidence:
            if not isinstance(item, dict) or set(item) != {"ref_id"}:
                raise ValueError("Only a reference ID is accepted as model evidence")
            identifier = v1._text(item["ref_id"], 80)
            if identifier not in lookup or identifier in seen:
                raise ValueError("Unknown or repeated evidence reference")
            seen.add(identifier)
            ref = lookup[identifier]
            local_windows.append({**{key: ref[key] for key in v1.WINDOW_FIELDS},
                                  "source_id": identifier})
            quotes.append({"source_id": identifier, "quote": ref["text"]})
        translated = {"text": text, "evidence": quotes}
        single = {"object": translated, "condition": None, "action": translated,
                  "exceptions": [], "not_established": not_established,
                  "method_steps": method_steps}
        checked = v1.bind_draft(single, local_windows, verify_quote, formation_id=formation_id)
        return checked["object"]

    result = {"schema_version": "workflow-rule-draft-v2", "formation_id": formation_id,
              "status": "draft", "publication_authorized": False,
              "source_integrity": "verified", "semantic_status": "pending",
              "applicability": "not_evaluated", "task_effect": "not_evaluated",
              "object": clause(payload["object"]),
              "rules": [{"condition": None if rule["condition"] is None else clause(rule["condition"]),
                         "action": clause(rule["action"]),
                         "exceptions": [clause(item) for item in rule["exceptions"]],
                         "semantic_status": "pending"} for rule in rules],
              "not_established": not_established, "method_steps": method_steps}
    result["draft_id"] = "workflow-multi-draft-" + hashlib.sha256(_canonical(result)).hexdigest()[:24]
    return result
