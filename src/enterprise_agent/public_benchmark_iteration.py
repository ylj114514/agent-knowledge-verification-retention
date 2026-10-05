"""Public-data development iterations; separate from the exhausted pb-v1 phase.

Gold labels are loaded only inside the evaluator after the public task/freeze checks.
Controlled runners are engineering contract tests, never online benchmark results.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from enterprise_agent.config import load_config, missing_configuration
from enterprise_agent.public_benchmark_data import load_tasks
from enterprise_agent.public_benchmark_experiment import (
    SCORER_VERSION, digest, paired_transitions, score_prediction, summarize_records,
)
from enterprise_agent.research_experiment import snapshot_database, write_new

LIMITS = {"agent_runs": 48, "model_calls": 240, "tokens": 1200000}
BUDGET_PRESETS = {"base": LIMITS,
                  "dev_extension_8": {"agent_runs": 8, "model_calls": 40, "tokens": 200000}}
PER_RUN = {"max_model_calls": 5, "max_tool_calls": 18, "max_total_tokens": 25000,
           "max_output_tokens": 900, "timeout_seconds": 120, "request_timeout_seconds": 30}
GROUPS = {"V": ("V", "autonomous"), "K_A": ("K", "autonomous"),
          "K_P": ("K", "program_prefetch")}
PUBLIC_FIELDS = {"sample_id", "statement", "table_id", "split", "official_split",
                 "source_annotation_path", "statement_index", "language"}


def _name(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", value):
        raise ValueError("A safe independent version/round name is required")
    return value


def _base(root, version):
    return Path(root) / "artifacts/public_benchmark" / _name(version)


@dataclass(frozen=True)
class IterationProfile:
    context_mode: str = "full"
    tool_contract: str = "v1"
    progress_feedback: bool = False
    finalize_last_call: bool = False
    finalize_after_calls: int = 0

    def __post_init__(self):
        if self.context_mode not in {"full", "compact_v1", "compact_v2"} or self.tool_contract not in {"v1", "v2"}:
            raise ValueError("Unknown context or tool profile")
        if type(self.progress_feedback) is not bool or type(self.finalize_last_call) is not bool:
            raise ValueError("Progress/finalization flags must be boolean")
        if (type(self.finalize_after_calls) is not int or not 0 <= self.finalize_after_calls <= 4
                or (self.finalize_after_calls and not self.finalize_last_call)):
            raise ValueError("Invalid early finalization policy")

    def public_dict(self):
        return {"profile_version": "public-iteration-profile-v2", **asdict(self)}


class IterationBudgetLedger:
    """Persist immutable phase limits; admission reserves failed runs as well."""

    def __init__(self, path, allocation="base"):
        if allocation not in BUDGET_PRESETS:
            raise ValueError("Only fixed base or dev_extension_8 budget allocations are allowed")
        self.allocation = allocation
        self.limits = dict(BUDGET_PRESETS[allocation])
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path) as db:
            db.execute("CREATE TABLE IF NOT EXISTS phase "
                       "(id INTEGER PRIMARY KEY CHECK(id=1), limits TEXT NOT NULL)")
            encoded = json.dumps(self.limits, sort_keys=True)
            db.execute("INSERT OR IGNORE INTO phase VALUES (1,?)", (encoded,))
            if db.execute("SELECT limits FROM phase WHERE id=1").fetchone()[0] != encoded:
                raise ValueError("Existing phase budget differs; create an independent approved phase")
            db.execute("CREATE TABLE IF NOT EXISTS allocation "
                       "(id INTEGER PRIMARY KEY CHECK(id=1), preset TEXT NOT NULL)")
            db.execute("INSERT OR IGNORE INTO allocation VALUES (1,?)", (allocation,))
            if db.execute("SELECT preset FROM allocation WHERE id=1").fetchone()[0] != allocation:
                raise ValueError("Existing budget allocation metadata differs")
            db.execute("CREATE TABLE IF NOT EXISTS reservations "
                       "(run_id TEXT PRIMARY KEY,calls INTEGER,tokens INTEGER,"
                       "actual_calls INTEGER,actual_tokens INTEGER,status TEXT)")

    def reserve(self, run_id):
        with sqlite3.connect(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            runs, calls, tokens = db.execute("SELECT count(*),coalesce(sum(calls),0),"
                                            "coalesce(sum(tokens),0) FROM reservations").fetchone()
            if (runs + 1 > self.limits["agent_runs"] or calls + 5 > self.limits["model_calls"]
                    or tokens + 25000 > self.limits["tokens"]):
                return False
            db.execute("INSERT INTO reservations VALUES (?,?,?,NULL,NULL,'reserved')",
                       (run_id, 5, 25000))
        return True

    def finish(self, run_id, calls, tokens, status):
        if any(type(value) is not int or value < 0 for value in (calls, tokens)):
            raise ValueError("Observed usage must be nonnegative integers")
        with sqlite3.connect(self.path) as db:
            row = db.execute("SELECT calls,tokens,status FROM reservations WHERE run_id=?",
                             (run_id,)).fetchone()
            if row is None or row[2] != "reserved" or calls > row[0] or tokens > row[1]:
                raise ValueError("Unknown, completed or exceeded reservation")
            db.execute("UPDATE reservations SET actual_calls=?,actual_tokens=?,status=? WHERE run_id=?",
                       (calls, tokens, status, run_id))

    def summary(self):
        with sqlite3.connect(self.path) as db:
            values = db.execute("SELECT count(*),coalesce(sum(calls),0),coalesce(sum(tokens),0),"
                                "coalesce(sum(actual_calls),0),coalesce(sum(actual_tokens),0) "
                                "FROM reservations").fetchone()
        return {"allocation": self.allocation, "limits": self.limits,
                "reserved": dict(zip(self.limits, values[:3], strict=True)),
                "observed_or_conservatively_charged": {"model_calls": values[3], "tokens": values[4]},
                "retry_policy": "No release; failed or unknown runs remain charged"}


def prepare_selection(root, version="pb-v2", previous_version="pb-v1"):
    """Pre-register public identities without reading any official label."""
    root = Path(root)
    current = {split: load_tasks(root, version, split) for split in ("train", "dev", "test")}
    previous = {split: load_tasks(root, previous_version, split) for split in ("train", "dev", "test")}
    if {split: len(rows) for split, rows in current.items()} != {"train": 2, "dev": 8, "test": 10}:
        raise ValueError("pb-v2 pre-registration requires fixed counts 2/8/10")
    if {split: len(rows) for split, rows in previous.items()} != {"train": 2, "dev": 4, "test": 2}:
        raise ValueError("Previous official subset does not match preserved 2/4/2 baseline")
    old_tables = {split: {row["table_id"] for row in rows} for split, rows in previous.items()}
    for split in current:
        old = {row["sample_id"]: row for row in previous[split]}
        new = {row["sample_id"]: row for row in current[split]}
        if not set(old).issubset(new):
            raise ValueError("Pinned prefix samples changed unexpectedly")
        for identifier in old:
            if any(old[identifier][key] != new[identifier][key]
                   for key in ("table_id", "statement", "source_annotation_path", "statement_index")):
                raise ValueError("Original historical statement changed")
    subsets = {"old_dev": [r["sample_id"] for r in current["dev"] if r["table_id"] in old_tables["dev"]],
               "new_dev": [r["sample_id"] for r in current["dev"] if r["table_id"] not in old_tables["dev"]],
               "all_dev": [r["sample_id"] for r in current["dev"]],
               "new_test": [r["sample_id"] for r in current["test"] if r["table_id"] not in old_tables["test"]]}
    record = {"schema_version": "public-selection-v2", "dataset_version": version,
              "previous_dataset_version": previous_version, "created_at": datetime.now(timezone.utc).isoformat(),
              "subsets": subsets, "historical_test_excluded": [r["sample_id"] for r in previous["test"]],
              "historical_test_tables_excluded": sorted(old_tables["test"]),
              "official_test_boundary": "Eight untouched official test statements, one per new table",
              "selection_uses_labels": False, "labels_read": False,
              "old_dev_boundary": "Historical regression, not unseen development evidence",
              "new_dev_boundary": "New official validation tables; may be used for configuration selection",
              "manifest_sha256": digest(root / "data/public_benchmark" / version / "manifest.json")}
    write_new(_base(root, version) / "selection.public.json", record)
    return record


def selected_tasks(root, version, split, subset):
    record = json.loads((_base(root, version) / "selection.public.json").read_text(encoding="utf-8"))
    if record["dataset_version"] != version or record["manifest_sha256"] != digest(
            Path(root) / "data/public_benchmark" / version / "manifest.json"):
        raise ValueError("Selection manifest changed")
    if subset not in ({"old_dev", "new_dev", "all_dev"} if split == "dev" else {"new_test"}):
        raise ValueError("Subset does not match split or includes already-used test data")
    tasks = {row["sample_id"]: row for row in load_tasks(root, version, split)}
    return [tasks[identifier] for identifier in record["subsets"][subset]]


def freeze_iteration(root, version, snapshot, groups, profile, *, contracts, config=None):
    root, snapshot = Path(root), Path(snapshot).resolve()
    groups = sorted(set(groups))
    if not groups or any(group not in GROUPS for group in groups):
        raise ValueError("Invalid frozen groups")
    tasks = selected_tasks(root, version, "test", "new_test")
    base, data = _base(root, version), root / "data/public_benchmark" / version
    files = sorted((root / "src/enterprise_agent").glob("*.py"))
    files += sorted((root / "prompts").glob("system_public*.txt"))
    files += [path for path in (root / "app.py", root / "scripts/run_public_iteration.py",
                               root / "scripts/collect_public_benchmark.py") if path.is_file()]
    files += sorted(data.glob("corpus/tables/*.json")) + sorted(data.glob("tasks/*.jsonl"))
    files += sorted(data.glob("evaluator/*.jsonl"))
    files += [data / "manifest.json", base / "selection.public.json", snapshot, Path(contracts).resolve()]
    files += [p for p in (root / "config/knowledge_policy.example.json",
                          root / "config/knowledge_policy.json") if p.exists()]
    settings = load_config(config, root).model_copy(update={k: v for k, v in PER_RUN.items()
                                                         if k != "max_total_tokens"})
    manifest = {"schema_version": "public-iteration-freeze-v1", "dataset_version": version,
                "created_at": datetime.now(timezone.utc).isoformat(), "groups": groups,
                "test_sample_ids": [row["sample_id"] for row in tasks], "subset": "new_test",
                "profile": profile.public_dict(), "per_run": PER_RUN, "model": settings.public_dict(),
                "test_budget_allocation": "base", "test_budget_limits": LIMITS,
                "knowledge_snapshot_sha256": digest(snapshot), "contracts_sha256": digest(contracts),
                "scorer_version": SCORER_VERSION,
                "retrieval": {"mode": "english_bm25", "top_k": 5, "k1": 1.5, "b": .75},
                "source_modules": [str(path.resolve()) for path in sorted(
                    (root / "src/enterprise_agent").glob("*.py"))],
                "artifacts": [{"path": str(path.resolve()), "sha256": digest(path)} for path in files],
                "boundary": "Public fixed small-table subset; no knowledge/config edits during test"}
    manifest["freeze_id"] = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    write_new(base / "freeze.public.json", manifest)
    return manifest


def check_iteration_freeze(root, version, snapshot, groups, profile, *, contracts, config=None):
    manifest = json.loads((_base(root, version) / "freeze.public.json").read_text(encoding="utf-8"))
    content = {key: value for key, value in manifest.items() if key != "freeze_id"}
    if hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest() != manifest.get("freeze_id"):
        raise ValueError("Frozen manifest integrity mismatch")
    settings = load_config(config, root).model_copy(update={k: v for k, v in PER_RUN.items()
                                                         if k != "max_total_tokens"})
    actual = {"dataset_version": version, "groups": sorted(set(groups)), "profile": profile.public_dict(),
              "per_run": PER_RUN, "model": settings.public_dict(), "scorer_version": SCORER_VERSION,
              "test_budget_allocation": "base", "test_budget_limits": LIMITS,
              "knowledge_snapshot_sha256": digest(snapshot), "contracts_sha256": digest(contracts),
              "test_sample_ids": [row["sample_id"] for row in selected_tasks(root, version, "test", "new_test")]}
    actual["source_modules"] = [str(path.resolve()) for path in sorted(
        (Path(root) / "src/enterprise_agent").glob("*.py"))]
    if any(manifest.get(key) != value for key, value in actual.items()):
        raise ValueError("Actual model/profile/snapshot/test identities differ from freeze")
    for row in manifest["artifacts"]:
        if digest(row["path"]) != row["sha256"]:
            raise ValueError("Frozen artifact changed: " + row["path"])
    return manifest


def run_iteration_round(root, version, round_id, split, subset, groups, snapshot, profile,
                        *, contracts_path, config=None, runner=None, max_samples=None,
                        major_change="specified_in_round_configuration", budget_allocation="base"):
    """Pair original public tasks; labels never enter task inputs or evidence tools."""
    from enterprise_agent.agent import run_agent
    from enterprise_agent.audit import AuditStore
    from enterprise_agent.knowledge_usage_v3 import summarize_delivery
    from enterprise_agent.public_benchmark_data import load_evaluator_labels

    root, snapshot = Path(root), Path(snapshot).resolve()
    round_id = _name(round_id)
    if (split not in {"dev", "test"} or not groups or len(set(groups)) != len(groups)
            or any(group not in GROUPS for group in groups)):
        raise ValueError("Invalid group/split or duplicate groups")
    if budget_allocation not in BUDGET_PRESETS:
        raise ValueError("Unknown fixed budget allocation")
    if split == "test" and budget_allocation != "base":
        raise ValueError("Final test is restricted to the original base budget")
    if max_samples is not None and (type(max_samples) is not int or max_samples < 1):
        raise ValueError("A positive fixed development prefix length is required")
    if split == "test" and max_samples is not None:
        raise ValueError("Final test must use all eight pre-registered untouched test samples")
    settings = load_config(config, root)
    bounded = settings.model_copy(update={k: v for k, v in PER_RUN.items() if k != "max_total_tokens"})
    frozen = None
    if split == "test":
        frozen = check_iteration_freeze(root, version, snapshot, groups, profile,
                                        contracts=contracts_path, config=config)
    tasks = selected_tasks(root, version, split, subset)
    if max_samples is not None:
        tasks = tasks[:max_samples]
    contracts = json.loads(Path(contracts_path).read_text(encoding="utf-8"))
    available = runner is not None or not missing_configuration(settings)
    # Evaluator-only loading takes place after the exact frozen test check.
    labels = load_evaluator_labels(root, version, split) if available else {}
    out = _base(root, version) / round_id
    out.mkdir(parents=True, exist_ok=False)
    frozen_copy = out / "initial-knowledge.sqlite3"
    snapshot_database(snapshot, frozen_copy)
    execution_mode = "contract_test" if runner else "live_agent"
    ledger_name = "budget.sqlite3" if budget_allocation == "base" else "budget-extension8.sqlite3"
    if runner:
        ledger_name = "contract-" + ledger_name
    ledger = IterationBudgetLedger(root / "runtime/public_benchmark" / version / ledger_name,
                                   budget_allocation)
    configuration = {"schema_version": "public-iteration-round-v1", "version": version,
        "round_id": round_id, "split": split, "subset": subset, "groups": groups,
        "profile": profile.public_dict(), "per_run": PER_RUN, "model": bounded.public_dict(),
        "budget_allocation": budget_allocation, "budget_limits": dict(BUDGET_PRESETS[budget_allocation]),
        "task_ids": [task["sample_id"] for task in tasks], "execution_mode": execution_mode,
        "knowledge_snapshot_sha256": digest(frozen_copy), "contracts_sha256": digest(contracts_path),
        "freeze_id": frozen["freeze_id"] if frozen else None, "major_change": major_change,
        "labels_boundary": "Official labels read only by evaluator; never in Agent/tool inputs",
        "task_order": "Fixed public subset order; group order alternates by task position",
        "retrieval": {"mode": "english_bm25", "top_k": 5, "k1": 1.5, "b": .75},
        "research_boundary": "Historical old_dev is regression; new_dev tunes; new_test remains frozen"}
    data = root / "data/public_benchmark" / version
    provenance = sorted((root / "src/enterprise_agent").glob("*.py"))
    provenance += sorted((root / "prompts").glob("system_public*.txt"))
    provenance += [data / "manifest.json", data / "tasks" / f"{split}.jsonl",
                   _base(root, version) / "selection.public.json", Path(contracts_path).resolve()]
    provenance += sorted(data.glob("corpus/tables/*.json"))
    configuration["input_hashes"] = [{"path": str(path.resolve()), "sha256": digest(path)}
                                     for path in provenance]
    write_new(out / "configuration.public.json", configuration)
    records = []
    for position, task in enumerate(tasks):
        order = list(groups) if position % 2 == 0 else list(reversed(groups))
        for group in order:
            variant, knowledge_mode = GROUPS[group]
            unique = f"{round_id}-{position}-{group}"
            runtime = root / "runtime/public_benchmark" / version / unique
            runtime.mkdir(parents=True, exist_ok=False)
            snapshot_database(frozen_copy, runtime / "knowledge.sqlite3")
            model_task = {key: value for key, value in task.items() if key in PUBLIC_FIELDS}
            session_id, started, events = "public_session_" + uuid4().hex, time.monotonic(), []
            if not available:
                result = {"status": "not_run", "mode": "not_run", "model_calls": 0,
                          "tool_calls": 0, "report": None, "reason": "configured_environment_unavailable"}
            elif not ledger.reserve(unique):
                result = {"status": "not_run", "mode": "not_run", "model_calls": 0,
                          "tool_calls": 0, "report": None, "reason": "phase_budget_exhausted"}
            else:
                options = {"prompt_profile": "public_benchmark_v1", "runtime_dir": runtime,
                           "readonly_knowledge": True, "knowledge_db_path": runtime / "knowledge.sqlite3",
                           "max_total_tokens": 25000, "benchmark_version": version,
                           "benchmark_task": model_task, "knowledge_mode": knowledge_mode, **asdict(profile)}
                try:
                    result = (runner or run_agent)("Verify the original statement against its specified table.",
                        [task["table_id"]], config=bounded, session_id=session_id, root=root,
                        variant=variant, claims=None, experiment_options=options)
                    if runner:
                        result["mode"] = "contract_test"
                    elif result.get("iteration_profile") != profile.public_dict():
                        raise RuntimeError("Actual Agent iteration profile differs from recorded profile")
                    if result.get("task_id"):
                        events = AuditStore(runtime / "audit.sqlite3").events(result["task_id"])
                except Exception as exc:
                    result = {"status": "execution_error", "mode": execution_mode, "model_calls": 5,
                        "tool_calls": 0, "report": None, "error": {"exception_type": type(exc).__name__},
                        "budget_accounting": "Full reservation charged; raw exception suppressed"}
                usage = result.get("token_usage") or {}
                tokens = usage.get("total_tokens", 0) if usage and not usage.get("unreported_calls") else 25000
                ledger.finish(unique, result.get("model_calls", 0), tokens, result["status"])
            result.setdefault("elapsed_seconds", round(time.monotonic() - started, 6))
            label = labels.get(task["sample_id"])
            label = label["label"] if isinstance(label, dict) else label
            score = score_prediction(result, label, events) if label is not None else {
                "scorer_version": SCORER_VERSION, "official_binary_correct": False,
                "official_denominator": 1, "prediction_coverage": 0, "actual_live_execution": False,
                "status": "not_run", "original_label": None, "score_status": "not_scored_no_execution"}
            supplied = result.get("knowledge") or {}
            knowledge = summarize_delivery(events, contracts=contracts,
                task_context={"doc_ids": [task["table_id"]], "task_types": ["tabfact_verification"]}) \
                if variant == "K" and result["status"] != "not_run" else {}
            row = {"sample_id": task["sample_id"], "group": group, "split": split,
                   "session_id": session_id, "public_task": model_task, "profile": profile.public_dict(),
                   "result": result, "score": score, "knowledge_usage_v3": knowledge,
                   "runtime_knowledge_observation": supplied, "actual_events": events,
                   "initial_knowledge_sha256": digest(frozen_copy)}
            write_new(out / "records" / f"{position}-{group}.json", row)
            records.append(row)
    summary = {"configuration": configuration, "by_group": summarize_records(records),
               "budget": ledger.summary(), "records": records, "monetary_cost": None,
               "effect_claim": "Only observed paired outcomes; no guaranteed improvement or causal adoption",
               "limitations": ["Restricted original small-table subset, not full official leaderboard score",
                    "No official row-support annotations; semantic citations/adoption need separate review",
                    "Source updates, ACL and publication remain separate engineering acceptance checks"]}
    if len(groups) == 2:
        summary["paired"] = paired_transitions([r for r in records if r["group"] == groups[0]],
                                               [r for r in records if r["group"] == groups[1]])
    write_new(out / "summary.public.json", summary)
    return summary
