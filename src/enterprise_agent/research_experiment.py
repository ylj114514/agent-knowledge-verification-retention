"""Paired V/K execution with frozen inputs and evaluator-only labels."""

from __future__ import annotations

import copy
import hashlib
import json
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from enterprise_agent.agent import run_agent
from enterprise_agent.audit import AuditStore
from enterprise_agent.config import load_config
from enterprise_agent.research_scoring import SCORING_VERSION, score_task, summarize_scores
from enterprise_agent.retrieval import EvidenceIndex, load_retrieval_config


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_new(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)


def snapshot_database(source, target):
    """SQLite backup includes committed WAL content; never replaces either file."""
    source, target = Path(source).resolve(), Path(target).resolve()
    if not source.is_file() or target.exists():
        raise ValueError("Snapshot requires an existing source and a new destination")
    target.parent.mkdir(parents=True, exist_ok=True)
    # Reserve exclusively, then use SQLite backup into this new empty database.
    with target.open("xb"):
        pass
    with sqlite3.connect(source.as_uri() + "?mode=ro", uri=True) as origin:
        with sqlite3.connect(target) as destination:
            origin.backup(destination)
    return {"path": str(target), "sha256": digest(target), "source": str(source)}


def _dataset_split_checks(tasks):
    ownership = {}
    for task in tasks:
        for name in ("group_id", "paraphrase_group_id", "paraphrase_group_ids", "fact_group_ids", "calculation_group_ids"):
            values = task.get(name, [])
            values = [values] if isinstance(values, str) else values
            for value in values:
                key = (name, value)
                previous = ownership.setdefault(key, task["split"])
                if previous != task["split"]:
                    raise ValueError("Same underlying group appears across dataset splits")


def _knowledge_usage_v2(events, task, contracts):
    from enterprise_agent.knowledge_usage_v2 import bind_method_contract, score_method_usage
    rows = []
    for event in events:
        if event.get("name") != "search_knowledge" or not (event.get("result") or {}).get("ok"):
            continue
        for card in event["result"].get("results", []):
            if card["kind"] not in {"method", "correction"}:
                continue
            linked_reads = [row for row in events if row.get("event_type") == "knowledge_read"
                and row.get("name") == "record_read" and row.get("event_id", 0) > event["event_id"]
                and bool(event.get("task_id")) and bool(event.get("session_id"))
                and row.get("task_id") == event["task_id"] and row.get("session_id") == event["session_id"]
                and (row.get("result") or {}).get("knowledge_id") == card["knowledge_id"]
                and row["result"].get("version") == card["version"]
                and row["result"].get("task_id") == event["task_id"]
                and row["result"].get("session_id") == event["session_id"]
                and row["result"].get("event_id") == event["event_id"]
                and bool(row["result"].get("read_id"))]
            if not linked_reads:
                rows.append({"knowledge_id": card["knowledge_id"], "version": card["version"],
                    "actual_read_verified": False, "assessment": {"outcome": "needs_human_review",
                        "reason": "Search returned a method but no matching actual task/session/version read event was recorded",
                        "causal_effect": "not_established"}})
                continue
            read_event = min(linked_reads, key=lambda row: row["event_id"])
            key = f"{card['knowledge_id']}:{card['version']}"
            contract = copy.deepcopy(contracts.get(key, contracts.get(card["knowledge_id"], {})))
            if contract and any(step.get("claim_id") == "$current_numeric_claim"
                                for step in contract.get("steps", [])):
                primary = next((claim for claim in task["claims"] if claim["claim_kind"] == "numeric_fact"), None)
                if primary:
                    contract = bind_method_contract(contract, primary)
            # A training-defined placeholder is instantiated only in the evaluator.
            for step in contract.get("steps", []):
                if step.get("claim_id") == "$primary_claim":
                    step["claim_id"] = task["claims"][0]["claim_id"]
            rows.append({"knowledge_id": card["knowledge_id"], "version": card["version"],
                         "actual_read_verified": True, "read_id": read_event["result"]["read_id"],
                         "read_event_id": read_event["event_id"],
                         "assessment": score_method_usage(card, events, read_event["event_id"],
                                                          {**task.get("context", {}),
                                                           "doc_ids": task["doc_ids"]}, contract)})
    return rows


def _method_task_observation(method_rows, events, variant):
    if variant != "K":
        return {"task_denominator": 0, "retrieval_status": "not_enabled",
                "outcome": "not_enabled", "causal_effect": "not_established"}
    attempts = [row for row in events if row.get("event_type") == "tool"
                and row.get("name") == "search_knowledge"]
    successful = [row for row in attempts if (row.get("result") or {}).get("ok") is True]
    if not attempts:
        retrieval_status = "not_queried"
    elif not successful:
        retrieval_status = "query_failed"
    elif not method_rows:
        retrieval_status = "queried_no_method_found"
    elif not any(row.get("actual_read_verified") for row in method_rows):
        retrieval_status = "returned_read_not_logged"
    elif not all(row.get("actual_read_verified") for row in method_rows):
        retrieval_status = "partial_read_not_logged"
    else:
        retrieval_status = "method_found"
    outcomes = [row["assessment"].get("outcome") for row in method_rows]
    outcome = next((name for name in ("misused_inapplicable", "needs_human_review",
                                      "found_not_used", "correct_execution") if name in outcomes),
                   "no_applicable_knowledge_found")
    if method_rows and not all(row.get("actual_read_verified") is True for row in method_rows):
        outcome = "needs_human_review"
    return {"task_denominator": 1, "retrieval_status": retrieval_status, "outcome": outcome,
            "query_attempts": len(attempts), "successful_queries": len(successful),
            "method_returned_count": len(method_rows),
            "method_read_count": sum(row.get("actual_read_verified") is True for row in method_rows),
            "causal_effect": "not_established",
            "boundary": "No returned method means not found, not proof that no applicable method exists"}


def _fixed_run_budgets(settings, planned_runs, max_calls, max_tools, max_seconds, max_tokens):
    return {"max_model_calls": min(settings.max_model_calls, max_calls // planned_runs),
            "max_tool_calls": min(settings.max_tool_calls, max_tools // planned_runs),
            "timeout_seconds": min(settings.timeout_seconds, max_seconds / planned_runs - 1),
            "max_total_tokens": max_tokens // planned_runs}


def _pair_fits(budgets, remaining_calls, remaining_tools, remaining_seconds, remaining_tokens):
    return (budgets["max_model_calls"] >= 1 and budgets["max_tool_calls"] >= 1
            and budgets["timeout_seconds"] >= 1 and budgets["max_total_tokens"] >= 128
            and remaining_calls >= 2 * budgets["max_model_calls"]
            and remaining_tools >= 2 * budgets["max_tool_calls"]
            and remaining_seconds >= 2 * budgets["timeout_seconds"]
            and remaining_tokens >= 2 * budgets["max_total_tokens"])


def run_paired_experiment(root, tasks_path, labels_path, output_dir, *, config=None,
                          retrieval_config=None, knowledge_snapshot=None, contracts_path=None,
                          split="test", task_ids=None, repeats=1, max_pairs=2,
                          max_model_calls_total=32, max_tool_calls_total=72,
                          max_elapsed_seconds=300, max_tokens_total=250000,
                          mechanism_forced_search=False, model_factory=None,
                          runner=None):
    """One new session/runtime/knowledge clone for every paired task and repeat.

    Injected models/runners are contract tests. No score is sent to any agent.
    Unapproved labels only yield preliminary checks, never accepted accuracy.
    """
    root, output = Path(root).resolve(), Path(output_dir).resolve()
    if output.exists():
        raise ValueError("Experiment output already exists; choose a new version directory")
    if type(repeats) is not int or not 1 <= repeats <= 5 or type(max_pairs) is not int or not 1 <= max_pairs <= 30:
        raise ValueError("Invalid repeat/pair budget")
    if min(max_model_calls_total, max_tool_calls_total, max_elapsed_seconds, max_tokens_total) < 1:
        raise ValueError("Experiment budgets must be positive")
    tasks_data = json.loads(Path(tasks_path).read_text(encoding="utf-8-sig"))
    labels_data = json.loads(Path(labels_path).read_text(encoding="utf-8-sig"))
    tasks = tasks_data["tasks"]
    _dataset_split_checks(tasks)
    if len({task["task_id"] for task in tasks}) != len(tasks):
        raise ValueError("Duplicate task identifiers")
    selected = [task for task in tasks if task["split"] == split and
                (task_ids is None or task["task_id"] in task_ids)][:max_pairs]
    if not selected:
        raise ValueError("No tasks match the frozen experiment selection")
    labels = {label["task_id"]: label for label in labels_data["labels"]}
    if any(task["task_id"] not in labels for task in selected):
        raise ValueError("Selected task lacks an evaluator-only label")
    settings = load_config(config, root)
    fixed_budgets = _fixed_run_budgets(settings, len(selected) * repeats * 2,
        max_model_calls_total, max_tool_calls_total, max_elapsed_seconds, max_tokens_total)
    retrieval = load_retrieval_config(root, retrieval_config)
    index = EvidenceIndex(root, retrieval)
    contracts = json.loads(Path(contracts_path).read_text(encoding="utf-8")) if contracts_path else {}
    contracts = contracts.get("contracts", contracts)
    output.mkdir(parents=True)
    source = knowledge_snapshot or root / "runtime/knowledge.sqlite3"
    frozen = output / "frozen-knowledge.sqlite3"
    snapshot = snapshot_database(source, frozen)
    frozen_configuration = {"schema_version": "paired-research-rn-v1", "scoring_version": SCORING_VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(), "dataset_version": tasks_data.get("dataset_version"),
        "tasks_sha256": digest(tasks_path), "labels_sha256": digest(labels_path),
        "labels_boundary": "Evaluator only; no labels or scores sent to tools/model",
        "split": split, "task_ids": [task["task_id"] for task in selected], "repeats": repeats,
        "model_configuration": settings.public_dict(), "retrieval": retrieval,
        "index_version": index.index_version, "knowledge_snapshot": snapshot,
        "prompt_sha256": {name: digest(root / "prompts" / name) for name in (
            "system_verification_experiment.txt", "system_knowledge_experiment_addendum.txt")},
        "mechanism_forced_search": mechanism_forced_search,
        "purpose": "forced-retrieval mechanism check" if mechanism_forced_search else "neutral autonomous paired observation",
        "run_mode": "contract_test" if model_factory or runner else "live_agent",
        "budgets": {"max_pairs": max_pairs, "max_model_calls_total": max_model_calls_total,
                    "max_tool_calls_total": max_tool_calls_total, "max_elapsed_seconds": max_elapsed_seconds,
                    "max_tokens_total": max_tokens_total},
        "fixed_per_run_budgets": fixed_budgets,
        "pair_admission": "Reserve both identical run allowances before starting; no tail clipping",
        "memory_costs": {"generation": {"status": "not_measured_in_this_execution"},
                         "review": {"status": "independent_human_review_pending"},
                         "maintenance": {"status": "separate_update_experiment"}},
        "pricing": {"verified_unit_prices": None, "cost": None},
        "limitations": ["Exploratory sample, no causal conclusion", "Unreviewed labels are preliminary",
                        "Live model name is configured identifier; immutable backend revision may be unavailable"]}
    write_new(output / "configuration.json", frozen_configuration)
    start, calls, tools, charged_tokens = time.monotonic(), 0, 0, 0
    records, pair_rows = [], []
    execute = runner or run_agent
    for repeat in range(repeats):
        for position, task in enumerate(selected):
            pair = {"task_id": task["task_id"], "repeat": repeat + 1, "variants": {},
                    "is_synthetic": bool(task.get("is_synthetic"))}
            if not _pair_fits(fixed_budgets, max_model_calls_total - calls,
                    max_tool_calls_total - tools, max_elapsed_seconds - (time.monotonic() - start),
                    max_tokens_total - charged_tokens):
                pair["variants"] = {variant: {"status": "not_run", "reason": "insufficient_budget_for_full_equal_pair"}
                                    for variant in ("V", "K")}
                pair_rows.append(pair)
                continue
            # Alternate execution order to make ordering explicit rather than confounded.
            order = ("V", "K") if (repeat + position) % 2 == 0 else ("K", "V")
            for variant in order:
                run_name = f"{task['task_id']}-r{repeat + 1}-{variant}"
                runtime = output / "runs" / run_name
                runtime.mkdir(parents=True)
                task_db = runtime / "knowledge.sqlite3"
                snapshot_database(frozen, task_db)
                bounded = settings.model_copy(update={
                    "max_model_calls": fixed_budgets["max_model_calls"],
                    "max_tool_calls": fixed_budgets["max_tool_calls"],
                    "timeout_seconds": fixed_budgets["timeout_seconds"],
                    "request_timeout_seconds": min(settings.request_timeout_seconds,
                                                   fixed_budgets["timeout_seconds"])})
                question = task["question"]
                if mechanism_forced_search and variant == "K":
                    question += "\n本次仅是强制检索机制检查：先调用 search_knowledge，再执行核验。"
                allowed_task_fields = {"companies", "report_periods", "task_types", "metrics", "available_on"}
                knowledge_context = {key: value for key, value in task.get("context", {}).items()
                                     if key in allowed_task_fields}
                retrieval_options = {"mode": retrieval["retrieval"]["default_mode"],
                                     "top_k": retrieval["retrieval"]["top_k"],
                                     "candidate_k": retrieval["retrieval"]["candidate_k"],
                                     "rrf_k": retrieval["retrieval"]["rrf_k"],
                                     "available_on": task.get("context", {}).get("available_on")}
                if not retrieval_options["available_on"]:
                    retrieval_options.pop("available_on")
                result = execute(question, task["doc_ids"], config=bounded,
                    session_id="research_session_" + uuid4().hex, root=root,
                    model=model_factory(task, variant, repeat) if model_factory else None,
                    variant=variant, claims=task["claims"], retrieval_options=retrieval_options,
                    knowledge_context=knowledge_context if variant == "K" else None,
                    experiment_options={"prompt_profile": "research_v1", "runtime_dir": runtime,
                        "readonly_knowledge": True, "knowledge_db_path": task_db,
                        "retrieval_config": retrieval, "max_total_tokens": fixed_budgets["max_total_tokens"]})
                calls += result.get("model_calls", 0)
                tools += result.get("tool_calls", 0)
                usage = result.get("token_usage") or {}
                # Missing usage consumes this fixed run allowance, not the partner's allowance.
                charged_tokens += (usage.get("total_tokens", 0) if not usage.get("unreported_calls")
                                   else fixed_budgets["max_total_tokens"])
                audit = AuditStore(runtime / "audit.sqlite3")
                exported = audit.export_run(result["task_id"])
                score = score_task(task, labels[task["task_id"]], result, exported["events"])
                score["method_usage_v2"] = _knowledge_usage_v2(exported["events"], task, contracts)
                score["method_task_observation"] = _method_task_observation(
                    score["method_usage_v2"], exported["events"], variant)
                entry = {"pair_task_id": task["task_id"], "repeat": repeat + 1,
                         "variant": variant, "result": result, "score": score, "audit": exported,
                         "runtime": str(runtime), "initial_knowledge_sha256": digest(frozen)}
                write_new(runtime / "result.evaluation-only.json", entry)
                # UI may read the evaluation export; agent/tool scopes never include artifacts.
                pair["variants"][variant] = {"status": result["status"], "score": score,
                    "model_calls": result["model_calls"], "tool_calls": result["tool_calls"],
                    "elapsed_seconds": result.get("elapsed_seconds"), "token_usage": usage,
                    "result_path": str(runtime / "result.evaluation-only.json")}
                records.append(entry)
            pair_rows.append(pair)
    summary = {"configuration": frozen_configuration, "pairs": pair_rows,
        "by_variant": {variant: summarize_scores([row["score"] for row in records if row["variant"] == variant])
                       for variant in ("V", "K")},
        "actual_budget_usage": {"model_calls": calls, "tool_calls": tools,
            "charged_tokens": charged_tokens, "elapsed_seconds": round(time.monotonic() - start, 6)},
        "paired_status_differences": [{"task_id": pair["task_id"], "repeat": pair["repeat"],
            "V": pair["variants"].get("V", {}).get("score", {}).get("preliminary_status", "not_run"),
            "K": pair["variants"].get("K", {}).get("score", {}).get("preliminary_status", "not_run")}
            for pair in pair_rows],
        "effect_claim": "Not established; report paired observations, pending reviews and failures without presumed improvement"}
    for variant in ("V", "K"):
        count = sum(row["variant"] == variant for row in records)
        summary["by_variant"][variant]["planned_task_denominator"] = len(pair_rows)
        summary["by_variant"][variant]["executed_tasks"] = count
        summary["by_variant"][variant]["not_run"] = len(pair_rows) - count
        observations = [row["score"]["method_task_observation"] for row in records
                        if row["variant"] == variant]
        summary["by_variant"][variant]["method_observations"] = {
            "planned_task_denominator": len(pair_rows) if variant == "K" else 0,
            "observed_task_denominator": len(observations) if variant == "K" else 0,
            "not_run": len(pair_rows) - len(observations) if variant == "K" else 0,
            "retrieval_states": {name: sum(row["retrieval_status"] == name for row in observations)
                for name in ("not_queried", "query_failed", "queried_no_method_found", "method_found",
                             "returned_read_not_logged", "partial_read_not_logged")},
            "outcomes": {name: sum(row["outcome"] == name for row in observations)
                for name in ("no_applicable_knowledge_found", "found_not_used", "correct_execution",
                             "misused_inapplicable", "needs_human_review")}}
        for cohort in ("all", "real", "synthetic"):
            planned = sum(cohort == "all" or pair["is_synthetic"] == (cohort == "synthetic")
                          for pair in pair_rows)
            cohort_summary = summary["by_variant"][variant][cohort]
            cohort_summary["planned_task_denominator"] = planned
            for field in ("preliminary_status", "accepted_status"):
                cohort_summary[field]["coverage_over_planned"] = (
                    cohort_summary[field]["scored_denominator"] / planned if planned else None)
    write_new(output / "summary.json", summary)
    public = copy.deepcopy(summary)
    for pair in public["pairs"]:
        for row in pair["variants"].values():
            row.get("score", {}).pop("expected_status", None)
    write_new(output / "summary.public.json", public)
    public_records = []
    for row in records:
        score = copy.deepcopy(row["score"])
        score.pop("expected_status", None)
        public_records.append({"task_id": row["pair_task_id"], "repeat": row["repeat"],
            "variant": row["variant"], "actual_result": row["result"], "score": score,
            "actual_events": row["audit"]["events"]})
    write_new(output / "pairs.public.json", {"schema_version": "paired-observations-rn-v1",
                                            "records": public_records,
                                            "effect_claim": "Not established"})
    return summary
