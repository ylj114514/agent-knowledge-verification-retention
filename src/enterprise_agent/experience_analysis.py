"""Read-only, fixed-denominator analysis of saved ev-v1 task records.

This module makes no model calls and cannot publish or load knowledge cards.
Contract fixtures verify this code; they never become live model results.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from fractions import Fraction
from typing import Any

ANALYSIS_VERSION = "experience-analysis-v1"
GROUPS = ("G0", "G1", "G2", "A_NOSELECT", "B_NOVAL")
BOOTSTRAP_SEED = 20261006
BOOTSTRAP_ITERATIONS = 10000
CONFIDENCE_LEVEL = 0.95
Z_95 = 1.959963984540054


def _count(value: Any) -> bool:
    return type(value) is int and value >= 0


def _positive_calls(value: Any) -> bool:
    return _count(value) and value > 0


def _mapping(value: Any) -> Mapping:
    return value if isinstance(value, Mapping) else {}


def wilson_interval(successes: int, total: int) -> dict | None:
    """Two-sided 95% Wilson score interval; no invented interval for n=0."""
    if not _count(successes) or not _count(total) or successes > total:
        raise ValueError("Wilson counts must be nonnegative integers with successes <= total")
    if total == 0:
        return None
    p, z2 = successes / total, Z_95 * Z_95
    denominator = 1 + z2 / total
    center = (p + z2 / (2 * total)) / denominator
    half_width = Z_95 * math.sqrt((p * (1 - p) + z2 / (4 * total)) / total) / denominator
    return {"method": "wilson_score", "confidence_level": CONFIDENCE_LEVEL,
            "n": total, "successes": successes,
            "lower": max(0.0, center - half_width), "upper": min(1.0, center + half_width)}


def _quantile(sorted_values: Sequence[float], probability: float) -> float:
    index = (len(sorted_values) - 1) * probability
    lower = math.floor(index)
    weight = index - lower
    return sorted_values[lower] * (1 - weight) + sorted_values[math.ceil(index)] * weight


def paired_bootstrap(baseline: Sequence[bool], comparison: Sequence[bool], *,
                     seed: int = BOOTSTRAP_SEED,
                     iterations: int = BOOTSTRAP_ITERATIONS) -> dict | None:
    """Resample whole task pairs, reporting comparison minus baseline accuracy."""
    if len(baseline) != len(comparison) or any(type(x) is not bool
                                             for x in (*baseline, *comparison)):
        raise ValueError("Bootstrap requires equally sized paired boolean outcomes")
    if type(seed) is not int or not _positive_calls(iterations):
        raise ValueError("Bootstrap requires an integer seed and positive iteration count")
    if not baseline:
        return None
    deltas = [int(y) - int(x) for x, y in zip(baseline, comparison, strict=True)]
    rng, n = random.Random(seed), len(deltas)
    estimates = sorted(sum(rng.choice(deltas) for _ in range(n)) / n
                       for _ in range(iterations))
    return {"method": "paired_percentile_bootstrap_linear_quantile",
            "confidence_level": CONFIDENCE_LEVEL, "seed": seed, "iterations": iterations,
            "n": n, "accuracy_difference": sum(deltas) / n,
            "lower": _quantile(estimates, 0.025), "upper": _quantile(estimates, 0.975),
            "scope": "fixed_selected_task_sample; not_population_or_causal_proof"}


def exact_mcnemar(wrong_to_correct: int, correct_to_wrong: int) -> dict:
    """Two-sided exact binomial McNemar test, without asymptotic approximation."""
    if not _count(wrong_to_correct) or not _count(correct_to_wrong):
        raise ValueError("McNemar discordant counts must be nonnegative integers")
    n = wrong_to_correct + correct_to_wrong
    tail = sum(math.comb(n, k) for k in range(min(wrong_to_correct, correct_to_wrong) + 1))
    p = min(1.0, float(Fraction(2 * tail, 2 ** n))) if n else 1.0
    return {"method": "exact_two_sided_binomial_mcnemar",
            "wrong_to_correct": wrong_to_correct, "correct_to_wrong": correct_to_wrong,
            "discordant_pairs": n, "p_value": p,
            "multiple_comparisons": "nominal_unadjusted_exploratory",
            "interpretation": ("Few discordant pairs give low power. A non-significant result "
                               "does not establish equivalence, benefit or causality.")}


def is_live_record(record: Mapping) -> bool:
    """Trust the saved execution receipt, never an injected score alone."""
    result, score = _mapping(record.get("result")), _mapping(record.get("score"))
    return (result.get("mode") == "live_agent" and _positive_calls(result.get("model_calls"))
            and score.get("actual_live_execution") is True)


def _events(record: Mapping) -> list[Mapping]:
    events = record.get("actual_events")
    return [event for event in events if isinstance(event, Mapping)] if isinstance(events, list) else []


def _packet_sha(packet: Mapping) -> str:
    encoded = json.dumps(packet, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _input_packets(event: Mapping) -> list[Mapping]:
    packets = []
    messages = _mapping(event.get("result")).get("messages")
    if not isinstance(messages, list):
        return packets
    for message in messages:
        if not isinstance(message, Mapping) or message.get("role") not in {"human", "user"}:
            continue
        content = message.get("content")
        if not isinstance(content, str):
            continue
        try:
            value = json.loads(content)
        except (TypeError, ValueError):
            continue
        if isinstance(value, Mapping) and value.get("schema_version") == "experience-packet-v1":
            packets.append(value)
    return packets


def observed_experience_input(record: Mapping) -> dict:
    """Require a matching provision receipt and a later saved actual model request.

    Observed means offered at the invocation boundary, not proof that the
    provider processed it or that the model used its meaning.
    """
    result = _mapping(record.get("result"))
    receipt = _mapping(result.get("experience"))
    events = _events(record)
    inputs = [event for event in events if event.get("event_type") == "model_input"
              and isinstance(_mapping(event.get("result")).get("messages"), list)]
    provisions = [event for event in events if event.get("event_type") == "experience_provision"]
    event_id = receipt.get("provision_event_id")
    no_provision = (record.get("experience_packet", "missing") is None and not provisions
                    and event_id is None and not receipt.get("provided_to_invocation")
                    and not receipt.get("packet_sha256"))
    if no_provision and inputs and not any(_input_packets(event) for event in inputs):
        return {"state": "absence_observed_in_saved_model_input", "packet": None,
                "experience_count": 0, "verified": True,
                "model_input_event_ids": [event.get("event_id") for event in inputs]}
    provision = next((event for event in provisions
                      if event.get("event_id") == event_id), None)
    packet = _mapping(provision.get("result")).get("packet") if provision else None
    if not (receipt.get("provided_to_invocation") is True and isinstance(packet, Mapping)):
        return {"state": "no_verified_provision", "packet": None, "verified": False}
    try:
        packet_hash = _packet_sha(packet)
    except (TypeError, ValueError):
        return {"state": "invalid_packet", "packet": None, "verified": False}
    if (receipt.get("packet_sha256") != packet_hash
            or _mapping(provision.get("result")).get("packet_sha256") not in {None, packet_hash}):
        return {"state": "provision_hash_mismatch", "packet": None, "verified": False}
    entries = packet.get("experiences")
    if not isinstance(entries, list) or any(not isinstance(item, Mapping) for item in entries):
        return {"state": "invalid_packet", "packet": None, "verified": False}
    # Numeric audit IDs are globally ordered by SQLite; list order is not evidence.
    for event in inputs:
        input_id = event.get("event_id")
        if (_count(event_id) and _count(input_id) and input_id > event_id
                and any(item == packet for item in _input_packets(event))):
            return {"state": "actual_model_input_observed", "packet": dict(packet),
                    "verified": True, "experience_count": len(entries),
                    "provision_event_id": event_id, "model_input_event_id": input_id,
                    "packet_sha256": packet_hash}
    return {"state": "provided_but_input_not_observed", "packet": None, "verified": False}


def _table_id(record: Mapping) -> str | None:
    value = _mapping(record.get("public_task")).get("table_id")
    return value if isinstance(value, str) and value else None


def _method_content(packet: Mapping | None) -> list[str]:
    entries = packet.get("experiences", []) if packet else []
    fields = ("representation", "text", "steps", "trigger_types")
    return sorted(json.dumps({field: item[field] for field in fields if field in item},
                             ensure_ascii=False, sort_keys=True) for item in entries)


def _cost_summary(records: list[Mapping]) -> dict:
    live = [record for record in records if is_live_record(record)]
    model_counters, tool_counters, elapsed = [], [], []
    token_values = {key: [] for key in ("input_tokens", "output_tokens", "total_tokens")}
    unknown_tokens = 0
    model_inputs = tool_events = executed_tool_events = 0
    models: Counter = Counter()
    for record in live:
        result = _mapping(record.get("result"))
        calls = result.get("model_calls")
        tools = result.get("tool_calls")
        if _count(calls):
            model_counters.append(calls)
        if _count(tools):
            tool_counters.append(tools)
        seconds = result.get("elapsed_seconds")
        if (type(seconds) in {int, float} and math.isfinite(seconds) and seconds >= 0):
            elapsed.append(seconds)
        usage = _mapping(result.get("token_usage"))
        for key, values in token_values.items():
            if _count(usage.get(key)):
                values.append(usage[key])
        if (result.get("usage_unknown") or not _count(usage.get("total_tokens"))
                or not _count(usage.get("reported_calls"))
                or usage.get("reported_calls", -1) < calls
                or not _count(usage.get("unreported_calls"))
                or usage.get("unreported_calls", 1) != 0):
            unknown_tokens += 1
        for event in _events(record):
            if event.get("event_type") == "model_input":
                model_inputs += 1
            elif event.get("event_type") == "tool":
                tool_events += 1
                if _mapping(event.get("result")).get("executed") is not False:
                    executed_tool_events += 1
            elif event.get("event_type") == "model_usage":
                model = _mapping(event.get("result")).get("provider_model")
                if isinstance(model, str) and model:
                    models[model] += 1
    n = len(live)
    return {
        "scope": "saved_live_records_only; counters_are_not_independent_audit_proof",
        "live_runs": n, "excluded_non_live_runs": len(records) - n,
        "model_calls_counter_sum": sum(model_counters) if model_counters else None,
        "model_calls_unknown_runs": n - len(model_counters),
        "observed_model_input_events": model_inputs,
        "provider_models_observed": dict(sorted(models.items())),
        "tool_calls_counter_sum": sum(tool_counters) if tool_counters else None,
        "tool_calls_unknown_runs": n - len(tool_counters),
        "observed_tool_attempt_events": tool_events,
        "observed_executed_tool_events": executed_tool_events,
        "reported_token_subtotals": {key: sum(values) if values else None
                                    for key, values in token_values.items()},
        "token_usage_unknown_runs": unknown_tokens,
        "complete_token_total": (sum(token_values["total_tokens"])
                                 if n and not unknown_tokens else None),
        "known_elapsed_seconds": sum(elapsed) if elapsed else None,
        "elapsed_unknown_runs": n - len(elapsed),
        "complete_elapsed_seconds": sum(elapsed) if n and len(elapsed) == n else None,
        "monetary_cost": None, "monetary_cost_status": "unknown",
        "monetary_cost_reason": "No independently verified price supplied to this analyzer",
    }


def structural_tool_errors(records: list[Mapping]) -> dict:
    """Count explicit operation/code recurrence across distinct original tables."""
    buckets: dict[tuple[str, str], dict] = {}
    excluded_intercepts = uncoded_errors = unknown_operation_errors = 0
    for record in records:
        if not is_live_record(record):
            continue
        for event in _events(record):
            if event.get("event_type") != "tool":
                continue
            result = _mapping(event.get("result"))
            error = _mapping(result.get("error"))
            code = error.get("code") or result.get("error_code")
            if result.get("executed") is False:
                if result.get("ok") is False or result.get("error"):
                    excluded_intercepts += 1
                continue
            if not isinstance(code, str) or not code.strip():
                if result.get("ok") is False or result.get("error"):
                    uncoded_errors += 1
                continue
            arguments = _mapping(event.get("arguments"))
            operation = arguments.get("operation") or result.get("operation")
            if not isinstance(operation, str) or not operation.strip():
                # Generic calculation tools do not identify an omitted operation.
                name = event.get("name")
                if isinstance(name, str) and name.strip() and name not in {
                        "table_operation", "calculate_table", "calculate"}:
                    operation = name
                else:
                    unknown_operation_errors += 1
                    continue
            key = (operation, code)
            if key not in buckets:
                buckets[key] = {"events": 0, "samples": set(), "tables": set(),
                                "tools": set(), "unknown_table_events": 0}
            item = buckets[key]
            item["events"] += 1
            item["samples"].add(record["sample_id"])
            tool_name = event.get("name")
            if isinstance(tool_name, str):
                item["tools"].add(tool_name)
            table = _table_id(record)
            if table is None:
                item["unknown_table_events"] += 1
            else:
                item["tables"].add(table)
    details = []
    for (operation, code), item in sorted(buckets.items()):
        table_count = len(item["tables"])
        details.append({
            "operation": operation, "error_code": code, "raw_event_count": item["events"],
            "distinct_sample_count": len(item["samples"]), "distinct_table_count": table_count,
            "sample_ids": sorted(item["samples"]), "table_ids": sorted(item["tables"]),
            "tool_names": sorted(item["tools"]),
            "unknown_table_event_count": item["unknown_table_events"],
            "repeated_across_independent_tables": table_count >= 2,
            "additional_independent_table_occurrences": max(0, table_count - 1),
        })
    return {"definition": "same operation + explicit code, independent unit is original table",
            "details": details,
            "raw_coded_error_events": sum(item["raw_event_count"] for item in details),
            "patterns_repeated_across_independent_tables": sum(
                item["repeated_across_independent_tables"] for item in details),
            "additional_independent_table_occurrences": sum(
                item["additional_independent_table_occurrences"] for item in details),
            "excluded_not_executed_intercepts": excluded_intercepts,
            "uncoded_error_events_not_classified": uncoded_errors,
            "unknown_operation_error_events_not_classified": unknown_operation_errors,
            "semantic_repeated_errors": {"status": "pending_independent_review", "count": None}}


def _correctness(record: Mapping) -> tuple[bool | None, str | None]:
    """Validate saved evaluator consistency without fetching any external labels."""
    result, score = _mapping(record.get("result")), _mapping(record.get("score"))
    correct = score.get("official_binary_correct")
    if type(correct) is not bool:
        return None, "missing_boolean_official_score"
    if "official_denominator" in score and (
            type(score["official_denominator"]) is not int or score["official_denominator"] != 1):
        return None, "invalid_official_denominator"
    if score.get("status", result.get("status")) != result.get("status"):
        return None, "score_result_status_mismatch"
    prediction = _mapping(result.get("report")).get("prediction")
    predicted = {"entailed": 1, "refuted": 0}.get(prediction)
    valid = result.get("status") == "completed" and predicted is not None
    if correct and not valid:
        return None, "correct_without_completed_binary_prediction"
    if "prediction_coverage" in score and (
            type(score["prediction_coverage"]) is not int
            or score["prediction_coverage"] != int(valid)):
        return None, "score_prediction_coverage_mismatch"
    if "original_label" in score:
        label = score["original_label"]
        if type(label) is not int or label not in (0, 1):
            return None, "invalid_official_label"
        if correct != bool(valid and predicted == label):
            return None, "score_prediction_label_mismatch"
    if "predicted_label" in score and (score["predicted_label"] != predicted
                                      or type(score["predicted_label"]) is bool):
        return None, "saved_prediction_label_mismatch"
    return correct, None


def _validate_records(records: Iterable[Mapping]) -> list[Mapping]:
    if isinstance(records, (str, bytes, Mapping)):
        raise ValueError("Provide one phase as an iterable of task records")
    rows = list(records)
    identities: set[tuple[str, str]] = set()
    original_identity: dict[str, dict] = {}
    splits: set[str] = set()
    for row in rows:
        if not isinstance(row, Mapping):
            raise ValueError("Every task record must be a mapping")
        sample, group = row.get("sample_id"), row.get("group")
        if not isinstance(sample, str) or not sample or group not in GROUPS:
            raise ValueError("Every record needs a nonempty sample_id and registered ev-v1 group")
        key = (group, sample)
        if key in identities:
            raise ValueError("Duplicate (group, sample_id); choose one preregistered official record")
        identities.add(key)
        task = _mapping(row.get("public_task"))
        if task.get("sample_id", sample) != sample:
            raise ValueError("Record/public task sample_id identity mismatch")
        split = task.get("split")
        if isinstance(split, str) and split:
            splits.add(split)
        observed = {field: task[field] for field in ("table_id", "statement", "official_split",
                                                     "source_annotation_path", "statement_index")
                    if field in task}
        score = _mapping(row.get("score"))
        if type(score.get("original_label")) is int and score["original_label"] in (0, 1):
            observed["evaluator_original_label"] = score["original_label"]
        previous = original_identity.setdefault(sample, {})
        if any(field in previous and previous[field] != value for field, value in observed.items()):
            raise ValueError("Same sample_id has conflicting original table, statement or evaluator label identity")
        previous.update(observed)
    if len(splits) > 1:
        raise ValueError("Analyze one phase/split at a time; training and test are not pooled")
    return rows


def _independent_tables(records: list[Mapping], denominator: int) -> dict:
    tables = [_table_id(record) for record in records]
    known = [table for table in tables if table is not None]
    unique = len(set(known))
    independent = len(records) == denominator and len(known) == denominator and unique == denominator
    return {"distinct_original_tables": unique, "unknown_table_records": len(tables) - len(known),
            "one_original_table_per_task": independent,
            "inference_boundary": "Wilson/bootstrap require distinct known original-table task units"}


def _group_summary(group: str, rows: list[Mapping], sample_ids: list[str]) -> dict:
    n = len(sample_ids)
    live = [row for row in rows if is_live_record(row)]
    scored = [(row, *_correctness(row)) for row in live]
    known = [value for _, value, _ in scored if value is not None]
    score_errors = [{"sample_id": row["sample_id"], "reason": reason}
                    for row, value, reason in scored if value is None]
    correct = sum(known) if known else None
    all_live = len(live) == n and len(rows) == n and not score_errors
    independence = _independent_tables(rows, n)
    accuracy = correct / n if correct is not None and not score_errors and n else None
    complete_inference = all_live and independence["one_original_table_per_task"]
    statuses = Counter(_mapping(row.get("result")).get("status", "unknown") for row in rows)
    modes = Counter(_mapping(row.get("result")).get("mode", "unknown")
                    for row in rows if not is_live_record(row))
    executions = Counter()
    input_states = Counter()
    for row in live:
        input_states[observed_experience_input(row)["state"]] += 1
        for use in row.get("experience_execution") or []:
            if isinstance(use, Mapping):
                executions[use.get("outcome", "unknown")] += 1
    return {
        "group": group, "denominator": n, "record_count": len(rows),
        "missing_records": n - len(rows), "live_runs": len(live),
        "non_live_runs": len(rows) - len(live), "non_live_modes": dict(sorted(modes.items())),
        "statuses": dict(sorted(statuses.items())), "not_run": statuses.get("not_run", 0),
        "correct": correct, "observed_scored_live_runs": len(known),
        "score_errors": score_errors,
        "accuracy": accuracy, "accuracy_scope": "observed_live_correct / fixed_planned_record_union",
        "official_accuracy_reportable": accuracy if all_live else None,
        "live_prediction_coverage": sum(
            _mapping(row.get("result")).get("status") == "completed"
            and _mapping(_mapping(row.get("result")).get("report")).get("prediction")
            in {"entailed", "refuted"} for row in live),
        "not_observed_correct": n - correct if correct is not None else None,
        "wilson_95": wilson_interval(correct, n) if complete_inference else None,
        "status": ("complete_live_results" if all_live else "partial_live_results"
                   if live else "no_live_results"),
        "inference_eligible": complete_inference, "independence": independence,
        "cost": _cost_summary(rows),
        "experience_input_states": dict(sorted(input_states.items())),
        "observable_execution_outcomes": dict(sorted(executions.items())),
        "experience_semantic_use": "pending_independent_review",
        "structural_tool_errors": structural_tool_errors(rows),
    }


def _paired_summary(by_id: Mapping, sample_ids: list[str], group: str, baseline: str = "G0") -> dict:
    counts = dict.fromkeys(("both_correct", "both_wrong", "wrong_to_correct", "correct_to_wrong"), 0)
    excluded = dict.fromkeys(("missing_pair", "not_live_pair", "unscored_pair"), 0)
    tasks, baseline_outcomes, comparison_outcomes, baseline_rows = [], [], [], []
    for sample in sample_ids:
        base, comparison = by_id.get((baseline, sample)), by_id.get((group, sample))
        if base is None or comparison is None:
            transition = "missing_pair"
        elif not is_live_record(base) or not is_live_record(comparison):
            transition = "not_live_pair"
        else:
            x, x_error = _correctness(base)
            y, y_error = _correctness(comparison)
            if x_error or y_error:
                transition = "unscored_pair"
            else:
                transition = {(True, True): "both_correct", (False, False): "both_wrong",
                              (False, True): "wrong_to_correct", (True, False): "correct_to_wrong"}[(x, y)]
                baseline_outcomes.append(x)
                comparison_outcomes.append(y)
                baseline_rows.append(base)
        (counts if transition in counts else excluded)[transition] += 1
        tasks.append({"sample_id": sample, "transition": transition})
    n = len(sample_ids)
    complete = n > 0 and not any(excluded.values())
    independence = _independent_tables(baseline_rows, n)
    infer = complete and independence["one_original_table_per_task"]
    return {
        "baseline": baseline, "comparison": group, "denominator": n,
        "counts": counts, "excluded_pairs": excluded, "task_transitions": tasks,
        "observed_live_scored_pairs": len(baseline_outcomes),
        "accuracy_difference": ((counts["wrong_to_correct"] - counts["correct_to_wrong"]) / n
                                if complete else None),
        "paired_bootstrap_95": paired_bootstrap(baseline_outcomes, comparison_outcomes)
        if infer else None,
        "exact_mcnemar": exact_mcnemar(counts["wrong_to_correct"], counts["correct_to_wrong"])
        if infer else None,
        "status": ("complete_live_pairs" if complete else "incomplete_no_inference"),
        "inference_eligible": infer, "independence": independence,
    }


def _ablation_summary(by_id: Mapping, sample_ids: list[str], group: str) -> dict:
    counts: Counter = Counter()
    tasks = []
    for sample in sample_ids:
        conditional, ablation = by_id.get(("G2", sample)), by_id.get((group, sample))
        item: dict = {"sample_id": sample}
        if conditional is None or ablation is None:
            state = "missing_pair"
        elif not is_live_record(conditional) or not is_live_record(ablation):
            state = "not_live_pair"
        else:
            base_input = observed_experience_input(conditional)
            ablation_input = observed_experience_input(ablation)
            item["G2_input_state"] = base_input["state"]
            item["ablation_input_state"] = ablation_input["state"]
            if not base_input["verified"] or not ablation_input["verified"]:
                state = "unverified_actual_input"
            else:
                base_packet, ablation_packet = base_input["packet"], ablation_input["packet"]
                base_methods, ablation_methods = _method_content(base_packet), _method_content(ablation_packet)
                changed = base_methods != ablation_methods
                item.update(G2_experience_count=base_input["experience_count"],
                            ablation_experience_count=ablation_input["experience_count"],
                            packet_changed=base_packet != ablation_packet,
                            method_content_changed=changed)
                if group == "A_NOSELECT" and len(base_methods) != len(ablation_methods):
                    state = "quantity_control_failed"
                elif changed:
                    state = "effective_method_input_change"
                else:
                    state = "no_effective_method_input_change"
        counts[state] += 1
        item["state"] = state
        tasks.append(item)
    return {
        "baseline": "G2", "ablation": group, "denominator": len(sample_ids),
        "states": dict(sorted(counts.items())), "tasks": tasks,
        "effective_intervention_pairs": counts["effective_method_input_change"],
        "observed_method_content_changed_pairs": sum(
            item.get("method_content_changed") is True for item in tasks),
        "packet_changed_pairs": sum(item.get("packet_changed") is True for item in tasks),
        "interpretation": ("Only differences in verified saved method inputs establish an input "
                           "intervention. Card IDs alone do not. Text change is not semantic-use "
                           "or causal-effect proof. A_NOSELECT must also preserve quantity."),
        "semantic_use": "pending_independent_review",
    }


def analyze_records(records: Iterable[Mapping]) -> dict:
    """Analyze one saved phase without changing it or inventing missing results.

    The fixed denominator is the union of supplied sample IDs. The caller must
    include not_run placeholders for every preregistered task: this single-input
    function cannot discover a task omitted from all groups.
    """
    rows = _validate_records(records)
    sample_ids = sorted({row["sample_id"] for row in rows})
    groups = [group for group in GROUPS if any(row["group"] == group for row in rows)]
    grouped: dict[str, list[Mapping]] = defaultdict(list)
    by_id = {}
    for row in rows:
        grouped[row["group"]].append(row)
        by_id[(row["group"], row["sample_id"])] = row
    for group_rows in grouped.values():
        group_rows.sort(key=lambda row: row["sample_id"])
    pairings = [("G0", group) for group in groups if group != "G0"]
    pairings.extend((baseline, group) for baseline, group in
                    (("G1", "G2"), ("G2", "A_NOSELECT"), ("G2", "B_NOVAL"))
                    if baseline in groups and group in groups)
    return {
        "analysis_version": ANALYSIS_VERSION,
        "status": "saved_records_analyzed" if rows else "no_results",
        "denominator": len(sample_ids), "sample_ids": sample_ids,
        "denominator_scope": "union_of_supplied_sample_ids; keep_all_planned_not_run_records",
        "denominator_limit": "Cannot detect preregistered tasks absent from every supplied group",
        "live_boundary": ("Saved live_agent mode + positive integer model_calls + "
                          "actual_live_execution=true; contract/tool_demo never scored as live. "
                          "External phase registration/provider provenance remain caller duties."),
        "statistical_protocol": {"confidence_level": CONFIDENCE_LEVEL,
                                 "bootstrap_seed": BOOTSTRAP_SEED,
                                 "bootstrap_iterations": BOOTSTRAP_ITERATIONS,
                                 "multiple_comparisons": "nominal_unadjusted_exploratory"},
        "by_group": {group: _group_summary(group, grouped[group], sample_ids) for group in groups},
        "paired": {f"{baseline}_vs_{group}": _paired_summary(by_id, sample_ids, group, baseline)
                   for baseline, group in pairings},
        "ablations": {group: _ablation_summary(by_id, sample_ids, group)
                      for group in ("A_NOSELECT", "B_NOVAL") if group in groups},
        "semantic_repeated_errors": {"status": "pending_independent_review", "count": None},
        "effect_claim": "No automatic benefit, equivalence, semantic-adoption or causal claim",
    }
