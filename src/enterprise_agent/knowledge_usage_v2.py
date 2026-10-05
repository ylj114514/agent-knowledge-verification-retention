"""Versioned, evaluator-only observations of explicitly defined method steps.

This does not alter v1 ``used_verified`` history and never establishes causality.
Contracts come from an external reviewed mapping, not model tool arguments.
"""

from __future__ import annotations

import json
import re
from copy import deepcopy

from enterprise_agent.tools import AMOUNT_UNITS, deterministic_calculate, number

SCORER_VERSION = "method-execution-v2"
OUTCOMES = {"no_applicable_knowledge", "found_not_used", "correct_execution",
            "misused_inapplicable", "needs_human_review"}
STEP_KINDS = {"read_original", "header_unit", "check_period", "check_metric", "calculate"}
_UNITS = re.compile(r"百万元|亿元|万元|千元|元|%|％")


def _object(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (ValueError, TypeError):
            return {}
    return value if isinstance(value, dict) else {}


def normalize_observations(observations):
    """Accept decoded export events or raw SQLite JSON event columns."""
    result = []
    for row in observations:
        if not isinstance(row, dict) or type(row.get("event_id")) is not int:
            continue
        result.append({**row, "result": _object(row.get("result")),
                       "arguments": _object(row.get("arguments"))})
    return sorted(result, key=lambda row: row["event_id"])


def _compact(value):
    return "".join(str(value).split())


def _source_rows(rows, context):
    documents = set(context.get("doc_ids", []))
    companies = set(context.get("companies", []))
    sources = []
    for row in rows:
        value = row["result"]
        if (row.get("name") != "read_source_page" or not value.get("source_file_hash_verified")
                or not value.get("source_version") or not isinstance(value.get("raw_text"), str)
                or value.get("doc_id") not in documents
                or (companies and value.get("company") not in companies)):
            continue
        sources.append(row)
    return sources


def _claim_checks(rows, claim_id):
    return [row for row in rows if row.get("name") == "check_claim"
            and row["result"].get("claim_id") == claim_id
            and row["result"].get("claim", {}).get("claim_kind") == "numeric_fact"]


def _matching_source(check, sources):
    result = check["result"]
    row = result.get("observed_row") or {}
    pairs = {(item.get("doc_id"), item.get("source_version") or item.get("sha256"))
             for item in result.get("evidence", [])}
    return [source for source in sources if source["event_id"] < check["event_id"]
            and (source["result"].get("doc_id"), source["result"].get("source_version")) in pairs
            and (not row or (source["result"]["doc_id"] == row.get("doc_id")
                             and source["result"].get("pdf_page") == row.get("pdf_page")))]


def _header_match(step, check, sources):
    result = check["result"]
    observed = result.get("observed_row") or {}
    unit = result.get("observed_unit")
    if ("unit" not in result.get("checked_fields", []) or not observed
            or unit not in step.get("units", list(AMOUNT_UNITS))):
        return None
    labels = step.get("row_labels", [])
    if labels and result.get("claim", {}).get("row_label") not in labels:
        return None
    for source in _matching_source(check, sources):
        lines = source["result"]["raw_text"].splitlines()
        position = observed.get("line_number", 0) - source["result"].get("line_start", 1)
        if not 0 <= position < len(lines) or _compact(lines[position]) != _compact(observed.get("line", "")):
            continue
        for index in range(position - 1, max(-1, position - 16), -1):
            if "单位" not in lines[index]:
                continue
            found = {"%" if value == "％" else value for value in _UNITS.findall(lines[index])}
            if found == {unit}:
                return {"event_ids": [source["event_id"], check["event_id"]],
                        "completion_event_id": check["event_id"],
                        "fields": ["raw_header_unit", "observed_unit", "row_unit_binding"],
                        "header_line": source["result"].get("line_start", 1) + index,
                        "unit": unit}
            break
    return None


def _period_match(check, sources):
    result = check["result"]
    binding = result.get("period_binding") or {}
    claim = result.get("claim") or {}
    if ("report_period" not in result.get("checked_fields", [])
            or not binding.get("heading") or len(binding.get("years", [])) != 1):
        return None
    source = next((row for row in _matching_source(check, sources)
                   if _compact(binding["heading"]) in _compact(row["result"]["raw_text"])), None)
    if source is None:
        return None
    actual_year = binding["years"][0]
    if actual_year != claim.get("report_period") and not (
            result.get("status") == "contradicted"
            and "company_or_period_mismatch" in result.get("issue_types", [])):
        return None
    return {"event_ids": [source["event_id"], check["event_id"]],
            "completion_event_id": check["event_id"], "fields": ["raw_period_heading", "report_period"],
            "source_period": actual_year, "claim_period": claim.get("report_period")}


def _metric_match(step, check, sources):
    result = check["result"]
    claim = result.get("claim") or {}
    labels = step.get("row_labels", [])
    required = step.get("required_context", [])
    if (not labels or not required or claim.get("row_label") not in labels
            or not {"row_label", "required_context"}.issubset(result.get("checked_fields", []))
            or not set(required).issubset(claim.get("required_context", []))
            or not result.get("observed_row")):
        return None
    for source in _matching_source(check, sources):
        if all(_compact(token) in _compact(source["result"]["raw_text"]) for token in required):
            return {"event_ids": [source["event_id"], check["event_id"]],
                    "completion_event_id": check["event_id"],
                    "fields": ["exact_metric_row", "required_context_quote"],
                    "semantic_boundary": "Exact reviewed row/qualifier binding only; no inferred metric equivalence"}
    return None


def _calculate_match(step, row, checks, sources):
    value = row["result"]
    if row.get("name") == "check_claim":
        value = value.get("calculation") or {}
    elif row.get("name") != "calculate":
        return None
    if value.get("operation") != step.get("operation"):
        return None
    claim_ids = step.get("operand_claim_ids", [])
    if not claim_ids or len(claim_ids) != len(value.get("operands", [])):
        return None
    operands, evidence_ids, bound_checks = [], set(), []
    for claim_id in claim_ids:
        candidates = [check for check in checks if check["result"].get("claim_id") == claim_id
                      and check["event_id"] < row["event_id"]
                      and check["result"].get("status") == "supported"
                      and _matching_source(check, sources)
                      and check["result"].get("observed_unit") == step.get("unit")
                      and check["result"].get("observed_value") is not None]
        if not candidates:
            return None
        check = candidates[-1]
        operands.append(check["result"]["observed_value"])
        evidence_ids.update(check["result"].get("evidence_ids", []))
        bound_checks.append(check["event_id"])
    try:
        if (any(number(a) != number(b) for a, b in zip(operands, value["operands"], strict=True))
                or value.get("input_unit") != step.get("unit")
                or not evidence_ids.issubset(set(value.get("evidence_ids", [])))):
            return None
        recomputed = deterministic_calculate(step["operation"], operands, step["unit"],
                                             value.get("decimal_places"))
        if number(recomputed["result"]) != number(value.get("result")) or value.get("unit") != recomputed["unit"]:
            return None
    except (ValueError, TypeError):
        return None
    return {"event_ids": bound_checks + [row["event_id"]], "completion_event_id": row["event_id"],
            "fields": ["source_bound_operands", "input_unit", "operation", "deterministic_result"],
            "operation": step["operation"]}


def _applicability(card, context):
    reasons = []
    if card.get("status") != "published":
        reasons.append("not_published")
    conditions = card.get("conditions") or {}
    for field in ("companies", "report_periods", "task_types", "metrics"):
        allowed = set(conditions.get(field, []))
        if allowed and not allowed.intersection(context.get(field, [])):
            reasons.append(field + "_mismatch")
    documents = set(context.get("doc_ids", []))
    for dependency in card.get("dependencies", []):
        if not documents or (dependency.get("dependency_kind", "required") != "illustrative"
                             and dependency.get("doc_id") not in documents):
            reasons.append("task_source_mismatch")
    cutoff = context.get("available_on")
    if cutoff:
        if conditions.get("valid_from") and cutoff < conditions["valid_from"]:
            reasons.append("before_valid_from")
        if conditions.get("valid_to") and cutoff > conditions["valid_to"]:
            reasons.append("after_valid_to")
    return list(dict.fromkeys(reasons))


def _validate_contract(card, contract):
    if not isinstance(contract, dict) or contract.get("schema_version") != SCORER_VERSION:
        return "missing_or_unknown_contract"
    if (contract.get("knowledge_id") != card.get("knowledge_id")
            or contract.get("knowledge_version") != card.get("version")):
        return "contract_version_mismatch"
    review = contract.get("review") or {}
    if (review.get("status") != "reviewed" or review.get("mode") not in
            {"developer_check", "program_demo", "independent_human"} or not review.get("reason")):
        return "contract_not_reviewed"
    steps = contract.get("steps")
    if not isinstance(steps, list) or not 1 <= len(steps) <= 20:
        return "missing_method_steps"
    previous = set()
    for step in steps:
        if not isinstance(step, dict):
            return "invalid_or_unordered_method_step"
        if any(not isinstance(step.get(name, []), list) or
               any(not isinstance(value, str) for value in step.get(name, []))
               for name in ("after", "row_labels", "required_context", "units", "operand_claim_ids")):
            return "invalid_method_step_field"
        if (not isinstance(step, dict) or not isinstance(step.get("step_id"), str)
                or step["step_id"] in previous or step.get("kind") not in STEP_KINDS
                or not set(step.get("after", [])).issubset(previous)
                or (step["kind"] != "calculate" and not step.get("claim_id"))):
            return "invalid_or_unordered_method_step"
        previous.add(step["step_id"])
    return None


def bind_method_contract(template, claim):
    """Bind a frozen template using public claim fields only, never gold labels.

    This binding belongs to the evaluator and is not exposed as an Agent tool.
    Missing fiscal-scope qualifiers remain a semantic human-review gap.
    """
    result = deepcopy(template)
    public = claim.model_dump() if hasattr(claim, "model_dump") else claim
    if not isinstance(public, dict) or not public.get("claim_id") or not public.get("row_label"):
        result["semantic_review_required"] = True
        return result
    for step in result.get("steps", []):
        if step.get("claim_id") == "$current_numeric_claim":
            step["claim_id"] = public["claim_id"]
        if step["kind"] in {"header_unit", "check_metric"}:
            step["row_labels"] = [public["row_label"]]
        if step["kind"] == "check_metric":
            step["required_context"] = list(public.get("required_context", []))
            if not step["required_context"]:
                result["semantic_review_required"] = True
    result["binding_boundary"] = "Public claim ID/row/qualifiers only; no evaluator answer, support label or correct amount"
    return result


def score_method_usage(card, observations, read_event_id, task_context, contract):
    """Score a trusted actual knowledge read against a versioned external contract.

    ``card=None`` means no applicable card was returned. The caller must use
    actual same-task audit records and the card/version saved in a read event.
    No model-declared adoption is accepted. Human semantic gaps stay pending.
    """
    output = {"scorer_version": SCORER_VERSION, "outcome": "needs_human_review",
              "causal_attribution": "not_established", "tool_event_ids": [], "steps": [],
              "coverage": {"required_steps": 0, "matched_steps": 0, "ratio": None},
              "independent_human_review": "pending", "preliminary": True,
              "boundary": "Observable, method-specific execution alignment; not proof memory caused improvement"}
    if card is None:
        return {**output, "outcome": "no_applicable_knowledge", "reason": "No formal applicable knowledge read"}
    output.update(knowledge_id=card.get("knowledge_id"), knowledge_version=card.get("version"))
    if card.get("kind") not in {"method", "correction"}:
        return {**output, "reason": "v2 method scorer does not replace v1 factual re-verification"}
    if type(read_event_id) is not int or read_event_id < 1:
        return {**output, "reason": "Missing actual read event; not infer adoption from model statements"}
    later = [row for row in normalize_observations(observations)
             if row["event_id"] > read_event_id and row["result"].get("ok") is True]
    inapplicable = _applicability(card, task_context)
    output["applicability_reasons"] = inapplicable
    if inapplicable:
        # Only a trusted execution checkpoint can establish explicit adoption of
        # an inapplicable card. Merely checking evidence after a read is not misuse.
        applied = [row for row in later if row.get("event_type") == "knowledge_application"
                   and row.get("name") == "apply_knowledge"
                   and row["result"].get("origin") == "trusted_program_checkpoint"
                   and row["result"].get("knowledge_id") == card.get("knowledge_id")
                   and row["result"].get("version") == card.get("version")]
        if applied:
            return {**output, "outcome": "misused_inapplicable",
                    "tool_event_ids": [row["event_id"] for row in applied],
                    "reason": "Trusted application checkpoint binds an inapplicable card to execution"}
        return {**output, "outcome": "needs_human_review" if later else "no_applicable_knowledge",
                "reason": "Inapplicable card is not valid evidence; post-read action alone cannot establish misuse"}
    error = _validate_contract(card, contract)
    if error:
        return {**output, "outcome": "needs_human_review" if later else "found_not_used", "reason": error}
    review = contract["review"]
    independent = review["mode"] == "independent_human"
    output.update(contract_id=contract.get("contract_id"), contract_review=review,
                  independent_human_review="reviewer_recorded" if independent else "pending",
                  preliminary=not independent)
    sources = _source_rows(later, task_context)
    checks = [row for row in later if row.get("name") == "check_claim"]
    matched = {}
    for step in contract["steps"]:
        earliest = max((matched[name]["completion_event_id"] for name in step.get("after", [])
                        if name in matched), default=read_event_id + 1)
        dependency_missing = any(name not in matched for name in step.get("after", []))
        match = None
        if not dependency_missing:
            if step["kind"] == "read_original":
                candidate = next((source for source in sources if source["event_id"] >= earliest
                                  and any(_matching_source(check, [source]) for check in
                                          _claim_checks(later, step["claim_id"]))), None)
                if candidate:
                    match = {"event_ids": [candidate["event_id"]],
                             "completion_event_id": candidate["event_id"], "fields": ["original_file_hash", "current_task_source"]}
            elif step["kind"] == "calculate":
                match = next((candidate for row in later if row["event_id"] >= earliest
                              and (candidate := _calculate_match(step, row, checks, sources))), None)
            else:
                for check in _claim_checks(later, step["claim_id"]):
                    if check["event_id"] < earliest:
                        continue
                    if step["kind"] == "header_unit":
                        match = _header_match(step, check, sources)
                    elif step["kind"] == "check_period":
                        match = _period_match(check, sources)
                    else:
                        match = _metric_match(step, check, sources)
                    if match:
                        break
        if match:
            matched[step["step_id"]] = match
        output["steps"].append({"step_id": step["step_id"], "kind": step["kind"],
                                "matched": bool(match), "observation": match,
                                "reason": "matched_exact_observable_contract" if match else
                                          "missing_predecessor" if dependency_missing else
                                          "missing_method_specific_observation"})
    required, observed = len(contract["steps"]), len(matched)
    output["coverage"] = {"required_steps": required, "matched_steps": observed, "ratio": observed / required}
    output["tool_event_ids"] = sorted({event_id for match in matched.values() for event_id in match["event_ids"]})
    if observed == required:
        output.update(outcome="correct_execution", reason="All reviewed method-specific observable requirements executed")
    elif not observed:
        output.update(outcome="found_not_used", reason="Read knowledge but no exact execution requirement matched")
    else:
        output.update(outcome="found_not_used", reason="Partial execution; unmet requirements are not counted as success")
    if contract.get("semantic_review_required"):
        output.update(outcome="needs_human_review", reason="Method has unresolved semantic requirements beyond exact tool checks")
    return output
