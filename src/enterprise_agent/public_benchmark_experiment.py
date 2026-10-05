"""Official-label scoring, bounded paired execution and immutable freeze records.

Only this evaluator imports labels. Generic Agent/tools receive public tasks only.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from enterprise_agent.config import load_config, missing_configuration
from enterprise_agent.research_experiment import snapshot_database, write_new

SCORER_VERSION = "tabfact-official-binary-adapter-v1"
GROUPS = {"V": ("V", "autonomous"), "K_A": ("K", "autonomous"),
          "K_P": ("K", "program_prefetch")}
PER_RUN_CALLS = 5
PER_RUN_TOKENS = 25000


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class PublicBudgetLedger:
    """Reserve a whole allowance before a run; failures never release it for retries."""
    def __init__(self, path, max_runs=16, max_calls=80, max_tokens=400000):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.limits = (max_runs, max_calls, max_tokens)
        with sqlite3.connect(self.path) as db:
            db.execute("CREATE TABLE IF NOT EXISTS reservations "
                       "(run_id TEXT PRIMARY KEY, calls INTEGER, tokens INTEGER, "
                       "actual_calls INTEGER, actual_tokens INTEGER, status TEXT)")

    def reserve(self, run_id, calls=PER_RUN_CALLS, tokens=PER_RUN_TOKENS):
        if type(calls) is not int or type(tokens) is not int or calls < 1 or tokens < 1:
            raise ValueError("Positive integer allowances required")
        with sqlite3.connect(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            n, c, t = db.execute("SELECT count(*),coalesce(sum(calls),0),"
                                "coalesce(sum(tokens),0) FROM reservations").fetchone()
            if any(a > b for a, b in zip((n + 1, c + calls, t + tokens), self.limits, strict=True)):
                return False
            db.execute("INSERT INTO reservations VALUES (?,?,?,?,?,?)",
                       (run_id, calls, tokens, None, None, "reserved"))
        return True

    def finish(self, run_id, calls, tokens, status):
        with sqlite3.connect(self.path) as db:
            row = db.execute("SELECT calls,tokens,status FROM reservations WHERE run_id=?",
                             (run_id,)).fetchone()
            if row is None or row[2] != "reserved":
                raise ValueError("Unknown or already finished reservation")
            if calls < 0 or tokens < 0 or calls > row[0] or tokens > row[1]:
                raise ValueError("Observed usage exceeded reserved budget")
            db.execute("UPDATE reservations SET actual_calls=?,actual_tokens=?,status=? WHERE run_id=?",
                       (calls, tokens, status, run_id))

    def summary(self):
        with sqlite3.connect(self.path) as db:
            n, c, t, ac, at = db.execute("SELECT count(*),coalesce(sum(calls),0),"
                "coalesce(sum(tokens),0),coalesce(sum(actual_calls),0),"
                "coalesce(sum(actual_tokens),0) FROM reservations").fetchone()
        return {"limits": dict(zip(("agent_runs", "model_calls", "tokens"), self.limits, strict=True)),
                "reserved": {"agent_runs": n, "model_calls": c, "tokens": t},
                "observed_or_conservatively_charged": {"model_calls": ac, "tokens": at},
                "retry_policy": "No release/retry after admission; new runs consume remaining budget"}


def score_prediction(result, label, events=()):
    """TabFact: 1=entailed, 0=refuted. Unanswered/failed predictions count wrong."""
    if type(label) is not int or label not in (0, 1):
        raise ValueError("Official binary label required")
    report = result.get("report") or {}
    prediction = report.get("prediction")
    predicted = {"entailed": 1, "refuted": 0}.get(prediction)
    executed = result.get("mode") == "live_agent" and result.get("model_calls", 0) > 0
    complete = result.get("status") == "completed"
    valid = predicted is not None and complete
    reads = set()
    for row in events:
        value = row.get("result")
        if isinstance(value, dict) and value.get("ok") is True and row.get("name") in {"read_evidence", "read_table"}:
            reads.update(value.get("evidence_ids", []))
            if value.get("evidence_id"):
                reads.add(value["evidence_id"])
    cited = report.get("evidence_ids", [])
    return {"scorer_version": SCORER_VERSION, "official_binary_correct": bool(valid and predicted == label),
            "official_denominator": 1, "original_label": label, "predicted_label": predicted,
            "prediction_coverage": int(valid), "actual_live_execution": executed,
            "status": result.get("status", "not_run"), "abstained": prediction == "insufficient_evidence",
            "citation_provenance_observed": bool(cited) and set(cited).issubset(reads),
            "citation_semantic_support": "not_scored_requires_independent_review",
            "unit_period_metric": "not_universally_applicable_to_generic_TabFact",
            "evidence_recall": "not_scored_no_official_row_support_labels",
            "boundary": "Official binary accuracy only; source grounding and semantic citation are separate"}


def paired_transitions(baseline, candidate):
    """No denominator cherry-picking; use exactly the same sample IDs."""
    a, b = {r["sample_id"]: r for r in baseline}, {r["sample_id"]: r for r in candidate}
    if set(a) != set(b):
        raise ValueError("Paired comparison needs identical sample IDs")
    rows = []
    for identifier in a:
        x = bool(a[identifier]["score"]["official_binary_correct"])
        y = bool(b[identifier]["score"]["official_binary_correct"])
        transition = {(False, True): "wrong_to_correct", (True, False): "correct_to_wrong",
                      (True, True): "both_correct", (False, False): "both_wrong"}[(x, y)]
        rows.append({"sample_id": identifier, "transition": transition,
                     "baseline_status": a[identifier]["result"].get("status"),
                     "candidate_status": b[identifier]["result"].get("status")})
    return {"denominator": len(rows), "counts": dict(Counter(r["transition"] for r in rows)),
            "records": rows, "causal_effect": "not_established_small_exploratory_sample"}


def summarize_records(records):
    by_group = {}
    for group in sorted({r["group"] for r in records}):
        rows = [r for r in records if r["group"] == group]
        n = len(rows)
        correct = sum(r["score"]["official_binary_correct"] for r in rows)
        covered = sum(r["score"]["prediction_coverage"] for r in rows)
        live = sum(r["score"]["actual_live_execution"] for r in rows)
        by_group[group] = {"correct": correct, "denominator": n, "accuracy": correct / n if n else None,
            "official_accuracy_reportable": correct / n if n and live else None,
            "prediction_coverage": covered, "unanswered_or_failed": n - covered,
            "not_run": sum(r["result"]["status"] == "not_run" for r in rows),
            "live_runs": live,
            "model_calls": sum(r["result"].get("model_calls", 0) for r in rows),
            "tool_calls": sum(r["result"].get("tool_calls", 0) for r in rows),
            "elapsed_seconds": sum(r["result"].get("elapsed_seconds", 0) for r in rows),
            "reported_tokens": sum((r["result"].get("token_usage") or {}).get("total_tokens", 0) for r in rows),
            "knowledge_states": dict(Counter("not_run" if r["result"]["status"] == "not_run" else
                                             r.get("knowledge_usage_v3", {}).get("outcome", "not_enabled")
                                             for r in rows)),
            "citation_semantic_unscored": n, "monetary_cost": None}
    return by_group


def freeze_experiment(root, version, snapshot, mode, model_config=None):
    root = Path(root)
    if mode not in {"autonomous", "program_prefetch"}:
        raise ValueError("Unknown frozen knowledge mode")
    base = root / "artifacts/public_benchmark" / version
    files = sorted((root / "src/enterprise_agent").glob("*.py"))
    files += [root / "prompts/system_public_verification.txt",
              root / "prompts/system_public_knowledge_addendum.txt"]
    data = root / "data/public_benchmark" / version
    files += sorted(data.glob("corpus/tables/*.json")) + sorted(data.glob("tasks/*.jsonl"))
    files += [data / "manifest.json", Path(snapshot)]
    files += sorted(data.glob("evaluator/*.jsonl"))
    for policy in (root / "config/knowledge_policy.example.json", root / "config/knowledge_policy.json"):
        if policy.exists():
            files.append(policy)
    contracts = base / "training/contracts-reviewed-v1.json"
    if not contracts.exists():
        contracts = base / "training/contracts.json"
    if contracts.exists():
        files.append(contracts)
    manifest = {"schema_version": "public-freeze-v1", "dataset_version": version,
        "created_at": datetime.now(timezone.utc).isoformat(), "knowledge_mode": mode,
        "knowledge_snapshot_sha256": digest(snapshot),
        "knowledge_snapshot_path": str(Path(snapshot).resolve()),
        "scorer_version": SCORER_VERSION, "model": load_config(model_config, root).public_dict(),
        "per_run": {"max_model_calls": 5, "max_tool_calls": 18, "max_output_tokens": 900,
                    "max_total_tokens": 25000, "timeout_seconds": 120, "request_timeout_seconds": 30},
        "artifacts": [{"path": str(p.resolve()), "sha256": digest(p)} for p in files],
        "retrieval": {"mode": "english_bm25", "top_k": 5, "k1": 1.5, "b": 0.75,
                      "language": "original_English", "embedding": "not_used"},
        "test_boundary": "Official test split, fixed small-table subset; no tuning or publishing during test",
        "effect_claim": "None before test; small sample exploratory"}
    manifest["freeze_id"] = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    write_new(base / "freeze.public.json", manifest)
    return manifest


def check_freeze(root, version, mode, settings, snapshot=None):
    path = Path(root) / "artifacts/public_benchmark" / version / "freeze.public.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest["knowledge_mode"] != mode or manifest["model"] != settings.public_dict():
        raise ValueError("Test configuration differs from frozen model/policy")
    if manifest["scorer_version"] != SCORER_VERSION:
        raise ValueError("Scorer differs from freeze")
    if snapshot is None or digest(snapshot) != manifest["knowledge_snapshot_sha256"]:
        raise ValueError("Supplied knowledge snapshot differs from freeze")
    for row in manifest["artifacts"]:
        if digest(row["path"]) != row["sha256"]:
            raise ValueError("Frozen artifact changed: " + row["path"])
    return manifest


def run_public_round(root, version, round_id, split, groups, snapshot, *, config=None,
                     runner=None, contracts=None):
    """Fresh runtime/DB per task. Evaluator labels never enter execute arguments."""
    from enterprise_agent.agent import run_agent
    from enterprise_agent.audit import AuditStore
    from enterprise_agent.public_benchmark_data import load_evaluator_labels, load_tasks
    root = Path(root)
    if split not in {"dev", "test"} or not groups or any(g not in GROUPS for g in groups):
        raise ValueError("Invalid experiment group/split")
    if not round_id.replace("-", "").isalnum():
        raise ValueError("Invalid round name")
    mode = "program_prefetch" if "K_P" in groups else "autonomous"
    settings = load_config(config, root)
    if split == "test":
        check_freeze(root, version, mode, settings, snapshot)
    public_tasks = load_tasks(root, version, split)
    # Test label loading occurs only after checking the freeze and is evaluator-local.
    available = runner is not None or not missing_configuration(settings)
    labels = load_evaluator_labels(root, version, split) if available else {}
    out = root / "artifacts/public_benchmark" / version / round_id
    out.mkdir(parents=True, exist_ok=False)
    ledger = PublicBudgetLedger(root / "runtime/public_benchmark" / version / "budget.sqlite3")
    frozen_copy = out / "initial-knowledge.sqlite3"
    snapshot_database(snapshot, frozen_copy)
    bounded = settings.model_copy(update={"max_model_calls": 5, "max_tool_calls": 18,
        "max_output_tokens": 900, "timeout_seconds": 120, "request_timeout_seconds": 30})
    configuration = {"version": version, "round_id": round_id, "split": split, "groups": groups,
        "purpose": "public_official_test_subset" if split == "test" else "public_fixed_development_subset",
        "model": settings.public_dict(), "actual_model_budget": bounded.public_dict(),
        "knowledge_snapshot_sha256": digest(frozen_copy), "tasks": [t["sample_id"] for t in public_tasks],
        "labels_boundary": "Evaluator only; no answers/labels passed to Agent or tools",
        "memory_strategy": mode, "major_change": "knowledge_delivery_only",
        "repeats": 1, "retrieval": {"mode": "english_bm25", "top_k": 5, "k1": 1.5, "b": .75},
        "execution_mode": "contract_test" if runner else "live_agent"}
    write_new(out / "configuration.public.json", configuration)
    records = []
    for position, task in enumerate(public_tasks):
        # Predefined alternation avoids always making K the later request.
        order = list(groups) if position % 2 == 0 else list(reversed(groups))
        for group in order:
            variant, knowledge_mode = GROUPS[group]
            unique = f"{round_id}-{position}-{group}"
            runtime = root / "runtime/public_benchmark" / version / unique
            runtime.mkdir(parents=True, exist_ok=False)
            snapshot_database(frozen_copy, runtime / "knowledge.sqlite3")
            allowed = {"sample_id", "statement", "table_id", "split", "official_split",
                       "source_annotation_path", "statement_index", "language"}
            model_task = {k: v for k, v in task.items() if k in allowed}
            start = time.monotonic()
            events = []
            if runner is None and missing_configuration(settings):
                result = {"status": "not_run", "mode": "not_run", "model_calls": 0,
                          "tool_calls": 0, "report": None, "reason": "configured_environment_unavailable"}
            elif not ledger.reserve(unique):
                result = {"status": "not_run", "mode": "not_run", "model_calls": 0,
                          "tool_calls": 0, "report": None, "reason": "phase_budget_exhausted"}
            else:
                try:
                    result = (runner or run_agent)("Verify the original statement against its specified table.",
                        [task["table_id"]], config=bounded, session_id="public_session_" + uuid4().hex,
                        root=root, variant=variant, claims=None,
                        experiment_options={"prompt_profile": "public_benchmark_v1", "runtime_dir": runtime,
                            "readonly_knowledge": True, "knowledge_db_path": runtime / "knowledge.sqlite3",
                            "max_total_tokens": 25000, "benchmark_version": version,
                            "benchmark_task": model_task, "knowledge_mode": knowledge_mode})
                    if result.get("task_id"):
                        events = AuditStore(runtime / "audit.sqlite3").events(result["task_id"])
                except Exception as exc:
                    # Error category only: exception messages can contain request secrets.
                    result = {"status": "execution_error", "mode": "live_agent" if not runner else "contract_test",
                        "model_calls": 5, "tool_calls": 0, "report": None,
                        "error": {"exception_type": type(exc).__name__},
                        "budget_accounting": "full reservation charged because completion unknown"}
                usage = result.get("token_usage") or {}
                tokens = usage.get("total_tokens", 0) if usage and not usage.get("unreported_calls") else 25000
                ledger.finish(unique, result.get("model_calls", 0), tokens, result["status"])
            result.setdefault("elapsed_seconds", round(time.monotonic() - start, 6))
            label = labels.get(task["sample_id"])
            label = label["label"] if isinstance(label, dict) else label
            score = score_prediction(result, label, events) if label is not None else {
                "scorer_version": SCORER_VERSION, "official_binary_correct": False,
                "official_denominator": 1, "prediction_coverage": 0,
                "actual_live_execution": False, "status": "not_run", "original_label": None,
                "score_status": "not_scored_no_execution", "boundary": "No API run; gold labels not loaded"}
            supplied = result.get("knowledge") or {}
            knowledge = supplied if supplied.get("scorer_version") == "knowledge-delivery-v3" else supplied.get("usage_v3", {})
            # If graph supplied no detailed usage, infer only observable query/provision states.
            if variant == "K":
                from enterprise_agent.knowledge_usage_v3 import summarize_delivery
                knowledge = summarize_delivery(events, contracts=contracts or {},
                    task_context={"doc_ids": [task["table_id"]], "task_types": ["tabfact_verification"]})
            row = {"sample_id": task["sample_id"], "group": group, "split": split,
                   "public_task": model_task, "result": result, "score": score,
                   "knowledge_usage_v3": knowledge, "runtime_knowledge_observation": supplied,
                   "actual_events": events,
                   "initial_knowledge_sha256": digest(frozen_copy)}
            write_new(out / "records" / (str(position) + "-" + group + ".json"), row)
            records.append(row)
    summary = {"configuration": configuration, "by_group": summarize_records(records),
               "budget": ledger.summary(), "records": records,
               "effect_claim": "Not established; report observed fixed-subset paired outcomes only",
               "limitations": ["Small-table restricted, single-repeat exploratory sample",
                    "TabFact does not validate approval, permissions, source updates or evidence insufficiency",
                    "Official binary labels do not supply row-support annotations",
                    "Configured model identifier is not necessarily immutable provider backend revision"]}
    if len(groups) == 2:
        summary["paired"] = paired_transitions([r for r in records if r["group"] == groups[0]],
                                               [r for r in records if r["group"] == groups[1]])
    write_new(out / "summary.public.json", summary)
    return summary
