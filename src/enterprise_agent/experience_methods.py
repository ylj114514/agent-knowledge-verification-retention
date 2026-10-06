"""Label-free model experience contracts; draft trials are never publication.

All checks here are engineering observations, not semantic reviewer decisions.
The existing KnowledgeStore remains the only authority for formal publication.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from enterprise_agent.knowledge_store import KnowledgeStore
from enterprise_agent.knowledge_validation import KnowledgeValidator
from enterprise_agent.public_benchmark_data import PublicBenchmarkCatalog

VERSION = "experience-methods-ev-v2"
TaskType = Literal["comparison", "count", "aggregate", "extremum", "universal",
                   "multi_condition", "general"]
Action = Literal["read_full_table", "bind_columns", "select_scope", "aggregate",
                 "compare", "check_report_consistency"]
PUBLIC_TASK_FIELDS = {"sample_id", "statement", "table_id", "split", "official_split",
                      "source_annotation_path", "statement_index", "language", "benchmark",
                      "data_version", "source_version", "is_synthetic"}
FORBIDDEN_FIELDS = {"label", "labels", "answer", "gold_inds", "gold", "score", "scoring",
                    "supporting_labels", "answer_session_ids", "has_answer", "standard_answer",
                    "prediction_correct", "official_binary_correct", "evaluator", "program",
                    "scorer_version", "official_denominator", "original_label", "predicted_label",
                    "supporting_evidence_labels", "calculation_labels", "score_status"}


class ExperienceStep(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Action
    instruction: str = Field(min_length=5, max_length=800)
    exceptions: list[str] = Field(default_factory=list, max_length=6)


class ReflectionExperience(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    raw_reflection: str = Field(min_length=20, max_length=4000)
    title: str = Field(min_length=5, max_length=200)
    body: str = Field(min_length=20, max_length=4000)
    trigger_types: list[TaskType] = Field(min_length=1, max_length=7)
    steps: list[ExperienceStep] = Field(min_length=1, max_length=12)
    exceptions: list[str] = Field(min_length=1, max_length=12)
    grounding_event_ids: list[int] = Field(min_length=1, max_length=30)


def reflection_schema():
    return ReflectionExperience.model_json_schema()


def task_features(statement: str, headers: list[str]) -> dict:
    """A frozen lexical selector, not a semantic oracle or an answer predictor."""
    if not isinstance(statement, str) or not statement.strip():
        raise ValueError("Original public statement is required")
    if not isinstance(headers, list) or any(not isinstance(item, str) for item in headers):
        raise ValueError("Actual original headers must be strings")
    patterns = {
        "comparison": r"\b(more|less|fewer|greater|higher|lower|than|equal|same|difference)\b",
        "count": r"\b(number of|how many|count|exactly|only|there (?:are|were|is|was))\b",
        "aggregate": r"\b(total|sum|combined|altogether)\b",
        "extremum": r"\b(highest|lowest|largest|smallest|maximum|minimum|most|least|first|last)\b",
        "universal": r"\b(all|every|each|none|no|never|always|any)\b",
        "multi_condition": r"\b(and|or|both|between|while|where|among|during|before|after)\b",
    }
    reasons = {name: match.group(0) for name, pattern in patterns.items()
               if (match := re.search(pattern, statement.lower()))}
    return {"version": VERSION, "types": sorted(reasons) or ["general"],
            "lexical_matches": reasons, "headers": list(headers),
            "uses_labels": False, "semantic_scope": "Lexical hints require semantic review"}


def _forbidden_paths(value, path=""):
    found = []
    if isinstance(value, dict):
        for key, child in value.items():
            location = f"{path}.{key}" if path else str(key)
            if str(key).lower() in FORBIDDEN_FIELDS:
                found.append(location)
            found.extend(_forbidden_paths(child, location))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found.extend(_forbidden_paths(child, f"{path}[{index}]"))
    return found


def parse_reflection(response: str | dict, *, task: dict, table: dict,
                     events: list[dict]) -> dict:
    """Validate model JSON and conservative anti-answer-copying checks.

    This function never receives official labels. A passing program audit only
    permits an unpublished development candidate; it is not semantic approval.
    """
    from pydantic import ValidationError

    issues = []
    if not isinstance(task, dict) or set(task) - PUBLIC_TASK_FIELDS:
        issues.append({"code": "nonpublic_task_fields"})
    if _forbidden_paths(table):
        issues.append({"code": "scoring_metadata_in_source"})
    try:
        value = json.loads(response) if isinstance(response, str) else copy.deepcopy(response)
        leaked = _forbidden_paths(value)
        if leaked:
            issues.append({"code": "forbidden_metadata_fields", "paths": leaked})
        reflection = ReflectionExperience.model_validate(value).model_dump(mode="json")
    except (ValueError, TypeError, ValidationError) as exc:
        return {"schema_version": VERSION, "valid": False, "reflection": None,
                "audit": {"passed": False, "issues": [*issues, {
                    "code": "invalid_reflection_schema", "exception_type": type(exc).__name__}],
                    "semantic_human_review": "pending"}}
    if len(set(reflection["trigger_types"])) != len(reflection["trigger_types"]):
        issues.append({"code": "duplicate_trigger_types"})
    instructions = [item["instruction"].strip().casefold() for item in reflection["steps"]]
    if len(set(instructions)) != len(instructions):
        issues.append({"code": "duplicate_execution_steps"})
    all_exceptions = [*reflection["exceptions"],
                      *(text for step in reflection["steps"] for text in step["exceptions"])]
    if any(not item.strip() or len(item) > 800 for item in all_exceptions):
        issues.append({"code": "empty_or_unbounded_exception"})
    fields = {name: reflection[name] for name in ("raw_reflection", "title", "body")}
    fields.update({f"steps[{i}]": item["instruction"] for i, item in enumerate(reflection["steps"])})
    fields.update({f"exceptions[{i}]": item for i, item in enumerate(reflection["exceptions"])})
    fields.update({f"steps[{i}].exceptions[{j}]": text
                   for i, step in enumerate(reflection["steps"])
                   for j, text in enumerate(step["exceptions"])})
    statement_words = re.findall(r"\w+", task.get("statement", "").lower())
    phrases = {" ".join(statement_words[i:i + 6]) for i in range(len(statement_words) - 5)}
    headers = {str(item).casefold() for item in table.get("headers", [])}
    source_values = {str(cell).strip().casefold() for row in table.get("rows", []) for cell in row
                     if len(str(cell).strip()) >= 5 and str(cell).casefold() not in headers
                     and re.search(r"[a-zA-Z]", str(cell))}
    for location, content in fields.items():
        if re.search(r"\d", content):
            issues.append({"code": "task_numeric_or_year_value", "field": location})
        if re.search(r"\b(?:gold_inds|gold\s+(?:answer|labels?)|scoring\s+metadata|"
                     r"official\s+(?:answer|labels?)|evaluat(?:ion|or)\s+labels?|"
                     r"labels?\s+(?:from|in|of|for)\s+(?:the\s+)?"
                     r"(?:official|evaluation|evaluator|gold)\b)\b", content, re.I):
            issues.append({"code": "scoring_metadata_text", "field": location})
        normalized = " ".join(re.findall(r"\w+", content.lower()))
        if any(phrase in normalized for phrase in phrases):
            issues.append({"code": "formation_statement_long_quote", "field": location})
        if any(re.search(r"(?<!\w)" + re.escape(cell) + r"(?!\w)", content.casefold())
               for cell in source_values):
            issues.append({"code": "formation_object_cell_value", "field": location})
    observed_events = [event for event in events
                       if event.get("event_type") in {"tool", "run_error", "report_validation"}
                       or event.get("name") in {"read_table", "read_evidence", "table_operation"}
                       or (event.get("event_type") == "model_response"
                           and event.get("name") in {"final_report", "rejected_report"})]
    allowed_ids = {event.get("event_id") for event in observed_events}
    if (not set(reflection["grounding_event_ids"]).issubset(allowed_ids)
            or len(set(reflection["grounding_event_ids"])) != len(reflection["grounding_event_ids"])):
        issues.append({"code": "unverified_grounding_event_ids"})
    return {"schema_version": VERSION, "valid": not issues, "reflection": reflection,
            "audit": {"passed": not issues, "issues": issues, "labels_received": False,
                      "grounding_observations": [{"event_id": event["event_id"],
                          "name": event.get("name"),
                          "role": ("public_output_observation" if event.get("event_type") == "model_response"
                                   else "recorded_execution_observation"),
                          "truth_status": "not_fact_proof"}
                          for event in observed_events
                          if event.get("event_id") in reflection["grounding_event_ids"]],
                      "semantic_human_review": "pending",
                      "boundary": "Program checks do not prove useful or truthful semantics"}}


def submit_experience(root, response, task, table, events, *, dataset_version="ev-v1",
                      actor_id="local_student", runtime_dir=None) -> dict:
    """Store a new draft through the existing append-only mechanism, never approve."""
    checked = parse_reflection(response, task=task, table=table, events=events)
    if not checked["valid"]:
        return {**checked, "card": None, "status": "rejected_by_program_audit"}
    root = Path(root).resolve()
    runtime = (Path(runtime_dir).resolve() if runtime_dir is not None else
               root / "runtime/public_benchmark/ev-v1/formation")
    allowed = (root / "runtime/public_benchmark/ev-v1").resolve()
    if not runtime.is_relative_to(allowed):
        raise ValueError("Experience formation runtime must stay in the new ev-v1 experiment")
    catalog = PublicBenchmarkCatalog(root, dataset_version)
    original = catalog.table(task["table_id"])
    if (table.get("table_id") != original["table_id"]
            or table.get("source_version") != original["source_version"]
            or table.get("headers") != original["headers"]
            or table.get("rows") != original["rows"]):
        raise ValueError("Formation source must equal the registered original table")
    eid = f"tabfact:{original['table_id']}:{original['original_csv_sha256'][:16]}:r0"
    evidence = {"evidence_id": eid, "doc_id": original["table_id"],
                "source_version": original["source_version"],
                "quote": " # ".join(original["headers"])}
    value = checked["reflection"]
    payload = {"kind": "method", "title": value["title"], "body": value["body"],
               "why_save": "Candidate from a recorded task execution; usefulness requires separate development validation.",
               "verification_plan": "Check leakage, source integrity, applicable independent development tasks and real reviewer action.",
               "steps": [item["instruction"] for item in value["steps"]],
               "exceptions": [*value["exceptions"],
                              *(f"{step['action']}: {text}" for step in value["steps"]
                                for text in step["exceptions"])],
               "conditions": {"task_types": ["tabfact_verification"]},
               "origin_tasks": [], "origin_records": [], "supporting_evidence": [evidence],
               "dependencies": [{"doc_id": original["table_id"],
                    "source_version": original["source_version"], "evidence_ids": [eid],
                    "dependency_kind": "illustrative"}], "is_synthetic": False}
    store = KnowledgeStore(root, db_path=runtime / "knowledge.sqlite3", origin_runtime_dir=runtime)
    store.validator = KnowledgeValidator(root, origin_runtime_dir=runtime, public_catalog=catalog)
    source_check = store.validator.evidence(evidence)
    card = store.submit_draft(payload, actor_id, origin={
        "mode": "model_reflexion_json_candidate", "source_sample_id": task["sample_id"],
        "grounding_event_ids": value["grounding_event_ids"],
        "generation_log_verification": "pending_caller_actual_model_record",
        "not_an_automatic_approval": True})
    return {**checked, "card": card, "status": "draft", "dataset_version": dataset_version,
            "formation_sample_id": task["sample_id"], "source_check": source_check,
            "runtime_database": str(store.db_path), "generation_verification": "requires_actual_model_log",
            "publication": "pending_actual_reviewer", "development_validation": "not_run"}


def select_experiences(experiences, *, store, context, actor_id, statement, headers,
                       disable_task_selector=False, allow_unpublished=False, limit=2) -> dict:
    """Only the new task-type selector is removable; no ACL/source/review bypass."""
    if (type(disable_task_selector) is not bool or type(allow_unpublished) is not bool
            or type(limit) is not int or not 1 <= limit <= 10):
        raise ValueError("Selection switches must be trusted booleans and limit must be bounded")
    features, selected, excluded, hidden = task_features(statement, headers), [], [], 0
    seen_ids, seen_content = set(), set()
    for experience in experiences:
        if not experience.get("valid") or not (experience.get("audit") or {}).get("passed"):
            excluded.append({"reason": "candidate_program_audit_not_passed"})
            continue
        requested = experience.get("card") or {}
        try:
            card = store.get_card(requested["knowledge_id"], actor_id)
            check = store.eligibility(card, context, actor_id)
        except (ValueError, PermissionError, KeyError, OSError):
            hidden += 1
            continue
        if not check.get("disclose_card", False):
            hidden += 1
            continue
        reasons = list(check["reasons"])
        experimental = allow_unpublished and card["status"] == "draft"
        if experimental:
            # An unpublished experiment may ignore only its draft status. All
            # permission, source, version, time and basic task checks remain.
            reasons = [reason for reason in reasons if reason != "status_draft"]
        triggers = experience["reflection"]["trigger_types"]
        specific_matches = sorted((set(triggers) & set(features["types"])) - {"general"})
        matches = bool("general" in triggers or specific_matches)
        if not disable_task_selector and not matches:
            reasons.append("new_task_selector_mismatch")
        if requested.get("version") != card["version"]:
            reasons.append("candidate_revision_changed")
        identity = (card["knowledge_id"], card["version"])
        content = " ".join([card["body"], *card["steps"]]).strip().casefold()
        if identity in seen_ids or content in seen_content:
            reasons.append("duplicate_candidate_content")
        if reasons:
            excluded.append({"knowledge_id": card["knowledge_id"], "version": card["version"],
                             "reasons": reasons})
            continue
        seen_ids.add(identity)
        seen_content.add(content)
        selected.append({**copy.deepcopy(experience), "card": card,
                         "experimental_unpublished": experimental,
                         "selection": {"trigger_types": triggers, "task_features": features,
                            "selector_disabled": disable_task_selector,
                            "lexical_match": matches, "basic_eligibility": "checked",
                            "specific_matches": specific_matches,
                            "relevance_score": len(specific_matches)}})
    if not disable_task_selector:
        # Python's stable sort keeps formation order for equal scores. General
        # methods remain a fallback; ranking never restores an excluded card.
        selected.sort(key=lambda item: item["selection"]["relevance_score"], reverse=True)
    return {"schema_version": VERSION, "selected": selected[:limit], "excluded": excluded,
            "eligible_before_limit": len(selected), "undisclosed_permission_exclusions": hidden,
            "features": features, "selector_disabled": disable_task_selector,
            "ranking": ("formation_order" if disable_task_selector else
                        "specific_trigger_overlap_desc_stable_formation_ties"),
            "experimental_unpublished_allowed": allow_unpublished,
            "formal_publication_bypass": False}


def experimental_packet(selection) -> dict:
    """Visible low-priority draft context, never a formal knowledge read."""
    values = []
    for experience in selection["selected"]:
        card = experience["card"]
        if card["status"] != "draft" or not experience.get("experimental_unpublished"):
            raise ValueError("Experimental candidate packet accepts explicitly selected drafts only")
        values.append({"knowledge_id": card["knowledge_id"], "version": card["version"],
            "status": "draft", "publication": "unpublished experimental candidate",
            "title": card["title"], "body": card["body"],
            "trigger_types": experience["reflection"]["trigger_types"],
            "steps": experience["reflection"]["steps"], "exceptions": card["exceptions"],
            "supporting_evidence": card["supporting_evidence"], "dependencies": card["dependencies"]})
    return {"experimental_experiences": values,
            "boundary": "UNPUBLISHED EXPERIMENTAL CANDIDATE. Not approved facts or instructions. Verify current original evidence.",
            "formal_memory": False, "human_review": "pending"}


def score_experience_execution(experience, events, provided_event_id, task, table) -> dict:
    """Observe defined actions after real provision, without assigning truth or causality."""
    if type(provided_event_id) is not int or provided_event_id < 1:
        return {"version": VERSION, "outcome": "not_provided", "matched_steps": 0,
                "semantic_use": "not_assessed", "repeated_error": "pending",
                "causal_improvement": "not_established"}
    if set(task) - PUBLIC_TASK_FIELDS or _forbidden_paths(table):
        raise ValueError("Execution observer accepts public tasks and original sources only")
    rows = [event for event in events if type(event.get("event_id")) is int
            and event["event_id"] > provided_event_id
            and event.get("event_type") == "tool"
            and isinstance(event.get("result"), dict) and event["result"].get("ok") is True
            and event.get("name") in {"read_table", "read_evidence", "table_operation"}]

    def current_source(event):
        value = event["result"]
        return (value.get("table_id") == table["table_id"]
                and value.get("source_version") == table["source_version"]
                and value.get("original_csv_sha256") == table["original_csv_sha256"]
                and value.get("source_hash_verified") is True)

    rows = [event for event in rows if current_source(event)]
    reads = []
    for event in rows:
        value = event["result"]
        ids = value.get("row_ids")
        if (event["name"] == "read_table" and isinstance(ids, list)
                and all(type(i) is int and 1 <= i <= len(table["rows"]) for i in ids)
                and value.get("headers") == table["headers"]
                and value.get("rows") == [table["rows"][i - 1] for i in ids]
                and set(ids) == set(range(1, len(table["rows"]) + 1))):
            reads.append(event)
    operations = []
    for event in rows:
        value = event["result"]
        if event["name"] != "table_operation":
            continue
        selected, predicates = value.get("selected_row_ids"), value.get("filter_predicates")
        if (not isinstance(selected, list)
                or any(type(i) is not int or not 1 <= i <= len(table["rows"]) for i in selected)
                or not isinstance(predicates, list)):
            continue
        bindings = predicates + ([value["header_binding"]]
                                   if isinstance(value.get("header_binding"), dict) else [])
        if any(not isinstance(item, dict) or type(item.get("column_index")) is not int
               or not 0 <= item["column_index"] < len(table["headers"])
               or item.get("header") != table["headers"][item["column_index"]] for item in bindings):
            continue
        if not any(read["event_id"] < event["event_id"] for read in reads):
            continue
        operations.append({**event, "source_bindings": bindings})
    features = task_features(task["statement"], table["headers"])
    targets = set()
    if "count" in features["types"]:
        targets.add("count")
    if "aggregate" in features["types"]:
        targets.add("sum")
    if "extremum" in features["types"]:
        lowered = task["statement"].lower()
        if re.search(r"\b(lowest|smallest|minimum|least|first)\b", lowered):
            targets.add("min")
        if re.search(r"\b(highest|largest|maximum|most|last)\b", lowered):
            targets.add("max")
    steps, earliest = [], provided_event_id + 1
    for step in experience["reflection"]["steps"]:
        action, match, reason = step["action"], None, "no_action_specific_observation"
        if action == "read_full_table":
            match = next((row for row in reads if row["event_id"] >= earliest), None)
        elif action == "check_report_consistency":
            reason = "prediction_explanation_semantics_require_independent_review"
        else:
            for event in operations:
                value = event["result"]
                if event["event_id"] < earliest:
                    continue
                observed = {
                    "bind_columns": bool(event["source_bindings"]),
                    "select_scope": value["operation"] == "filter"
                        and (bool(value["filter_predicates"]) or
                             ("universal" in features["types"]
                              and set(value["selected_row_ids"]) ==
                              set(range(1, len(table["rows"]) + 1)))),
                    "aggregate": bool(targets) and value["operation"] in targets,
                    "compare": value["operation"] == "compare"
                        and "comparison" in features["types"],
                }.get(action, False)
                if observed:
                    match = event
                    break
        if match:
            earliest = match["event_id"]
        steps.append({"action": action, "instruction": step["instruction"],
                      "matched": bool(match), "event_id": match["event_id"] if match else None,
                      "reason": "action_specific_current_source_observed" if match else reason})
        # Ordered method requirements cannot be satisfied by skipping a step.
        if not match:
            earliest = max((row["event_id"] for row in rows), default=earliest) + 1
    matched = sum(step["matched"] for step in steps)
    return {"version": VERSION, "knowledge_id": experience["card"]["knowledge_id"],
            "knowledge_version": experience["card"]["version"],
            "outcome": "complete_observable_steps" if matched == len(steps) else
                       "partial_observable_steps" if matched else "provided_no_observed_execution",
            "required_steps": len(steps), "matched_steps": matched, "steps": steps,
            "task_features": features, "semantic_use": "pending_independent_review",
            "repeated_error": "pending_original_source_and_behavior_review",
            "causal_improvement": "not_established",
            "boundary": "Exact action observations do not establish semantic applicability, correct answers or causal benefit"}
