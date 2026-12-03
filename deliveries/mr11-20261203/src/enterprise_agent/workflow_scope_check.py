"""Bounded known/gap fields for unapproved source-verification proposals.

The schema guarantees observable field boundaries and real source locations. It
does not decide entailment, prove absence, or authorize any memory publication.
"""
from __future__ import annotations

import json

from enterprise_agent import workflow_factored_check as previous
from enterprise_agent.workflow_rule_schema import _text

FIELDS_SYSTEM = previous.ANSWER_SYSTEM.split("Return JSON only:")[0] + """Return JSON only with exactly known and not_specified:
{"known":[{"statement":"one concrete source-supported statement","refs":["workflow-ref-..."]}],
 "not_specified":[{"aspect":"the particular unresolved aspect","limitation":"what this supplied source does not establish about that aspect"}]}.
Each list has zero to four items; at least one item across both lists is required.
Each known statement is at most 800 characters and needs one to six distinct
supplied reference IDs. Use at most six distinct IDs across the whole response;
retain headings and adjacent context when needed. An aspect is at most 180
characters and its limitation at most 800 characters. Keep the complete JSON
compact enough to fit 4000 characters. Return every needed fact within these
bounds, without Markdown fences or extra keys. An absent rule cannot be proved
by a single quotation; describe the limit to this source. No approval, external
knowledge, scores or private reasoning. Field names are proposed classifications
for later checking, not proof of correctness."""


def answer_messages(seed, question, group):
    if group not in {"FREE", "FIELDS"}:
        raise ValueError("Unsupported scope-check arm")
    messages = previous.answer_messages(seed, question, "BLIND")
    if group == "FIELDS":
        messages[0]["content"] = FIELDS_SYSTEM
    return messages


def bind_answer(text, seed, question, group, verify_quote):
    if group == "FREE":
        return previous.bind_answer(text, seed, question, verify_quote)
    if group != "FIELDS":
        raise ValueError("Unsupported scope-check arm")
    previous._source_content(seed)
    previous._question(question)
    fields = previous._json_object(text, {"known", "not_specified"})
    known, missing = fields["known"], fields["not_specified"]
    if (not isinstance(known, list) or not isinstance(missing, list)
            or len(known) > 4 or len(missing) > 4 or not (known or missing)):
        raise ValueError("Bounded nonempty response fields required")
    identifiers = []
    for item in known:
        if not isinstance(item, dict) or set(item) != {"statement", "refs"}:
            raise ValueError("Unexpected known-statement fields")
        _text(item["statement"], 800)
        refs = item["refs"]
        if not isinstance(refs, list) or not 1 <= len(refs) <= 6:
            raise ValueError("Each proposed known statement requires source references")
        if any(not isinstance(ref, str) for ref in refs) or len(set(refs)) != len(refs):
            raise ValueError("Repeated or invalid statement references")
        for ref in refs:
            if ref not in identifiers:
                identifiers.append(ref)
    if len(identifiers) > 6:
        raise ValueError("At most six distinct source references are allowed")
    for item in missing:
        if not isinstance(item, dict) or set(item) != {"aspect", "limitation"}:
            raise ValueError("Unexpected unspecified-aspect fields")
        _text(item["aspect"], 180)
        _text(item["limitation"], 800)
    # Keep every statement and limitation verbatim in the shared PATCH input.
    # A literal structural wrapper is not a semantic endorsement of its contents.
    answer = json.dumps(fields, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    _text(answer, 4000)
    bound = previous.bind_answer(json.dumps({"answer": answer, "refs": identifiers},
                                ensure_ascii=False), seed, question, verify_quote)
    bound["response_fields"] = fields
    bound["field_check"] = "structure_and_source_locations_only"
    return bound


revision_messages = previous.revision_messages
