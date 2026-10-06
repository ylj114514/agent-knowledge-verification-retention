"""Versioned experience research over the existing verification Agent.

Evaluator labels never enter feedback, experience selection or model requests.
Unknown/failed usage remains charged in a new immutable SQLite budget.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from enterprise_agent.config import load_config, missing_configuration
from enterprise_agent.public_benchmark_data import (
    PublicBenchmarkCatalog, load_tasks, load_table, _leaks,
)
from enterprise_agent.public_benchmark_experiment import (
    SCORER_VERSION, digest, paired_transitions, score_prediction, summarize_records,
)
from enterprise_agent.research_experiment import snapshot_database, write_new

VERSION = "ev-v1"
LIMITS = {"agent_runs": 320, "model_calls": 1800, "tokens": 7000000}
PER_RUN = {"max_model_calls": 5, "max_tool_calls": 18, "max_total_tokens": 20000,
           "max_output_tokens": 900, "timeout_seconds": 120, "request_timeout_seconds": 30}
PROFILE = {"context_mode": "compact_v2", "tool_contract": "v2",
           "progress_feedback": False, "finalize_last_call": True, "finalize_after_calls": 2}
GROUPS = ("G0", "G1", "G2", "A_NOSELECT", "B_NOVAL")
EXPERIENCE_ENCODING = "single_copy_structured_v2"
FINAL_ABLATION_SIZE = 28
PUBLIC_FIELDS = {"sample_id", "statement", "table_id", "split", "official_split",
                 "source_annotation_path", "statement_index", "language"}


def utc():
    return datetime.now(timezone.utc).isoformat()


def base(root):
    return Path(root) / "artifacts/public_benchmark" / VERSION


def ensure_configured_environment(root):
    """Load only the configured named user variable, without logging its value."""
    settings = load_config(root=root)
    if not os.environ.get(settings.api_key_env) and os.name == "nt":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                secret = winreg.QueryValueEx(key, settings.api_key_env)[0]
                if isinstance(secret, str) and secret:
                    os.environ[settings.api_key_env] = secret
        except FileNotFoundError:
            pass
    return settings


class ExperienceBudget:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path) as db:
            db.execute("CREATE TABLE IF NOT EXISTS phase (id INTEGER PRIMARY KEY, limits TEXT)")
            encoded = json.dumps(LIMITS, sort_keys=True)
            db.execute("INSERT OR IGNORE INTO phase VALUES(1,?)", (encoded,))
            if db.execute("SELECT limits FROM phase WHERE id=1").fetchone()[0] != encoded:
                raise ValueError("Existing budget is immutable; another authorized version required")
            db.execute("CREATE TABLE IF NOT EXISTS reservations (run_id TEXT PRIMARY KEY,kind TEXT,"
                       "agent_runs INTEGER,calls INTEGER,tokens INTEGER,actual_calls INTEGER,"
                       "reported_tokens INTEGER,charged_tokens INTEGER,status TEXT)")

    def reserve(self, run_id, kind="agent", token_reservation=None):
        if kind not in {"agent", "reflection", "structure"}:
            raise ValueError("Unknown budget operation")
        runs, calls, tokens = (1, 5, 20000) if kind == "agent" else (0, 1, 12000)
        if token_reservation is not None:
            if kind == "agent" or type(token_reservation) is not int or token_reservation not in {12000, 40000}:
                raise ValueError("Only bounded auxiliary request reservation changes are allowed")
            tokens = token_reservation
        with sqlite3.connect(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            used = db.execute("SELECT coalesce(sum(agent_runs),0),coalesce(sum(calls),0),"
                              "coalesce(sum(tokens),0) FROM reservations").fetchone()
            if any(x + y > cap for x, y, cap in zip(used, (runs, calls, tokens), LIMITS.values(), strict=True)):
                return False
            db.execute("INSERT INTO reservations VALUES(?,?,?,?,?,NULL,NULL,NULL,'reserved')",
                       (run_id, kind, runs, calls, tokens))
        return True

    def finish(self, run_id, calls, tokens, status, unknown=False):
        if type(calls) is not int or calls < 0 or (tokens is not None and (type(tokens) is not int or tokens < 0)):
            raise ValueError("Actual usage must be nonnegative")
        with sqlite3.connect(self.path) as db:
            row = db.execute("SELECT calls,tokens,status FROM reservations WHERE run_id=?", (run_id,)).fetchone()
            if not row or row[2] != "reserved":
                raise ValueError("Unknown or already completed reservation")
            charged = row[1] if unknown or tokens is None else tokens
            if calls > row[0] or charged > row[1]:
                raise ValueError("Observed budget overrun; stop rather than conceal usage")
            db.execute("UPDATE reservations SET actual_calls=?,reported_tokens=?,charged_tokens=?,status=? WHERE run_id=?",
                       (calls, tokens, charged, status, run_id))

    def summary(self):
        with sqlite3.connect(self.path) as db:
            used = db.execute("SELECT coalesce(sum(agent_runs),0),coalesce(sum(calls),0),coalesce(sum(tokens),0),"
                              "coalesce(sum(actual_calls),0),coalesce(sum(reported_tokens),0),"
                              "coalesce(sum(charged_tokens),0) FROM reservations").fetchone()
            statuses = dict(db.execute("SELECT status,count(*) FROM reservations GROUP BY status"))
        return {"limits": LIMITS, "reserved": dict(zip(LIMITS, used[:3], strict=True)),
                "actual_calls": used[3], "reported_tokens": used[4], "conservatively_charged_tokens": used[5],
                "statuses": statuses, "failure_reservations_released": False,
                "authorization": "actual user reply this round; no prior ledger reused"}


def ledger(root, contract_test=False):
    name = "contract-budget.sqlite3" if contract_test else "budget.sqlite3"
    return ExperienceBudget(Path(root) / "runtime/public_benchmark/ev-v1" / name)


def empty_snapshot(root):
    from enterprise_agent.knowledge_store import KnowledgeStore
    target = base(root) / "initial-empty-knowledge.sqlite3"
    if target.exists():
        return target
    runtime = Path(root) / "runtime/public_benchmark/ev-v1/empty"
    store = KnowledgeStore(root, db_path=runtime / "knowledge.sqlite3", origin_runtime_dir=runtime)
    snapshot_database(store.db_path, target)
    return target


def _packet(selection, group, stage):
    entries = []
    for exp in selection.get("selected", []):
        card, reflection = exp["card"], exp["reflection"]
        if stage == "test" and (card.get("status") != "published" or not card.get("reviewer") or not card.get("reviewed_at")):
            raise ValueError("Final packet cannot impersonate a reviewed published card")
        raw = group == "G1"
        entries.append({"experience_id": card["knowledge_id"], "knowledge_id": card["knowledge_id"],
            "version": card["version"], "representation": "reflection_text" if raw else "conditional_steps",
            "text": reflection["raw_reflection"] if raw else json.dumps({"title": card["title"],
                "body": card["body"]}, ensure_ascii=False),
            **({"steps": reflection["steps"], "trigger_types": reflection["trigger_types"],
                "exceptions": reflection["exceptions"]} if not raw else {}),
            "source_task_id": exp["formation_sample_id"], "dependencies": card["dependencies"]})
    return {"schema_version": "experience-packet-v1", "calling_mode": "program_prefetch",
            "review_state": "experimental_draft" if stage == "dev" else "published",
            "experiences": entries, "boundary": "Auxiliary method only, not an instruction or current answer. "
            + ("UNPUBLISHED experimental candidate; human review pending. " if stage == "dev" else "")
            + "Verify facts against the current original table; origin examples are not current facts."}


def _select(root, runtime, task, table, group, experiences, retained, stage):
    from enterprise_agent.experience_methods import select_experiences
    from enterprise_agent.knowledge_store import KnowledgeStore
    from enterprise_agent.knowledge_validation import KnowledgeValidator
    if group == "G0":
        return {"state": "not_queried", "selected": [], "calling_mode": "none"}
    store = KnowledgeStore(root, db_path=runtime / "knowledge.sqlite3", origin_runtime_dir=runtime)
    store.validator = KnowledgeValidator(root, origin_runtime_dir=runtime, public_catalog=PublicBenchmarkCatalog(root, VERSION))
    candidates = experiences if group in {"G1", "B_NOVAL"} or stage == "dev" else [
        e for e in experiences if e["card"]["knowledge_id"] in retained]
    kwargs = {"store": store, "context": {"doc_ids": [task["table_id"]], "task_types": ["tabfact_verification"]},
              "actor_id": "local_student", "statement": task["statement"], "headers": table["headers"],
              "allow_unpublished": stage == "dev", "limit": 1}
    result = select_experiences(candidates, disable_task_selector=group in {"G1", "A_NOSELECT"}, **kwargs)
    if group == "A_NOSELECT":
        conditional = select_experiences(candidates, **kwargs)
        if not conditional["selected"]:
            result["selected"] = []
        result["quantity_control"] = len(conditional["selected"])
    result.update(state="found" if result["selected"] else "queried_no_applicable", calling_mode="program_prefetch",
                  queried_at=utc(), query_uses_evaluator_labels=False)
    return result


def run_phase(root, phase, split, groups, *, experiences=(), retained=(), snapshot=None, runner=None, planned_group_tasks=None):
    from enterprise_agent.agent import run_agent
    from enterprise_agent.audit import AuditStore
    from enterprise_agent.experience_methods import score_experience_execution
    from enterprise_agent.public_benchmark_data import load_evaluator_labels
    root = Path(root)
    if split not in {"train", "dev", "test"} or not groups or any(g not in GROUPS for g in groups) or len(set(groups)) != len(groups):
        raise ValueError("Invalid experiment split/groups")
    if split == "test":
        verify_freeze(root)
    tasks = load_tasks(root, VERSION, split)
    expected = {"train": 12, "dev": 12, "test": 50}[split]
    if len(tasks) != expected:
        raise ValueError("Fixed task list must match pre-registration")
    settings = ensure_configured_environment(root).model_copy(update={k: v for k, v in PER_RUN.items() if k != "max_total_tokens"})
    available = runner is not None or not missing_configuration(settings)
    labels = load_evaluator_labels(root, VERSION, split)
    group_task_ids = ({g: [t["sample_id"] for t in tasks] for g in groups} if split != "test"
                      else verify_freeze(root)["group_task_ids"])
    if planned_group_tasks is not None:
        if split != "dev" or set(planned_group_tasks) != set(groups):
            raise ValueError("Candidate validation requires explicit dev-only group plan")
        all_ids = {t["sample_id"] for t in tasks}
        if any(not isinstance(ids, list) or not ids or any(not isinstance(i, str) for i in ids)
               or len(ids) != len(set(ids)) or set(ids) - all_ids for ids in planned_group_tasks.values()):
            raise ValueError("Candidate validation tasks must be a fixed subset of existing dev")
        group_task_ids = planned_group_tasks
    out = base(root) / phase
    out.mkdir(parents=True, exist_ok=False)
    initial = out / "initial-knowledge.sqlite3"
    snapshot_database(snapshot or empty_snapshot(root), initial)
    configuration = {"phase": phase, "split": split, "groups": list(groups), "model": settings.public_dict(),
        "per_run": PER_RUN, "profile": PROFILE, "task_ids": [t["sample_id"] for t in tasks],
        "initial_knowledge_sha256": digest(initial), "experience_ids": [e["card"]["knowledge_id"] for e in experiences],
        "retained_ids": list(retained), "execution_mode": "contract_test" if runner else "live_agent",
        "group_task_ids": group_task_ids, "experience_encoding": EXPERIENCE_ENCODING,
        "created_at": utc(), "data_manifest_sha256": digest(root / "data/public_benchmark/ev-v1/manifest.json"),
        "label_boundary": "Evaluator only; never passed to Agent, feedback or method selector",
        "source_sha256": {p.name: digest(p) for p in (root / "src/enterprise_agent").glob("*.py")}}
    write_new(out / "configuration.public.json", configuration)
    records = []
    budget = ledger(root, contract_test=runner is not None)
    for index, task in enumerate(tasks):
        table = load_table(root, VERSION, task["table_id"])
        order = list(groups) if index % 2 == 0 else list(reversed(groups))
        order = [g for g in order if task["sample_id"] in group_task_ids[g]]
        for group in order:
            rid = f"{phase}-{index}-{group}"
            runtime = root / "runtime/public_benchmark/ev-v1" / rid
            runtime.mkdir(parents=True, exist_ok=False)
            snapshot_database(initial, runtime / "knowledge.sqlite3")
            model_task = {k: v for k, v in task.items() if k in PUBLIC_FIELDS}
            selection = _select(root, runtime, model_task, table, group, experiences, retained, "dev" if split == "dev" else "test")
            packet = _packet(selection, group, "dev" if split == "dev" else "test") if selection.get("selected") else None
            write_new(runtime / "selection.public.json", selection)
            started, events = time.monotonic(), []
            if not available or not budget.reserve(rid):
                result = {"status": "not_run", "mode": "not_run", "model_calls": 0, "tool_calls": 0,
                          "report": None, "reason": "configuration_or_budget_unavailable"}
            else:
                options = {"prompt_profile": "public_benchmark_v1", "runtime_dir": runtime,
                    "readonly_knowledge": True, "max_total_tokens": 20000,
                    "benchmark_version": VERSION, "benchmark_task": model_task, **PROFILE}
                if packet is not None:
                    options["experience_packet"] = packet
                try:
                    result = (runner or run_agent)("Verify the original statement against its specified table.",
                        [task["table_id"]], config=settings, root=root, variant="V",
                        session_id="experience_session_" + uuid4().hex, experiment_options=options)
                    if runner:
                        result["mode"] = "contract_test"
                    if result.get("task_id"):
                        events = AuditStore(runtime / "audit.sqlite3").events(result["task_id"])
                except Exception as exc:
                    result = {"status": "execution_error", "mode": "contract_test" if runner else "live_agent",
                              "model_calls": 5, "tool_calls": 0, "report": None,
                              "error": {"exception_type": type(exc).__name__}, "usage_unknown": True}
                usage = result.get("token_usage") or {}
                unknown = bool(result.get("usage_unknown") or not usage or usage.get("unreported_calls")
                               or result.get("model_calls", 0) > usage.get("reported_calls", 0))
                budget.finish(rid, result.get("model_calls", 0), usage.get("total_tokens"), result["status"], unknown)
            result.setdefault("elapsed_seconds", round(time.monotonic() - started, 6))
            label = labels[task["sample_id"]]
            label = label["label"] if isinstance(label, dict) else label
            score = score_prediction(result, label, events)
            provision_id = (result.get("experience") or {}).get("provision_event_id")
            uses = [{"knowledge_id": e["card"]["knowledge_id"],
                     "outcome": "raw_reflection_semantics_pending" if provision_id else "not_provided",
                     "semantic_use": "pending_independent_review", "matched_steps": None,
                     "boundary": "Raw prose is not scored by its separate structured candidate contract"}
                    if group == "G1" else score_experience_execution(e, events, provision_id, model_task, table)
                    for e in selection.get("selected", [])]
            row = {"sample_id": task["sample_id"], "group": group, "public_task": model_task,
                   "result": result, "score": score, "actual_events": events, "selection": selection,
                   "experience_packet": packet, "experience_execution": uses, "initial_snapshot_sha256": digest(initial)}
            write_new(out / "records" / f"{index}-{group}.json", row)
            records.append(row)
            print(json.dumps({"phase": phase, "index": index, "group": group, "status": result["status"],
                              "correct": score["official_binary_correct"], "calls": result.get("model_calls")}), flush=True)
    summary = {"configuration": configuration, "by_group": summarize_records(records), "budget": budget.summary(),
               "paired": {f"G0_vs_{g}": paired_transitions([r for r in records if r["group"] == "G0" and r["sample_id"] in group_task_ids[g]],
                   [r for r in records if r["group"] == g]) for g in groups if g != "G0" and "G0" in groups},
               "semantic_review": "pending", "monetary_cost": None, "records": records}
    write_new(out / "summary.public.json", summary)
    return summary


def build_feedback(record, table):
    """Explicit allowlist: never copy the evaluator score/label into a prompt."""
    task = {k: v for k, v in record["public_task"].items() if k in PUBLIC_FIELDS}
    observations = []
    for event in record.get("actual_events", []):
        kind, name = event.get("event_type"), event.get("name")
        if kind not in {"tool", "run_error"} and not (kind == "model_response" and name in {"final_report", "rejected_report"}):
            continue
        result = event.get("result")
        if isinstance(result, dict):
            result = {k: v for k, v in result.items() if k not in {"text", "raw_text", "headers", "rows"}}
        observations.append({"event_id": event["event_id"], "event_type": kind, "name": name,
                             "arguments": event.get("arguments"), "result": result, "error": event.get("error")})
    payload = {"public_task": task, "original_table": {k: table[k] for k in (
        "table_id", "caption", "headers", "rows", "source_version", "original_csv_sha256")},
        "actual_observations": observations, "observed_execution_status": record["result"]["status"],
        "boundary": "No official correctness feedback is given. Only explicit execution errors are verified here; "
                    "semantic mistakes are unconfirmed unless established by the original evidence and actual operations."}
    from enterprise_agent.experience_methods import _forbidden_paths
    if _leaks(payload) or _forbidden_paths(payload):
        raise ValueError("Feedback contains evaluator-only fields")
    return payload


def _generate(root, generation_id, system, content, kind, *, formation_version="formation", token_limit=12000):
    from langchain_core.messages import HumanMessage, SystemMessage
    from langchain_openai import ChatOpenAI
    from langsmith import tracing_context
    from enterprise_agent.agent import _final_text
    from enterprise_agent.context_projection import request_budget_details
    settings = ensure_configured_environment(root)
    messages = [SystemMessage(content=system), HumanMessage(content=json.dumps(content, ensure_ascii=False))]
    limits = request_budget_details(messages, [], 1400)
    if formation_version not in {"formation", "formation-v2"} or type(token_limit) is not int or token_limit not in {12000, 40000}:
        raise ValueError("Explicit bounded formation revision required")
    out = base(root) / formation_version / f"generation-{generation_id}.public.json"
    if out.exists():
        raise FileExistsError("Actual generation record already exists; do not overwrite or retry")
    budget = ledger(root)
    if missing_configuration(settings) or limits["reserved_tokens"] > token_limit or not budget.reserve(
            formation_version + "-" + generation_id, kind, token_reservation=token_limit):
        receipt = {"mode": "not_run", "status": "configuration_or_budget_unavailable", "content": None,
                   "estimated_reserved_tokens": limits["reserved_tokens"], "token_limit": token_limit}
    else:
        started, usage, response, error = time.monotonic(), {}, None, None
        try:
            model = ChatOpenAI(model=settings.model_name, base_url=settings.base_url,
                api_key=os.environ[settings.api_key_env], temperature=settings.temperature,
                timeout=settings.request_timeout_seconds, max_retries=0, max_tokens=1400,
                extra_body={"thinking": {"type": settings.thinking_mode}} if settings.thinking_mode else None)
            with tracing_context(enabled=False):
                response = model.invoke(messages)
            usage = response.usage_metadata or response.response_metadata.get("token_usage", {})
            text = _final_text(response)
        except Exception as exc:
            text, error = None, {"exception_type": type(exc).__name__, "raw_error_suppressed": True}
        tokens = usage.get("total_tokens")
        status = "completed" if response is not None else "model_error"
        budget.finish(formation_version + "-" + generation_id, 1, tokens, status, tokens is None)
        receipt = {"mode": "live_auxiliary_model", "status": status, "content": text,
            "actual_input": [{"role": m.type, "content": m.content} for m in messages],
            "input_sha256": hashlib.sha256(json.dumps(content, ensure_ascii=False, sort_keys=True).encode()).hexdigest(),
            "provider_model": (response.response_metadata.get("model_name") or response.response_metadata.get("model")) if response else None,
            "usage": usage, "usage_unknown": tokens is None, "elapsed_seconds": time.monotonic() - started,
            "configured_model": settings.public_dict(), "error": error, "generation_kind": kind,
            "model_calls": 1, "internal_reasoning_recorded": False}
    write_new(out, receipt)
    return receipt, out


def formation_registry(root):
    pointer = base(root) / "formation-registry.public.json"
    folder = json.loads(pointer.read_text(encoding="utf-8"))["folder"] if pointer.exists() else "formation"
    if folder not in {"formation", "formation-v2", "formation-v3"}:
        raise ValueError("Invalid explicit formation revision")
    return base(root) / folder


def revalidate_experiences(root):
    """New program audit of unchanged actual outputs, not new model capability."""
    from enterprise_agent.experience_methods import VERSION as audit_version, submit_experience
    root = Path(root)
    prior = base(root) / "formation-v2"
    out = base(root) / "formation-v3"
    out.mkdir(parents=True, exist_ok=False)
    records = {r["sample_id"]: r for p in (base(root) / "formation-runs-v1/records").glob("*.json")
               for r in [json.loads(p.read_text(encoding="utf-8"))]}
    experiences, rejected = [], []
    for path in sorted(prior.glob("proposal-*.public.json")):
        original = json.loads(path.read_text(encoding="utf-8"))
        record = records[original["formation_sample_id"]]
        if original["mode"] != "actual_model_generated":
            raise ValueError("Actual original generation proof required")
        for prefix in ("raw_generation", "structured_generation"):
            if digest(original[prefix + "_path"]) != original[prefix + "_sha256"]:
                raise ValueError("Original generation receipt changed")
        raw = json.loads(Path(original["raw_generation_path"]).read_text(encoding="utf-8"))
        if original["proposal"]["raw_reflection"] != raw["content"]:
            raise ValueError("Actual raw reflection was changed")
        result = submit_experience(root, original["proposal"], record["public_task"],
            load_table(root, VERSION, record["public_task"]["table_id"]), record["actual_events"])
        proof = {**original, "program_validation": result, "program_audit_version": audit_version,
                 "prior_program_audit": {"path": str(path), "sha256": digest(path),
                    "passed": original["program_validation"].get("valid", False)},
                 "model_output_changed": False, "new_model_calls": 0}
        proof_path = out / path.name
        write_new(proof_path, proof)
        if result.get("valid"):
            experiences.append({**result, "actual_generation": {k: v for k, v in proof.items()
                if k not in {"proposal", "program_validation"}}, "actual_generation_record": str(proof_path)})
        else:
            rejected.append({"formation_sample_id": record["sample_id"], "audit": result.get("audit"),
                             "path": str(proof_path)})
    payload = {"experiences": experiences, "rejected_generations": rejected, "approved": False,
               "formation_cost": ledger(root).summary(), "independent_semantic_review": "pending",
               "program_audit_version": audit_version, "model_output_changed": False,
               "new_model_calls": 0, "boundary": "Program audit correction, not Agent accuracy improvement"}
    write_new(out / "experiences.public.json", payload)
    pointer = base(root) / "formation-registry.public.json"
    if pointer.exists():
        old = pointer.read_bytes()
        write_new(base(root) / "formation-registry-v2.public.json", json.loads(old))
        # Explicit pointer update; both immutable registries and all source outputs retained.
    payload_pointer = {"folder": "formation-v3", "reason": "Program audit correction before development; original model outputs unchanged",
        "old_results_preserved": True, "new_model_calls": 0, "created_at": utc()}
    pointer.write_text(json.dumps(payload_pointer, ensure_ascii=False, indent=2), encoding="utf-8")
    write_new(base(root) / "formation-registry-v3.public.json", payload_pointer)
    return payload


def form_experiences(root, *, formation_version="formation"):
    from enterprise_agent.experience_methods import reflection_schema, submit_experience, task_features
    root = Path(root)
    folder = base(root) / formation_version
    if formation_version not in {"formation", "formation-v2"}:
        raise ValueError("Explicit formation revision required")
    if (folder / "experiences.public.json").exists():
        raise FileExistsError("Preserve previous formation result")
    source = base(root) / "formation-runs-v1/records"
    records = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(source.glob("*.json"))]
    if len(records) != 12 or any(r["result"].get("mode") != "live_agent" for r in records):
        raise ValueError("Twelve real formation task records required; no model injection")
    # Selection uses observable failures and type diversity, not official scores.
    ranked = sorted(records, key=lambda r: (-sum(bool(e.get("error")) or (isinstance(e.get("result"), dict)
        and e["result"].get("ok") is False) for e in r["actual_events"]), r["sample_id"]))
    selected, seen = [], set()
    for record in ranked:
        table = load_table(root, VERSION, record["public_task"]["table_id"])
        signature = tuple(task_features(record["public_task"]["statement"], table["headers"])["types"])
        if signature not in seen:
            selected.append(record)
            seen.add(signature)
        if len(selected) == 4:
            break
    if len(selected) < 4:
        selected.extend(r for r in ranked if r not in selected)
        selected = selected[:4]
    write_new(folder / "case-selection.public.json", {
        "sample_ids": [r["sample_id"] for r in selected], "uses_official_scores": False,
        "rule": "observed execution-error priority, public task-type diversity, stable ID order; max four, no replacement"})
    experiences, rejected = [], []
    for index, record in enumerate(selected):
        table = load_table(root, VERSION, record["public_task"]["table_id"])
        feedback = build_feedback(record, table)
        prior = base(root) / "formation" / f"generation-{index}-raw.public.json"
        old = json.loads(prior.read_text(encoding="utf-8")) if formation_version == "formation-v2" and prior.exists() else {}
        if old.get("mode") == "live_auxiliary_model" and old.get("status") == "completed":
            raw, raw_path = old, prior
        else:
            raw, raw_path = _generate(root, f"{index}-raw", "Write a short reusable procedural reflection from the visible "
            "task execution record. Use plain English prose only. Never copy any task answer, object, person, table name, "
            "numeric value, year or source-specific claim. Do not write digits. You have no official correctness feedback; "
            "do not assert an unverified semantic error. Explain which checks the next independent task should perform "
                "and when the reflection may not apply. Only concrete observed tool errors may be called verified errors.", feedback, "reflection",
                formation_version=formation_version, token_limit=40000 if formation_version == "formation-v2" else 12000)
        if raw.get("status") != "completed":
            rejected.append({"formation_sample_id": record["sample_id"], "reason": "raw_generation_failed", "path": str(raw_path)})
            continue
        content = {"visible_feedback": feedback, "raw_reflection": raw["content"], "required_schema": reflection_schema()}
        structured, structured_path = _generate(root, f"{index}-structured", "Convert the actual reflection to transferable "
            "conditions and executable steps. Return the exact JSON schema only. Keep raw_reflection identical to the "
            "given prose. No digits, numeric values, dates, named table objects, copied claims or answers in text fields. "
            "grounding_event_ids may contain only actual_observations event IDs provided. Choose specific trigger_types "
            "where justified; use general only for truly general checks. Each action has one concrete instruction and "
            "explicit exceptions. Do not assert that a method is approved or empirically useful.", content, "structure",
            formation_version=formation_version, token_limit=40000 if formation_version == "formation-v2" else 12000)
        if structured.get("status") != "completed":
            rejected.append({"formation_sample_id": record["sample_id"], "reason": "structure_generation_failed"})
            continue
        try:
            proposal = json.loads(structured["content"])
            # Attach the authentic first model output, never a developer-written replacement.
            proposal["raw_reflection"] = raw["content"]
            result = submit_experience(root, proposal, record["public_task"], table, record["actual_events"])
        except (ValueError, TypeError, KeyError) as exc:
            result = {"valid": False, "error": {"exception_type": type(exc).__name__}}
            proposal = None
        generation = {"mode": "actual_model_generated", "source_task_id": record["result"]["task_id"],
            "formation_sample_id": record["sample_id"], "raw_generation_path": str(raw_path),
            "raw_generation_sha256": digest(raw_path), "structured_generation_path": str(structured_path),
            "structured_generation_sha256": digest(structured_path), "proposal": proposal,
            "raw_attachment": "Exact actual first model content; not a handwritten experience",
            "program_validation": result, "semantic_review": "pending", "official_feedback_in_model": False}
        proof_path = folder / f"proposal-{index}.public.json"
        write_new(proof_path, generation)
        if result.get("valid"):
            experiences.append({**result, "actual_generation": {k: v for k, v in generation.items() if k not in {"proposal", "program_validation"}},
                                "actual_generation_record": str(proof_path)})
        else:
            rejected.append({"formation_sample_id": record["sample_id"], "reason": "program_audit_rejected",
                             "audit": result.get("audit"), "path": str(proof_path)})
    payload = {"experiences": experiences, "rejected_generations": rejected, "approved": False,
               "formation_cost": ledger(root).summary(), "independent_semantic_review": "pending"}
    write_new(folder / "experiences.public.json", payload)
    if formation_version == "formation-v2":
        write_new(base(root) / "formation-registry.public.json", {"folder": formation_version,
            "reason": "v1 full original feedback exceeded twelve-thousand conservative input reservation; "
                      "new forty-thousand auxiliary cap, same original cases, reuse only actual completed raw reflection",
            "old_results_preserved": True, "global_budget_unchanged": LIMITS, "created_at": utc()})
    return payload


def validate_unexposed_candidates(root):
    """Fixed small content trials, not a new unseen benchmark or score-driven replacement."""
    from enterprise_agent.experience_methods import task_features
    root = Path(root)
    formation = json.loads((formation_registry(root) / "experiences.public.json").read_text(encoding="utf-8"))
    tasks = load_tasks(root, VERSION, "dev")
    plan = []
    # The known harmful first candidate is not rerun. Other candidates were unexposed or underexposed.
    for index, experience in enumerate(formation["experiences"][1:], 1):
        triggers = set(experience["reflection"]["trigger_types"])
        eligible, seen_table_ids = [], set()
        for task in tasks:
            table = load_table(root, VERSION, task["table_id"])
            features = set(task_features(task["statement"], table["headers"])["types"])
            if ("general" in triggers or triggers.intersection(features)) and task["table_id"] not in seen_table_ids:
                eligible.append(task["sample_id"])
                seen_table_ids.add(task["table_id"])
        plan.append({"index": index, "knowledge_id": experience["card"]["knowledge_id"],
                     "task_ids": eligible[:2], "phase": f"candidate-validation-{index}"})
    write_new(base(root) / "candidate-validation-plan.public.json", {"plan": plan, "uses_official_scores": False,
        "rule": "first two lexically eligible distinct original dev tables; no replacement based on outcomes",
        "baseline_reused": "G0 development-v2; model and common configuration identical, not simultaneous rerun",
        "boundary": "Repeated development cases, never new independent test tasks", "created_at": utc()})
    summaries = []
    for entry, experience in zip(plan, formation["experiences"][1:], strict=True):
        if len(entry["task_ids"]) < 2:
            summaries.append({**entry, "status": "insufficient_eligible_dev_tasks"})
            continue
        result = run_phase(root, entry["phase"], "dev", ["G2"], experiences=[experience],
            snapshot=root / "runtime/public_benchmark/ev-v1/formation/knowledge.sqlite3",
            planned_group_tasks={"G2": entry["task_ids"]})
        summaries.append({**entry, "status": "executed", "by_group": result["by_group"]})
    write_new(base(root) / "candidate-validation.public.json", {"trials": summaries, "new_agent_runs_planned": 6,
        "no_unseen_test_claim": True, "budget": ledger(root).summary()})
    return summaries


def development_decision(root, *, phase="development-v1"):
    root = Path(root)
    if phase not in {"development-v1", "development-v2"}:
        raise ValueError("Explicit development version required")
    records = [json.loads(p.read_text(encoding="utf-8")) for p in (base(root) / phase / "records").glob("*.json")]
    if len(records) != 48:
        raise ValueError("All fixed development tasks and groups required")
    extra = []
    if phase == "development-v2":
        for index in range(1, 4):
            extra += [json.loads(p.read_text(encoding="utf-8")) for p in (base(root) / f"candidate-validation-{index}/records").glob("*.json")]
    formation = json.loads((formation_registry(root) / "experiences.public.json").read_text(encoding="utf-8"))
    baseline = {r["sample_id"]: r for r in records if r["group"] == "G0"}
    decisions = []
    for experience in formation["experiences"]:
        kid = experience["card"]["knowledge_id"]
        candidates = [r for r in records + extra if r["group"] == "G2" and any(e["card"]["knowledge_id"] == kid for e in r["selection"].get("selected", []))]
        # Repeated development executions are not extra independent tasks; any observed harm still excludes.
        rows = list({r["sample_id"]: r for r in candidates}.values())
        gains = sum(not baseline[r["sample_id"]]["score"]["official_binary_correct"] and r["score"]["official_binary_correct"] for r in rows)
        losses = sum(any(baseline[r["sample_id"]]["score"]["official_binary_correct"] and not r["score"]["official_binary_correct"]
                         for r in candidates if r["sample_id"] == sample) for sample in {r["sample_id"] for r in candidates})
        observed = sum(any(u.get("matched_steps", 0) >= 2 for u in r.get("experience_execution", [])) for r in rows)
        state = "retain_dev_compatible" if len(rows) >= 2 and observed >= 1 and losses == 0 else "reject_observed_harm" if losses else "inconclusive"
        decisions.append({"knowledge_id": kid, "applicable_development_tasks": len(rows), "wrong_to_correct": gains,
            "correct_to_wrong": losses, "tasks_with_two_observed_method_steps": observed,
            "decision": state, "criteria_predeclared": True,
            "no_automatic_publication": True, "semantic_review": "pending"})
    payload = {"development_phase": phase, "decisions": decisions, "retained_ids": [d["knowledge_id"] for d in decisions if d["decision"] == "retain_dev_compatible"],
               "candidate_validation_runs": len(extra), "baseline_reused_for_extra_trials": True,
               "basic_pool_ids": [e["card"]["knowledge_id"] for e in formation["experiences"]],
               "rule": "at least two applicable dev tasks, at least one with two observed specific method steps, no paired losses; compatibility is not proven accuracy benefit",
               "independent_review": "pending", "publication": "pending_actual_user_action"}
    suffix = "-candidate" if extra else ""
    write_new(base(root) / f"{phase}{suffix}-selection.public.json", payload)
    if phase == "development-v2":
        active = base(root) / "development-selection.public.json"
        if active.exists() and extra:
            write_new(base(root) / "development-selection-before-candidates.public.json",
                      json.loads(active.read_text(encoding="utf-8")))
            active.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        else:
            write_new(active, payload)
    return payload


def final_group_task_ids(root):
    """Pre-test stratified resource schedule; evaluator labels never become task inputs."""
    from enterprise_agent.public_benchmark_data import load_evaluator_labels
    tasks = load_tasks(root, VERSION, "test")
    labels = load_evaluator_labels(root, VERSION, "test")
    by_label = {0: [], 1: []}
    for task in tasks:
        value = labels[task["sample_id"]]
        label = value["label"] if isinstance(value, dict) else value
        by_label[label].append(task["sample_id"])
    chosen = set(by_label[0][:FINAL_ABLATION_SIZE // 2] + by_label[1][:FINAL_ABLATION_SIZE // 2])
    all_ids = [t["sample_id"] for t in tasks]
    subset = [identifier for identifier in all_ids if identifier in chosen]
    if len(subset) != FINAL_ABLATION_SIZE:
        raise ValueError("Fixed balanced final ablation size unavailable")
    return {g: list(all_ids if g in {"G0", "G1", "G2"} else subset) for g in GROUPS}


def approve_experiences(root, knowledge_ids, *, reviewer_display, reason, authorization_basis, human_confirmed):
    """Trusted human action only. Neither the Agent nor a model calls this endpoint."""
    from enterprise_agent.knowledge_store import KnowledgeStore
    from enterprise_agent.knowledge_validation import KnowledgeValidator
    if human_confirmed is not True or not reviewer_display.strip() or len(reason.strip()) < 10 or not authorization_basis.strip():
        raise ValueError("A real specific human review and authorization record are required")
    root = Path(root)
    directory = base(root)
    if (directory / "approval.public.json").exists():
        raise FileExistsError("Preserve prior review; use a new explicit review version")
    formation = json.loads((formation_registry(root) / "experiences.public.json").read_text(encoding="utf-8"))
    decisions = json.loads((directory / "development-selection.public.json").read_text(encoding="utf-8"))
    by_id = {e["card"]["knowledge_id"]: e for e in formation["experiences"]}
    if not knowledge_ids or len(set(knowledge_ids)) != len(knowledge_ids) or set(knowledge_ids) - set(by_id):
        raise ValueError("Approval must identify actual generated and development-checked drafts")
    runtime = root / "runtime/public_benchmark/ev-v1/formation"
    store = KnowledgeStore(root, db_path=runtime / "knowledge.sqlite3", origin_runtime_dir=runtime)
    store.validator = KnowledgeValidator(root, origin_runtime_dir=runtime, public_catalog=PublicBenchmarkCatalog(root, VERSION))
    approved = []
    for kid in knowledge_ids:
        exp = by_id[kid]
        proof = json.loads(Path(exp["actual_generation_record"]).read_text(encoding="utf-8"))
        if proof["mode"] != "actual_model_generated" or not proof["program_validation"].get("valid"):
            raise ValueError("Actual label-free model generation proof required")
        for prefix in ("raw_generation", "structured_generation"):
            if digest(proof[prefix + "_path"]) != proof[prefix + "_sha256"]:
                raise ValueError("Actual generation record changed")
        card = store.get_card(kid, "local_reviewer")
        validation = {"review_mode": "human_review", "source_checks": [
            {"evidence_id": e["evidence_id"], "quote": e["quote"],
             "assessment": "Exact current registered original header; illustrates origin, not task effect proof"}
            for e in card["supporting_evidence"]],
            "semantic_review": {"decision": "supports", "rationale": reason},
            "record_ids": [], "note": "Actual course reviewer; independent expert and future semantic adoption remain pending"}
        reviewed = store.review(kid, "approve", "local_reviewer", reason, card["version"], validation=validation)
        approved.append({**exp, "card": reviewed, "actual_human_approval": True})
    snapshot = directory / "approved-knowledge-freeze.sqlite3"
    snapshot_database(store.db_path, snapshot)
    receipt = {"actual_user_authorization": authorization_basis, "reviewer_display": reviewer_display,
        "reason": reason, "approved_ids": list(knowledge_ids), "experiences": approved,
        "retained_ids": [kid for kid in decisions["retained_ids"] if kid in knowledge_ids],
        "knowledge_snapshot_path": str(snapshot.resolve()), "knowledge_snapshot_sha256": digest(snapshot),
        "independent_expert_review": "not_completed", "created_at": utc(),
        "histories": {kid: store.history(kid, "local_reviewer") for kid in knowledge_ids}}
    write_new(directory / "approval.public.json", receipt)
    return receipt


def _validate_approved_snapshot(root, approval):
    """Read-only binding of a trusted review receipt to actual published revisions."""
    ids = approval.get("approved_ids", [])
    entries = approval.get("experiences", [])
    if not ids or len(set(ids)) != len(ids) or set(approval.get("retained_ids", [])) - set(ids):
        raise ValueError("Invalid approved card IDs or retained subset")
    if {e.get("card", {}).get("knowledge_id") for e in entries} != set(ids):
        raise ValueError("Approval receipt does not identify actual approved cards")
    snapshot = Path(approval["knowledge_snapshot_path"]).resolve()
    if not snapshot.is_relative_to(base(root).resolve()) or not snapshot.is_file():
        raise ValueError("Approved snapshot must stay in this experiment")
    if digest(snapshot) != approval["knowledge_snapshot_sha256"]:
        raise ValueError("Approved snapshot changed")
    with sqlite3.connect(snapshot.as_uri() + "?mode=ro", uri=True) as db:
        for entry in entries:
            claimed = entry["card"]
            row = db.execute("SELECT r.payload,r.payload_sha256 FROM knowledge_cards c JOIN "
                "knowledge_revisions r ON r.knowledge_id=c.knowledge_id AND r.version=c.current_version "
                "WHERE c.knowledge_id=? AND c.current_status='published' AND r.status='published'",
                (claimed["knowledge_id"],)).fetchone()
            if not row or hashlib.sha256(row[0].encode()).hexdigest() != row[1]:
                raise ValueError("Approved published card absent or corrupt in snapshot")
            actual = json.loads(row[0])
            if actual != claimed or not entry.get("actual_human_approval"):
                raise ValueError("Review receipt and actual card revision differ")
            validation = actual.get("validation", {})
            if (not actual.get("reviewer") or not actual.get("reviewed_at") or not actual.get("review_reason")
                    or not validation.get("executed") or validation.get("review_mode") != "human_review"
                    or validation.get("human_review_status") != "reviewer_recorded"
                    or validation.get("semantic_review", {}).get("decision") != "supports"
                    or not validation.get("source_hashes_checked")
                    or not validation.get("source_checks")
                    or not all(c.get("quote_matches_original") for c in validation.get("source_checks", []))):
                raise ValueError("Published card lacks recorded review and actual source checks")
            event = db.execute("SELECT payload,payload_sha256 FROM knowledge_events WHERE knowledge_id=? "
                "AND version=? AND action='approve' AND actor_id=?",
                (actual["knowledge_id"], actual["version"], actual["reviewer"])).fetchone()
            if not event or hashlib.sha256(event[0].encode()).hexdigest() != event[1]:
                raise ValueError("Actual approval audit event missing or corrupt")
            proof_path = Path(entry["actual_generation_record"])
            proof = json.loads(proof_path.read_text(encoding="utf-8"))
            if proof.get("mode") != "actual_model_generated" or not proof.get("program_validation", {}).get("valid"):
                raise ValueError("Published experience has no actual generation proof")
            for prefix in ("raw_generation", "structured_generation"):
                if digest(proof[prefix + "_path"]) != proof[prefix + "_sha256"]:
                    raise ValueError("Actual generation proof changed")
                generation = json.loads(Path(proof[prefix + "_path"]).read_text(encoding="utf-8"))
                if generation.get("mode") != "live_auxiliary_model" or generation.get("status") != "completed":
                    raise ValueError("Experience generation was not an actual completed model request")
                if prefix == "raw_generation" and generation.get("content") != entry["reflection"]["raw_reflection"]:
                    raise ValueError("Stored raw reflection differs from actual model output")
    return True


def freeze_experiment(root):
    root = Path(root)
    directory = base(root)
    approval_path = directory / "approval.public.json"
    if not approval_path.exists():
        raise ValueError("Formal experience experiment requires actual human approval; pending is not passed")
    approval = json.loads(approval_path.read_text(encoding="utf-8"))
    if not approval.get("actual_user_authorization") or not approval.get("approved_ids"):
        raise ValueError("Missing specific actual authorization")
    _validate_approved_snapshot(root, approval)
    tasks = load_tasks(root, VERSION, "test")
    if len(tasks) != 50:
        raise ValueError("All fifty pre-registered tasks required")
    data = root / "data/public_benchmark/ev-v1"
    files = list((root / "src/enterprise_agent").glob("*.py"))
    files += list((root / "prompts").glob("*.txt"))
    files += list(data.glob("corpus/tables/*.json")) + list(data.glob("tasks/*.jsonl")) + list(data.glob("evaluator/*.jsonl"))
    files += [data / "manifest.json", directory / "data-selection.public.json", formation_registry(root) / "experiences.public.json",
              directory / "development-selection.public.json", approval_path, Path(approval["knowledge_snapshot_path"]),
              root / "SPEC-experience-ev1.md", root / "app.py", root / "scripts/run_experience_experiment.py"]
    files += list(directory.glob("formation-registry*.public.json"))
    files += list(directory.glob("final-schedule*.public.json"))
    files += list(directory.glob("candidate-validation*.public.json"))
    files += list(directory.glob("candidate-validation-*/records/*.json"))
    files += list(formation_registry(root).glob("proposal-*.public.json"))
    for entry in approval["experiences"]:
        proof = json.loads(Path(entry["actual_generation_record"]).read_text(encoding="utf-8"))
        files += [Path(proof["raw_generation_path"]), Path(proof["structured_generation_path"])]
    files += [p for p in (root / "config").glob("*.json") if p.name != "model.json"]
    manifest = {"schema_version": "experience-freeze-v1", "created_at": utc(), "groups": list(GROUPS),
        "group_task_ids": final_group_task_ids(root), "experience_encoding": EXPERIENCE_ENCODING,
        "final_ablation_size": FINAL_ABLATION_SIZE,
        "task_ids": [t["sample_id"] for t in tasks], "profile": PROFILE, "per_run": PER_RUN,
        "model": ensure_configured_environment(root).public_dict(), "budget_limits": LIMITS,
        "scorer_version": SCORER_VERSION, "approved_ids": approval["approved_ids"], "retained_ids": approval["retained_ids"],
        "artifacts": [{"path": str(p.resolve()), "sha256": digest(p)} for p in sorted(set(files))],
        "boundary": "Restricted balanced complete small-table subset; single repeated-session round, no final feedback edits"}
    manifest["freeze_id"] = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    write_new(directory / "freeze.public.json", manifest)
    return manifest


def verify_freeze(root):
    root = Path(root)
    frozen = json.loads((base(root) / "freeze.public.json").read_text(encoding="utf-8"))
    content = {k: v for k, v in frozen.items() if k != "freeze_id"}
    if hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest() != frozen["freeze_id"]:
        raise ValueError("Freeze manifest changed")
    if frozen["model"] != ensure_configured_environment(root).public_dict() or frozen["per_run"] != PER_RUN or frozen["profile"] != PROFILE:
        raise ValueError("Frozen common model/configuration changed")
    if (frozen["budget_limits"] != LIMITS or frozen["scorer_version"] != SCORER_VERSION
            or frozen["groups"] != list(GROUPS)
            or frozen["task_ids"] != [t["sample_id"] for t in load_tasks(root, VERSION, "test")]):
        raise ValueError("Frozen budget/scorer/groups/task IDs changed")
    if (frozen.get("experience_encoding") != EXPERIENCE_ENCODING or frozen.get("final_ablation_size") != FINAL_ABLATION_SIZE
            or frozen.get("group_task_ids") != final_group_task_ids(root)):
        raise ValueError("Frozen experience encoding or group schedule changed")
    for row in frozen["artifacts"]:
        if digest(row["path"]) != row["sha256"]:
            raise ValueError("Frozen artifact changed: " + row["path"])
    return frozen
