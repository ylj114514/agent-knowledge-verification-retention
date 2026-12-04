"""Optional capacity comparison for unpublished source checks. Old freezes stay valid."""
from __future__ import annotations

import json

from enterprise_agent import workflow_factored_check as factored
from enterprise_agent import workflow_scope_check as scope
from enterprise_agent.workflow_rule_schema import _text

SYSTEMS = {
    "CAP6": scope.FIELDS_SYSTEM,
    "CAP24": scope.FIELDS_SYSTEM.replace("six distinct IDs across", "24 distinct IDs across"),
}


def answer_messages(seed, question, group):
    messages = scope.answer_messages(seed, question, "FIELDS")
    messages[0]["content"] = SYSTEMS[group]
    return messages


def bind_answer(text, seed, question, group, verify_quote):
    if group == "CAP6":
        return scope.bind_answer(text, seed, question, "FIELDS", verify_quote)
    if group != "CAP24":
        raise ValueError("Unknown reference capacity")

    fields = factored._json_object(text, {"known", "not_specified"})
    known = fields["known"]
    if not isinstance(known, list) or len(known) > 4:
        raise ValueError("Expected at most four known statements")
    compact = json.dumps(fields, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    _text(compact, 4000)
    # Each original statement passes both legacy validators. No statement is
    # shortened, no reference is dropped, and the PATCH receives the full JSON.
    evidence = {}
    for index, statement in enumerate(known or [None]):
        part = {"known": [statement] if known else [],
                "not_specified": fields["not_specified"] if index == 0 else []}
        bound = scope.bind_answer(json.dumps(part, ensure_ascii=False), seed, question,
                                  "FIELDS", verify_quote)
        evidence.update(zip(bound["refs"], bound["evidence"], strict=True))
    return {**bound, "answer": compact, "response_fields": fields,
            "refs": list(evidence), "evidence": list(evidence.values())}


revision_messages = scope.revision_messages
