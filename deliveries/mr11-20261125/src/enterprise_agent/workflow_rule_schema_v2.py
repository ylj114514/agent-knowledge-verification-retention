"""Source-bound conditional rule groups, still unpublished and semantically pending.

Only the representation changes from v1. A missing condition never establishes
universal applicability. Shared fields and the total exception budget retain v1
limits; each rule uses the unchanged v1 source/permission validation.
"""

from __future__ import annotations

import hashlib
import json

from enterprise_agent import workflow_rule_schema as v1

FIELDS = {"object", "rules", "not_established", "method_steps"}
RULE_FIELDS = {"condition", "action", "exceptions"}
MAX_RULES = 8
MAX_TOTAL_EXCEPTIONS = 8


def _validate_structure(payload):
    if not isinstance(payload, dict) or set(payload) != FIELDS:
        raise ValueError("Unexpected multi-rule draft fields")
    rules = payload["rules"]
    if not isinstance(rules, list) or not 1 <= len(rules) <= MAX_RULES:
        raise ValueError("Expected one to eight conditional rules")
    total_exceptions = 0
    for rule in rules:
        if not isinstance(rule, dict) or set(rule) != RULE_FIELDS:
            raise ValueError("Unexpected conditional rule fields")
        if not isinstance(rule["exceptions"], list):
            raise ValueError("Expected a bounded exception list")
        total_exceptions += len(rule["exceptions"])
    if total_exceptions > MAX_TOTAL_EXCEPTIONS:
        raise ValueError("Expected at most eight exceptions across all rules")
    return rules


def parse_model_draft(text):
    """Use v1's text bound and recursive duplicate-key rejection, without wrappers."""
    v1._text(text, 24000)
    payload = json.loads(text, object_pairs_hook=v1._unique_object)
    _validate_structure(payload)
    return payload


def bind_draft(payload, windows, verify_quote, *, formation_id):
    """Bind all rules or reject the draft; never silently retain valid fragments.

    The callback is the unchanged independent reader and must enforce registered
    source versions and current access. Exact quotation is not semantic approval.
    Proposed method_steps and not_established remain unverified model assertions.
    """
    rules = _validate_structure(payload)
    bound = []
    for rule in rules:
        single = {"object": payload["object"], **rule,
                  "not_established": payload["not_established"],
                  "method_steps": payload["method_steps"]}
        bound.append(v1.bind_draft(single, windows, verify_quote, formation_id=formation_id))
    first = bound[0]
    result = {"schema_version": "workflow-rule-draft-v2", "formation_id": formation_id,
              "status": "draft", "publication_authorized": False,
              "source_integrity": "verified", "semantic_status": "pending",
              "applicability": "not_evaluated", "task_effect": "not_evaluated",
              "object": first["object"],
              "rules": [{"condition": item["condition"], "action": item["action"],
                         "exceptions": item["exceptions"], "semantic_status": "pending"}
                        for item in bound],
              "not_established": first["not_established"],
              "method_steps": first["method_steps"]}
    encoded = json.dumps(result, ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf-8")
    result["draft_id"] = "workflow-multi-draft-" + hashlib.sha256(encoded).hexdigest()[:24]
    return result
