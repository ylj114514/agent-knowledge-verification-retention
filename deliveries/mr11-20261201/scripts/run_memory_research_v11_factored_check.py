"""Shared planning, independent source QAs and identical bounded revisions.

Historical development formation only: no benchmark labels, publication or Agent tasks.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import run_memory_research_v11_bounded_unknown as previous
from enterprise_agent import workflow_factored_check as core
from enterprise_agent.memory_research_v3_analysis import billing_cost
from enterprise_agent.paper_methods_runtime import PaperMethodsBudget
from enterprise_agent.paper_reproduction_model import file_hash, utc_now, write_new

VERSION = "20261201-factored-check-v1"
GROUPS = ("DRAFT", "BLIND")
LIMITS = {"agent_runs": 1, "model_requests": 330, "tokens": 6000000}
SEEDS_PLANNED = 5
UNKNOWNS_PLANNED = 35
SLOTS_PLANNED = 20
PRIMARY_REQUESTS_PLANNED = 165
MAX_OUTPUT_TOKENS = 3000
read = previous.read
runtime_base = previous.runtime_base
RETRY_ERRORS = previous.RETRY_ERRORS


def select_seeds(seeds):
    """Choose the first raw seed per source by frozen IDs, never by results."""
    selected = {}
    for seed in sorted(seeds, key=lambda s: (s["source_id"], s["seed_id"])):
        selected.setdefault(seed["source_id"], copy.deepcopy(seed))
    return list(selected.values())


def make_slots(seeds):
    rows = []
    for source_index, seed in enumerate(seeds):
        for repeat in (1, 2):
            order = GROUPS if (source_index + repeat) % 2 else tuple(reversed(GROUPS))
            for group in order:
                rows.append({"seed_id": seed["seed_id"], "source_id": seed["source_id"],
                             "repeat": repeat, "group": group,
                             "slot_id": f"{seed['seed_id']}-r{repeat}-{group}"})
    return rows


def plan_id(seed):
    return "plan-" + seed["seed_id"]


def qa_id(slot, index):
    return "qa-" + slot["slot_id"] + f"-q{index}"


def patch_id(slot):
    return slot["slot_id"] + "-patch"


def unknown_count(seed):
    return len(previous.parse_reference_draft(seed["seed_text"])["not_established"])


def validate_plan(seed, request):
    status = previous.request_status(request)
    if not request or request["status"] != "completed":
        return status, None
    try:
        questions = core.parse_plan(request["text"], unknown_count(seed))
        status["validation_status"] = "structure_valid_semantics_pending"
        return status, questions
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        status.update(validation_status="rejected", error_type=type(error).__name__)
        return status, None


def validate_answer(seed, question, request, verify_quote):
    status = previous.request_status(request)
    if not request or request["status"] != "completed":
        return status, None
    try:
        answer = core.bind_answer(request["text"], seed, question, verify_quote)
        status["validation_status"] = "source_bound_semantics_pending"
        return status, answer
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        status.update(validation_status="rejected", error_type=type(error).__name__)
        return status, None


def validate_patch(seed, slot, request, verify_quote):
    patch_slot = {**slot, "slot_id": patch_id(slot), "group": "PATCH"}
    return previous.validate_revision(seed, patch_slot, request, verify_quote)


def blocked_stage(reason):
    return {"request_id": None, "status": reason, "validation_status": "not_run", "error_type": None}


class Formation(previous.Formation):
    def __init__(self, root):
        super().__init__(root)
        self.out = self.root / "artifacts/memory_research/mr-v11" / VERSION
        self.runtime = self.root / "runtime/memory_research/mr-v11" / VERSION
        self.inputs = self.runtime / "formation-inputs.json"
        self.archive = self.runtime / "mr-v8/requests"
        self.ledger = self.runtime / "mr-v8/budget.sqlite3"
        self.auth = self.runtime / "mr-v8/authorization.json"

    def authorization(self, ledger, mock=False):
        value = super().authorization(ledger, mock)
        value.update(experiment_id="mr-v8-mr11-factored-check-20261201", limits=LIMITS)
        return value

    def prepare(self):
        old = previous.Formation(self.root)
        old.verify()
        prior_plan = read(old.inputs)
        seeds = select_seeds(prior_plan["seeds"])
        if {s["source_id"] for s in seeds} != set(runtime_base.SELECTED):
            raise ValueError("All five fixed source guides are required")
        if len(seeds) != SEEDS_PLANNED or sum(map(unknown_count, seeds)) != UNKNOWNS_PLANNED:
            raise ValueError("Selection differs from five seeds and 35 unknowns")
        originals = []
        origin = previous.previous.Formation(self.root)
        for seed in seeds:
            raw_path = origin.archive / (seed["seed_id"] + ".json")
            raw = read(raw_path)
            if (file_hash(raw_path) != seed["seed_request_sha256"] or raw["text"] != seed["seed_text"]
                    or raw["request_id"] != seed["seed_id"] or raw["status"] != "completed"):
                raise ValueError("Historical seed no longer matches its original primary")
            previous.bind_reference_draft(previous.parse_reference_draft(seed["seed_text"]),
                seed["windows"], seed["refs"], self.catalog().verify_quote, formation_id=seed["seed_id"])
            core.planning_messages(seed)  # Source-only projection validation.
            originals.append(raw_path.relative_to(self.root).as_posix())
        plan = {"version": VERSION, "seeds": seeds, "slots": make_slots(seeds),
                "historical_primary_files": originals,
                "previous_inputs": old.inputs.relative_to(self.root).as_posix()}
        write_new(self.inputs, plan)
        write_new(self.out / "seed-context.public.json", {
            "schema_version": "workflow-factored-seed-context-v1", "publication_authorized": False,
            "semantic_status": "pending", "evaluator_content_read": False,
            "seeds": [{"seed_id": s["seed_id"], "source_id": s["source_id"],
                       "not_established": previous.parse_reference_draft(s["seed_text"])["not_established"]}
                      for s in seeds]})
        write_new(self.out / "eligibility.public.json", {
            "at": utc_now(), "version": VERSION, "seed_policy": "first_by_source_id_then_seed_id",
            "seeds_count": SEEDS_PLANNED, "original_unknowns": UNKNOWNS_PLANNED,
            "final_slots": SLOTS_PLANNED, "primary_requests_planned": PRIMARY_REQUESTS_PLANNED,
            "source_count": 5, "all_development_regression": True, "model_calls": 0,
            "evaluator_labels_read": False, "input_sha256": file_hash(self.inputs),
            "prior_seed_count": len(prior_plan["seeds"]),
            "not_selected_policy": "Remaining historical seeds excluded by fixed ID order, never by correctness",
            "seeds": [{"seed_id": s["seed_id"], "source_id": s["source_id"],
                       "seed_request_sha256": s["seed_request_sha256"], "unknown_count": unknown_count(s)} for s in seeds],
            "order": plan["slots"]})

    def freeze(self):
        plan = read(self.inputs)
        if len(plan["seeds"]) != 5 or len(plan["slots"]) != 20 or sum(map(unknown_count, plan["seeds"])) != 35:
            raise ValueError("Incomplete fixed manifest")
        old = previous.Formation(self.root)
        inherited = old.verify()
        paths = {self.root / p for p in inherited["files"] if p.endswith(".py")}
        paths.update({self.inputs, self.registration, Path(__file__), Path(core.__file__), old.inputs,
                      self.out / "eligibility.public.json", self.out / "seed-context.public.json", self.out / "papers/manifest.json",
                      self.out / "pricing.public.json",
                      self.out / "evaluator/baseline-review.json",
                      self.root / "docs/memory-research-mr11/factored-check-protocol-20261201.md",
                      self.root / "docs/memory-research-mr11/papers-20261201.md",
                      self.root / "tests/test_workflow_factored_check.py",
                      self.root / "tests/test_workflow_factored_experiment.py"})
        paths.update(self.root / p for p in plan["historical_primary_files"])
        paths.update(self.source_root / (tid + ".json") for tid in runtime_base.SELECTED)
        write_new(self.out / "freeze.public.json", {
            "at": utc_now(), "provider": self.cfg().public_dict(), "limits": LIMITS,
            "seeds": 5, "original_unknowns": 35, "source_documents": 5, "final_slots": 20,
            "shared_plans": 5, "answer_requests": 140, "primary_requests": 165,
            "max_output_tokens": MAX_OUTPUT_TOKENS, "groups": list(GROUPS),
            "primary_policy": "first_attempt_only_diagnostic_retry_cannot_replace",
            "systems": {"PLAN": core.PLAN_SYSTEM, "ANSWER": core.ANSWER_SYSTEM, "PATCH": previous.PATCH_SYSTEM},
            "all_development_regression": True, "evaluator_content_read": False,
            "complete_agent_runs": 0, "published_cards": 0, "official_task_accuracy": None,
            "files": {p.relative_to(self.root).as_posix(): file_hash(p) for p in sorted(paths)}})

    def execute_slots(self, plan, budget, transport=None):
        failures = 0
        def issue(rid, expected):
            nonlocal failures
            result = self.request_primary(rid, expected, budget, transport)
            if getattr(self, "_primary_new_in_call", True):
                failures = failures + 1 if result.get("error_type") in RETRY_ERRORS else 0
            return result
        for seed in plan["seeds"]:
            request = issue(plan_id(seed), core.planning_messages(seed))
            _, questions = validate_plan(seed, request)
            if failures >= 3:
                return
            if questions is None:
                continue
            for slot in (s for s in plan["slots"] if s["seed_id"] == seed["seed_id"]):
                answers = []
                for question in questions:
                    result = issue(qa_id(slot, question["index"]), core.answer_messages(seed, question, slot["group"]))
                    _, answer = validate_answer(seed, question, result, self.catalog().verify_quote)
                    if failures >= 3:
                        return
                    if answer is not None:
                        answers.append(answer)
                if len(answers) != len(questions):
                    continue  # A failed primary answer never gets replaced by a retry.
                issue(patch_id(slot), core.revision_messages(seed, answers, system=previous.PATCH_SYSTEM))
                if failures >= 3:
                    return

    def preflight(self):
        self.verify()
        plan, calls = read(self.inputs), []
        def transport(payload):
            calls.append(payload)
            content = json.loads(payload["messages"][1]["content"])
            system = payload["messages"][0]["content"]
            if system == core.PLAN_SYSTEM:
                count = len(json.loads(content["seed_draft"])["not_established"])
                result = {"questions": [{"index": i, "question": f"What does the source establish about scope item {i}?"} for i in range(count)]}
            elif system == core.ANSWER_SYSTEM:
                result = {"answer": "Offline transport fixture; no semantic result or approval.",
                          "refs": [content["source_windows"][0]["fragments"][0]["ref_id"]]}
            elif system == previous.PATCH_SYSTEM:
                result = {"not_established": json.loads(content["seed_draft"])["not_established"]}
            else:
                raise ValueError("Unexpected fixture system")
            return {"choices": [{"message": {"content": json.dumps(result)}, "finish_reason": "stop"}],
                    "model": self.cfg().model_name, "usage": {"prompt_tokens": 100, "completion_tokens": 50,
                    "total_tokens": 150, "prompt_cache_hit_tokens": 0, "prompt_cache_miss_tokens": 100}}
        actual_archive = self.archive
        base = self.out / "offline-wire/mr-v8"
        ledger, auth = base / "budget.sqlite3", base / "authorization.json"
        write_new(auth, self.authorization(ledger, True))
        budget = PaperMethodsBudget(ledger, auth, allow_contract=True, protocol="mr-v8")
        self.archive = base / "requests"
        try:
            self.execute_slots(plan, budget, transport)
            if len(calls) != PRIMARY_REQUESTS_PLANNED:
                raise AssertionError("Injected preflight did not cover all 165 requests")
            seeds = {s["seed_id"]: s for s in plan["seeds"]}
            for slot in plan["slots"]:
                _, bound, protection = validate_patch(seeds[slot["seed_id"]], slot,
                    read(self.archive / (patch_id(slot) + ".json")), self.catalog().verify_quote)
                assert bound is not None and protection["unchanged"]
        finally:
            self.archive = actual_archive
        write_new(self.out / "preflight.public.json", {"passed": True, "mock_calls": len(calls), "live_calls": 0,
            "input_sha256": file_hash(self.inputs), "official_task_accuracy": None, "source_bound_final_fixtures": 20,
            "boundary": "Injected transport tests wiring and isolation only, never semantic or research effectiveness"})

    @contextmanager
    def run_lock(self):
        """OS-released advisory lock: no stale PID guessing or lock-file deletion."""
        self.runtime.mkdir(parents=True, exist_ok=True)
        path = self.runtime / "runner.lock"
        stream = path.open("a+b")
        acquired = False
        try:
            if path.stat().st_size == 0:
                stream.write(b"0")
                stream.flush()
            stream.seek(0)
            try:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as error:
                raise RuntimeError("This experiment already has an active runner; do not compete for its ledger") from error
            acquired = True
            yield
        finally:
            if acquired:
                stream.seek(0)
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
            stream.close()

    def run(self):
        with self.run_lock():
            self._run_locked()

    def _run_locked(self):
        self.verify()
        check = read(self.out / "preflight.public.json")
        if not check["passed"] or check["input_sha256"] != file_hash(self.inputs):
            raise ValueError("Offline preflight is required")
        if not runtime_base.window_timeout("task"):
            raise runtime_base.DailyWindowClosed("Do not begin a round after the task cutoff")
        if not self.auth.exists():
            write_new(self.auth, self.authorization(self.ledger))
        budget = PaperMethodsBudget(self.ledger, self.auth, protocol="mr-v8")
        try:
            self.execute_slots(read(self.inputs), budget)
        except runtime_base.DailyWindowClosed:
            pass
        finally:
            self.summarize()

    def _read_request(self, rid):
        path = self.archive / (rid + ".json")
        return read(path) if path.exists() else None

    def _reject_unearned(self, ids):
        for rid in ids:
            if any((self.archive / (rid + suffix)).exists() for suffix in (".json", "-retry1.json", ".intent.json", "-retry1.intent.json")):
                raise ValueError("A later stage exists without valid primary prerequisites")

    def summarize(self):
        self.verify()
        plan = read(self.inputs)
        buckets = {name: [] for name in ("PLAN", "DRAFT_QA", "BLIND_QA", "DRAFT_PATCH", "BLIND_PATCH")}
        requests, records, plans = [], [], []
        incomplete = False
        for seed in plan["seeds"]:
            rid = plan_id(seed)
            request = self._read_request(rid)
            self._collect_attempts(rid, core.planning_messages(seed), requests, buckets["PLAN"])
            plan_status, questions = validate_plan(seed, request)
            plans.append({"seed_id": seed["seed_id"], "source_id": seed["source_id"],
                          "plan": plan_status, "candidate": questions})
            incomplete |= request is None
            for slot in (s for s in plan["slots"] if s["seed_id"] == seed["seed_id"]):
                qa, answers = [], []
                patch = self._read_request(patch_id(slot))
                if questions is None:
                    self._reject_unearned([patch_id(slot), *[qa_id(slot, i) for i in range(unknown_count(seed))]])
                    qa = [{"index": i, "question": None, "stage": blocked_stage("not_run_due_to_plan"), "answer": None}
                          for i in range(unknown_count(seed))]
                    revision = blocked_stage("not_run" if request is None else "not_run_due_to_plan")
                    draft, protection = None, None
                else:
                    missing_answer = False
                    for question in questions:
                        qid = qa_id(slot, question["index"])
                        answer_request = self._read_request(qid)
                        self._collect_attempts(qid, core.answer_messages(seed, question, slot["group"]), requests, buckets[slot["group"] + "_QA"])
                        status, answer = validate_answer(seed, question, answer_request, self.catalog().verify_quote)
                        qa.append({**question, "stage": status, "answer": answer})
                        missing_answer |= answer_request is None
                        if answer is not None:
                            answers.append(answer)
                    incomplete |= missing_answer
                    if len(answers) != len(questions):
                        self._reject_unearned([patch_id(slot)])
                        revision = blocked_stage("not_run_due_to_incomplete_qa" if missing_answer else "not_run_due_to_qa")
                        draft, protection = None, None
                    else:
                        self._collect_attempts(patch_id(slot), core.revision_messages(seed, answers, system=previous.PATCH_SYSTEM), requests, buckets[slot["group"] + "_PATCH"])
                        revision, draft, protection = validate_patch(seed, slot, patch, self.catalog().verify_quote)
                        incomplete |= patch is None
                errors = [plan_status["error_type"], *[q["stage"]["error_type"] for q in qa], revision["error_type"]]
                records.append({**slot, "status": revision["status"], "plan": plan_status, "qa": qa,
                    "revision": revision, "request_id": patch["request_id"] if patch else None,
                    "final_request_id": patch["request_id"] if patch else None, "draft": draft,
                    "binding_status": revision["validation_status"], "error_type": next((e for e in errors if e), None),
                    "usage": patch.get("usage") if patch else None, "protected_fields": protection})
        cost = billing_cost(requests, runtime_base.RATES)
        summary = {"schema_version": "workflow-factored-check-public-v1", "status": "partial" if incomplete else "completed",
            "slots_planned": 20, "seeds_planned": 5, "original_unknowns": 35, "shared_plans_planned": 5,
            "qa_requests_planned": 140, "primary_requests_planned": 165, "records": records, "shared_plans": plans,
            "actual_model_requests": sum(r.get("actual_model_requests", 0) for r in requests),
            "known_tokens": sum(r["usage"]["total_tokens"] for r in requests if r.get("usage")),
            "unknown_usage_requests": sum(r.get("actual_model_requests", 0) for r in requests if not r.get("usage")),
            "estimated_known_cost_cny": cost["known_part_normalized_peak_cny"],
            "official_task_accuracy": None, "complete_agent_runs": 0, "published_cards": 0, "semantic_review": [],
            "validation_summary": {
                "fixed_final_slots": SLOTS_PLANNED,
                "final_source_bound": sum(r["draft"] is not None for r in records),
                "final_structure_or_binding_rejected": sum(r["revision"]["validation_status"] == "rejected" for r in records),
                "final_request_failed": sum(r["revision"]["status"] == "request_failed" for r in records),
                "final_missing_or_prerequisite_blocked": sum(r["request_id"] is None for r in records),
                "plan_structure_rejected": sum(p["plan"]["validation_status"] == "rejected" for p in plans),
                "answer_structure_or_binding_rejected": sum(q["stage"]["validation_status"] == "rejected" for r in records for q in r["qa"]),
                "completed_is_not_correct": True}}
        destination = self.out / "formation.public.json"
        if destination.exists():
            destination = self.out / ("formation-checkpoint-" + datetime.now().strftime("%Y%m%dT%H%M%S%f") + ".public.json")
        write_new(destination, summary)
        write_new(destination.with_name(destination.stem + ".cost.json"), {
            "rates_cny_per_million": runtime_base.RATES, "period": "off_peak", "cost": cost,
            "complete_agent_runs": 0, "elapsed_seconds": sum(r.get("elapsed_seconds", 0) for r in requests),
            "retries": [r["request_id"] for r in requests if r["request_id"].endswith("-retry1")],
            "per_bucket": {name: {"cost": billing_cost(rows, runtime_base.RATES),
                "actual_requests": sum(r.get("actual_model_requests", 0) for r in rows),
                "known_tokens": sum(r["usage"]["total_tokens"] for r in rows if r.get("usage")),
                "unknown_usage_requests": sum(r.get("actual_model_requests", 0) for r in rows if not r.get("usage")),
                "elapsed_seconds": sum(r.get("elapsed_seconds", 0) for r in rows),
                "diagnostic_retries": sum(r["request_id"].endswith("-retry1") for r in rows)} for name, rows in buckets.items()},
            "shared_cost_policy": "Five plans counted once; per-arm QA and PATCH costs separately recorded",
            "boundary": "Formation only; all attempts included; unknown costs not zero; no task-accuracy claim"})
        print(json.dumps({"output": str(destination), "actual_requests": summary["actual_model_requests"], "known_tokens": summary["known_tokens"]}), flush=True)
        return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "freeze", "preflight", "run", "summarize"))
    parser.add_argument("--root", type=Path, default=Path(r"D:\大四上实验课"))
    args = parser.parse_args()
    getattr(Formation(args.root), args.phase)()


if __name__ == "__main__":
    main()
