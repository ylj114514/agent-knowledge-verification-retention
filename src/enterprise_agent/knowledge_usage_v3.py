"""Evaluator-only delivery and method-execution observations, version three.

Missing queries, empty results and unobserved adoption are not interchangeable.
No model self-description is accepted as an execution observation or causality.
"""

from __future__ import annotations

from enterprise_agent.knowledge_usage_v2 import (
    SCORER_VERSION as V2_VERSION,
    _applicability,
    normalize_observations,
    score_method_usage,
)

SCORER_VERSION = "knowledge-delivery-v3"
OUTCOMES = {"not_queried", "query_failed", "no_applicable_after_query",
            "found_not_provided", "provided_no_usage", "correct_execution",
            "misused_inapplicable", "needs_human_review"}
_STEP_KINDS = {"read_original_table", "bind_headers", "select_rows", "table_operation"}
_TABLE_OPERATIONS = {"filter", "count", "sum", "min", "max", "compare"}


def _contract_error(card, contract):
    if not isinstance(contract, dict) or contract.get("schema_version") != SCORER_VERSION:
        return "missing_or_unknown_method_contract"
    if (contract.get("knowledge_id") != card.get("knowledge_id")
            or contract.get("knowledge_version") != card.get("version")):
        return "method_contract_version_mismatch"
    review = contract.get("review") or {}
    if (review.get("status") != "reviewed" or review.get("mode") not in
            {"developer_check", "program_demo", "human_review", "independent_human"}
            or not isinstance(review.get("reason"), str) or not review["reason"].strip()):
        return "method_contract_not_reviewed"
    steps = contract.get("steps")
    if not isinstance(steps, list) or not 1 <= len(steps) <= 20:
        return "missing_method_steps"
    seen = set()
    for step in steps:
        if (not isinstance(step, dict) or not isinstance(step.get("step_id"), str)
                or step["step_id"] in seen or step.get("kind") not in _STEP_KINDS
                or not isinstance(step.get("after", []), list)
                or not set(step.get("after", [])).issubset(seen)):
            return "invalid_or_unordered_method_step"
        if step["kind"] == "table_operation":
            operations = step.get("operations")
            if not isinstance(operations, list) or not operations or set(operations) - _TABLE_OPERATIONS:
                return "method_operations_not_defined"
        for field in ("columns", "operations"):
            if field in step and (not isinstance(step[field], list)
                                  or any(not isinstance(item, str) for item in step[field])):
                return "invalid_method_step_field"
        seen.add(step["step_id"])
    return None


def _source_reads(rows, context):
    documents = set(context.get("doc_ids", []))
    return [row for row in rows if row.get("name") == "read_table"
            and row["result"].get("ok") is True
            and row["result"].get("source_hash_verified") is True
            and row["result"].get("table_id") in documents
            and row["result"].get("source_version")
            and isinstance(row["result"].get("headers"), list)
            and isinstance(row["result"].get("rows"), list)
            and isinstance(row["result"].get("row_ids"), list)
            and len(row["result"]["rows"]) == len(row["result"]["row_ids"])]


def _matching_read(row, sources, require_full=False):
    value = row["result"]
    selected = value.get("selected_row_ids")
    if not isinstance(selected, list) or any(type(item) is not int or item < 1 for item in selected):
        return None
    for source in reversed(sources):
        original = source["result"]
        if (source["event_id"] >= row["event_id"]
                or original["table_id"] != value.get("table_id")
                or original["source_version"] != value.get("source_version")
                or original.get("original_csv_sha256") != value.get("original_csv_sha256")
                or not set(selected).issubset(set(original["row_ids"]))):
            continue
        if require_full and (original.get("row_count") is None
                             or set(original["row_ids"]) != set(range(1, original["row_count"] + 1))):
            continue
        return source
    return None


def _operation_observation(row, sources, step):
    value = row["result"]
    if (row.get("name") != "table_operation" or value.get("ok") is not True
            or value.get("source_hash_verified") is not True
            or value.get("operation") not in _TABLE_OPERATIONS):
        return None
    source = _matching_read(row, sources, bool(step.get("requires_full_table", False)))
    if source is None:
        return None
    original = source["result"]
    binding = value.get("header_binding")
    if isinstance(binding, dict):
        bindings = [binding]
    elif isinstance(binding, list):
        bindings = list(binding)
    elif binding is None:
        bindings = []
    else:
        return None
    predicates = value.get("filter_predicates")
    if not isinstance(predicates, list) or any(not isinstance(item, dict) for item in predicates):
        return None
    # Filtering/counting can bind a column through its source-derived predicate
    # even when no aggregate column is needed.
    bindings += [{"column_index": item.get("column_index"), "header": item.get("header")}
                 for item in predicates]
    for item in bindings:
        column = item.get("column_index") if isinstance(item, dict) else None
        if (type(column) is not int or not 0 <= column < len(original["headers"])
                or item.get("header") != original["headers"][column]):
            return None
    requested_columns = step.get("columns", [])
    if requested_columns and not set(requested_columns).issubset(
            {item["header"] for item in bindings}):
        return None
    # A source-bound predicate is necessary for a row-selection method. Pure
    # unrelated calculations or a model-declared check cannot satisfy this.
    if step.get("require_filter") and not predicates:
        return None
    if step.get("filters") is not None and predicates != step["filters"]:
        return None
    if step["kind"] == "bind_headers" and not bindings:
        return None
    if step["kind"] == "select_rows" and not value.get("selected_row_ids"):
        return None
    if step["kind"] == "table_operation" and value["operation"] not in step["operations"]:
        return None
    return {"event_ids": [source["event_id"], row["event_id"]],
            "completion_event_id": row["event_id"], "table_id": value["table_id"],
            "source_version": value["source_version"],
            "header_binding": binding, "selected_row_ids": value["selected_row_ids"],
            "filter_predicates": predicates, "operation": value["operation"],
            "fields": ["current_original_csv", "source_version", "headers",
                       "selected_row_ids", "named_source_bound_operation"]}


def score_table_method(card, observations, provided_event_id, task_context, contract):
    output = {"scorer_version": SCORER_VERSION, "knowledge_id": card.get("knowledge_id"),
              "knowledge_version": card.get("version"), "outcome": "needs_human_review",
              "steps": [], "tool_event_ids": [], "causal_attribution": "not_established",
              "coverage": {"required_steps": 0, "matched_steps": 0, "ratio": None},
              "boundary": "Method-specific observable alignment, not semantic proof or causal improvement"}
    rows = [row for row in normalize_observations(observations)
            if row["event_id"] > provided_event_id and row["result"].get("ok") is True]
    inapplicable = _applicability(card, task_context)
    output["applicability_reasons"] = inapplicable
    if inapplicable:
        applied = [row for row in rows if row.get("event_type") == "knowledge_application"
                   and row.get("name") == "apply_knowledge"
                   and row["result"].get("origin") == "trusted_program_checkpoint"
                   and row["result"].get("knowledge_id") == card.get("knowledge_id")
                   and row["result"].get("version") == card.get("version")]
        return {**output, "outcome": "misused_inapplicable" if applied else "needs_human_review",
                "reason": "Inapplicable knowledge; only an actual bound execution checkpoint proves misuse",
                "tool_event_ids": [row["event_id"] for row in applied]}
    error = _contract_error(card, contract)
    if error:
        return {**output, "reason": error}
    output["contract_id"] = contract.get("contract_id")
    output["contract_review"] = contract["review"]
    output["independent_human_review"] = ("reviewer_recorded"
                                           if contract["review"]["mode"] == "independent_human"
                                           else "pending")
    sources = _source_reads(rows, task_context)
    matched = {}
    for step in contract["steps"]:
        predecessors = step.get("after", [])
        missing = any(identifier not in matched for identifier in predecessors)
        earliest = max((matched[identifier]["completion_event_id"] for identifier in predecessors
                        if identifier in matched), default=provided_event_id + 1)
        match = None
        if not missing and step["kind"] == "read_original_table":
            for source in sources:
                value = source["result"]
                if source["event_id"] < earliest:
                    continue
                if step.get("requires_full_table") and (type(value.get("row_count")) is not int
                        or set(value["row_ids"]) != set(range(1, value["row_count"] + 1))):
                    continue
                match = {"event_ids": [source["event_id"]],
                         "completion_event_id": source["event_id"],
                         "fields": ["source_hash_verified", "current_original_table"],
                         "table_id": value["table_id"], "source_version": value["source_version"]}
                break
        elif not missing:
            match = next((value for row in rows if row["event_id"] >= earliest
                          and (value := _operation_observation(row, sources, step))), None)
        if match:
            matched[step["step_id"]] = match
        output["steps"].append({"step_id": step["step_id"], "kind": step["kind"],
                                "matched": bool(match), "observation": match,
                                "reason": "matched_method_specific_source_binding" if match else
                                          "missing_predecessor" if missing else
                                          "missing_method_specific_observation"})
    count = len(contract["steps"])
    output["coverage"] = {"required_steps": count, "matched_steps": len(matched),
                          "ratio": len(matched) / count}
    output["tool_event_ids"] = sorted({event_id for item in matched.values() for event_id in item["event_ids"]})
    output["outcome"] = "correct_execution" if len(matched) == count else "provided_no_usage"
    output["reason"] = ("All defined current-source execution requirements observed" if len(matched) == count
                        else "Incomplete method-specific execution is not successful adoption")
    if contract.get("semantic_review_required"):
        output.update(outcome="needs_human_review", reason="Claim-to-method semantics require reviewer confirmation")
    return output


def score_delivery(delivery_events, observations, task_context, contracts=None):
    contracts = contracts or {}
    events = normalize_observations(delivery_events)
    queries = [row for row in events if row.get("event_type") == "knowledge_query"
               and row.get("name") == "search_knowledge"
               and row["result"].get("origin") == "trusted_knowledge_delivery"]
    provisions = [row for row in events if row.get("event_type") == "knowledge_provision"
                  and row.get("name") == "provide_knowledge"
                  and row["result"].get("origin") == "trusted_knowledge_delivery"
                  and isinstance(row["result"].get("model_content"), dict)]
    success = [row for row in queries if row["result"].get("ok") is True]
    found = [card for row in success for card in row["result"].get("results", [])]
    supplied = [(card, row["event_id"]) for row in provisions
                for card in row["result"].get("model_content", {}).get("auxiliary_knowledge", [])]
    result = {"scorer_version": SCORER_VERSION, "outcome": "not_queried", "cards": [],
              "query_count": len(queries), "failed_query_count": len(queries) - len(success),
              "autonomous_queries": sum(row["result"].get("mode") == "autonomous" for row in queries),
              "program_prefetch_queries": sum(row["result"].get("mode") == "program_prefetch" for row in queries),
              "found_cards": len(found), "provided_cards": len(supplied),
              "provided_versions": [{"knowledge_id": card["knowledge_id"], "version": card["version"]}
                                    for card, _ in supplied],
              "causal_attribution": "not_established",
              "boundary": "A query is not delivery; delivery is not adoption; completed is not correctness"}
    if not queries:
        return {**result, "reason": "No actual managed-knowledge query event"}
    if not success:
        return {**result, "outcome": "query_failed", "reason": "All actual knowledge queries failed"}
    if not found:
        return {**result, "outcome": "no_applicable_after_query", "reason": "Successful query returned no eligible card"}
    if not supplied:
        return {**result, "outcome": "found_not_provided", "reason": "Found cards were not supplied to a model request"}
    for card, event_id in supplied:
        contract = contracts.get(f"{card['knowledge_id']}:{card['version']}")
        if isinstance(contract, dict) and contract.get("schema_version") == V2_VERSION:
            scored = score_method_usage(card, observations, event_id, task_context, contract)
            if scored["outcome"] == "found_not_used":
                scored["outcome"] = "provided_no_usage"
            elif scored["outcome"] == "no_applicable_knowledge":
                scored["outcome"] = "needs_human_review"
            scored["underlying_scorer_version"] = scored["scorer_version"]
            scored["scorer_version"] = SCORER_VERSION
        elif card.get("kind") not in {"method", "correction"}:
            scored = {"scorer_version": SCORER_VERSION, "knowledge_id": card["knowledge_id"],
                      "knowledge_version": card["version"], "outcome": "needs_human_review",
                      "reason": "Factual re-verification retains v1; generic method scorer does not infer it"}
        else:
            scored = score_table_method(card, observations, event_id, task_context, contract)
        result["cards"].append(scored)
    outcomes = {item["outcome"] for item in result["cards"]}
    result["outcome"] = next(value for value in (
        "misused_inapplicable", "needs_human_review", "provided_no_usage", "correct_execution") if value in outcomes)
    result["reason"] = "Task delivery summary; individual card execution results remain separately inspectable"
    return result


def summarize_delivery(events, contracts=None, task_context=None):
    """Convenience evaluator entry point for a complete actual audit export."""
    return score_delivery(events, events, task_context or {}, contracts)
