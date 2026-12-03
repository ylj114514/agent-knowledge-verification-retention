"""Frozen FREE/FIELDS source verification with one shared downstream PATCH.

Uses historical public development guides and archived neutral questions. No
evaluation labels are model inputs, no new Agent tasks or memory publication.
"""
from __future__ import annotations

import argparse
import copy
import json
from datetime import datetime
from pathlib import Path

import run_memory_research_v11_factored_check as previous
from enterprise_agent import workflow_scope_check as core
from enterprise_agent.memory_research_v3_analysis import billing_cost
from enterprise_agent.paper_methods_runtime import PaperMethodsBudget
from enterprise_agent.paper_reproduction_model import file_hash, utc_now, write_new

VERSION = "20261203-scope-fields-v1"
GROUPS = ("FREE", "FIELDS")
LIMITS = {"agent_runs": 1, "model_requests": 320, "tokens": 6000000}
PRIMARY_REQUESTS_PLANNED = 160
MAX_OUTPUT_TOKENS = 3000
ARCHIVE_SHA256 = "160ed6dde5a2ac83c2dfc5486650d90dc51854cb913497051dfbc8be92f7c14b"
read = previous.read
runtime_base = previous.runtime_base
bounded = previous.previous
qa_id, patch_id = previous.qa_id, previous.patch_id
validate_patch = previous.validate_patch


def make_slots(seeds):
    slots = []
    for i, seed in enumerate(seeds):
        for repeat in (1, 2):
            order = GROUPS if (i + repeat) % 2 else tuple(reversed(GROUPS))
            for group in order:
                slots.append({"seed_id": seed["seed_id"], "source_id": seed["source_id"],
                    "repeat": repeat, "group": group,
                    "slot_id": f"{seed['seed_id']}-r{repeat}-{group}"})
    return slots


def validate_answer(seed, question, group, request, verify_quote):
    status = bounded.request_status(request)
    if not request or request["status"] != "completed":
        return status, None
    try:
        answer = core.bind_answer(request["text"], seed, question, group, verify_quote)
        status["validation_status"] = "source_bound_semantics_pending"
        return status, answer
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        status.update(validation_status="rejected", error_type=type(error).__name__)
        return status, None


def ui_summary(records, buckets, *, status):
    """Public metadata only: never expose draft text, quotes, labels or ACLs."""
    visible, groups = [], []
    for row in records:
        revision = row["revision"]
        if revision["validation_status"] == "rejected":
            final_status = "rejected"
        elif revision["status"].startswith("not_run_due_to"):
            final_status = "blocked"
        elif revision["status"] == "not_run":
            final_status = "not_run"
        elif row["draft"] is not None:
            final_status = "completed"
        else:
            final_status = "request_failed"
        visible.append({**{k: row[k] for k in ("slot_id", "source_id", "group", "repeat")},
            "qa_planned": len(row["qa"]),
            "qa_completed": sum(q["stage"]["status"] == "completed" for q in row["qa"]),
            "qa_bound": sum(q["answer"] is not None for q in row["qa"]),
            "final_status": final_status, "final_bound": row["draft"] is not None,
            "semantic_status": "pending"})
    for group in GROUPS:
        selected = [r for r in records if r["group"] == group]
        calls = buckets[group + "_QA"] + buckets[group + "_PATCH"]
        cost = billing_cost(calls, runtime_base.RATES)
        groups.append({"group": group,
            "qa_planned": sum(len(r["qa"]) for r in selected),
            "qa_completed": sum(q["stage"]["status"] == "completed" for r in selected for q in r["qa"]),
            "qa_bound": sum(q["answer"] is not None for r in selected for q in r["qa"]),
            "final_planned": len(selected),
            "final_completed": sum(r["revision"]["status"] == "completed" for r in selected),
            "final_bound": sum(r["draft"] is not None for r in selected),
            "actual_requests": sum(r.get("actual_model_requests", 0) for r in calls),
            "known_tokens": sum(r["usage"]["total_tokens"] for r in calls if r.get("usage")),
            "unknown_usage_requests": sum(r.get("actual_model_requests", 0) for r in calls if not r.get("usage")),
            "estimated_known_cost_cny": cost["known_part_normalized_peak_cny"],
            "elapsed_seconds": sum(r.get("elapsed_seconds", 0) for r in calls)})
    return {"schema_version": "workflow-scope-ui-v1", "status": status,
            "kind": "historical_development_replay", "source_count": 5, "repeats": 2,
            "official_task_accuracy": None, "complete_agent_runs": 0, "published_cards": 0,
            "groups": groups, "records": visible}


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
        value.update(experiment_id="mr-v8-mr11-scope-fields-20261203", limits=LIMITS)
        return value

    def prepare(self):
        old = previous.Formation(self.root)
        frozen = read(old.out / "freeze.public.json")
        if (frozen["provider"] != self.cfg().public_dict()
                or file_hash(old.inputs) != frozen["files"][old.inputs.relative_to(self.root).as_posix()]):
            raise ValueError("Historical input or provider does not match its freeze")
        public_path = old.out / "formation.public.json"
        if file_hash(public_path) != ARCHIVE_SHA256:
            raise ValueError("Original unreviewed formation archive changed")
        public = read(public_path)
        if public["semantic_review"]:
            raise ValueError("Reviewed exports cannot supply model questions")
        seeds = copy.deepcopy(read(old.inputs)["seeds"])
        if (len(seeds) != 5 or {s["source_id"] for s in seeds} != set(runtime_base.SELECTED)
                or len({s["seed_id"] for s in seeds}) != 5):
            raise ValueError("Exactly the original five sources and seeds are required")
        public_plans = {p["seed_id"]: p for p in public["shared_plans"]}
        if len(public_plans) != 5:
            raise ValueError("Archived public plan coverage differs")
        questions, primary_files, question_files = {}, [], []
        original = bounded.previous.Formation(self.root)
        for seed in seeds:
            primary = original.archive / (seed["seed_id"] + ".json")
            raw = read(primary)
            if (file_hash(primary) != seed["seed_request_sha256"]
                    or raw["text"] != seed["seed_text"] or raw["status"] != "completed"
                    or raw["request_id"] != seed["seed_id"]):
                raise ValueError("Seed does not match its original primary output")
            bounded.bind_reference_draft(bounded.parse_reference_draft(seed["seed_text"]),
                seed["windows"], seed["refs"], self.catalog().verify_quote,
                formation_id=seed["seed_id"])
            path = old.archive / (previous.plan_id(seed) + ".json")
            request = read(path)
            if (request["request_id"] != previous.plan_id(seed)
                    or request["status"] != "completed"
                    or request["input"]["messages"] != previous.core.planning_messages(seed)):
                raise ValueError("Question plan is not the original primary chain")
            parsed = previous.core.parse_plan(request["text"], previous.unknown_count(seed))
            if parsed != public_plans[seed["seed_id"]]["candidate"]:
                raise ValueError("Questions differ from the hash-bound unreviewed archive")
            questions[seed["seed_id"]] = parsed
            primary_files.append(primary.relative_to(self.root).as_posix())
            question_files.append({"path": path.relative_to(self.root).as_posix(),
                                   "sha256": file_hash(path)})
        if sum(map(len, questions.values())) != 35:
            raise ValueError("All 35 original questions are required")
        plan = {"version": VERSION, "seeds": seeds, "questions": questions,
                "slots": make_slots(seeds), "historical_primary_files": primary_files,
                "historical_question_files": question_files,
                "historical_input": old.inputs.relative_to(self.root).as_posix(),
                "historical_archive": public_path.relative_to(self.root).as_posix(),
                "historical_archive_sha256": ARCHIVE_SHA256}
        write_new(self.inputs, plan)
        write_new(self.out / "eligibility.public.json", {
            "at": utc_now(), "version": VERSION, "seed_policy": "all_five_frozen_prior_seeds",
            "source_count": 5, "question_count": 35, "final_slots": 20,
            "qa_requests_planned": 140, "primary_requests_planned": PRIMARY_REQUESTS_PLANNED,
            "new_plan_requests": 0, "all_development_regression": True,
            "evaluator_content_read": False, "input_sha256": file_hash(self.inputs),
            "historical_question_files": question_files, "order": plan["slots"]})

    def freeze(self):
        plan = read(self.inputs)
        if len(plan["seeds"]) != 5 or len(plan["slots"]) != 20 or sum(map(len, plan["questions"].values())) != 35:
            raise ValueError("Incomplete frozen input manifest")
        old = previous.Formation(self.root)
        old_frozen = read(old.out / "freeze.public.json")
        # Inspect hashes of inherited code only; evaluator files are not inputs.
        files = {self.root / p for p in old_frozen["files"] if p.endswith(".py")}
        files.update({self.inputs, self.registration, Path(__file__), Path(core.__file__),
            self.root / plan["historical_input"], self.root / plan["historical_archive"],
            self.out / "eligibility.public.json", self.out / "papers/manifest.json",
            self.out / "pricing.public.json",
            self.root / "docs/memory-research-mr11/scope-check-protocol-20261203.md",
            self.root / "docs/memory-research-mr11/papers-20261203.md",
            self.root / "tests/test_workflow_scope_check.py",
            self.root / "tests/test_workflow_scope_experiment.py"})
        files.update(self.root / name for name in plan["historical_primary_files"])
        files.update(self.root / row["path"] for row in plan["historical_question_files"])
        files.update(self.source_root / (source + ".json") for source in runtime_base.SELECTED)
        write_new(self.out / "freeze.public.json", {
            "at": utc_now(), "provider": self.cfg().public_dict(), "limits": LIMITS,
            "groups": list(GROUPS), "seeds": 5, "source_documents": 5,
            "questions": 35, "repeats": 2, "final_slots": 20,
            "qa_requests_planned": 140, "primary_requests_planned": 160,
            "new_plan_requests": 0, "max_output_tokens": MAX_OUTPUT_TOKENS,
            "primary_policy": "first_attempt_only_diagnostic_retry_cannot_replace",
            "systems": {"FREE": previous.core.ANSWER_SYSTEM, "FIELDS": core.FIELDS_SYSTEM,
                        "PATCH": bounded.PATCH_SYSTEM},
            "all_development_regression": True, "evaluator_content_read": False,
            "complete_agent_runs": 0, "published_cards": 0, "official_task_accuracy": None,
            "files": {p.relative_to(self.root).as_posix(): file_hash(p) for p in sorted(files)}})

    def execute_slots(self, plan, budget, transport=None):
        failures = 0
        for seed in plan["seeds"]:
            questions = plan["questions"][seed["seed_id"]]
            for slot in (s for s in plan["slots"] if s["seed_id"] == seed["seed_id"]):
                answers = []
                for question in questions:
                    request = self.request_primary(qa_id(slot, question["index"]),
                        core.answer_messages(seed, question, slot["group"]), budget, transport)
                    if getattr(self, "_primary_new_in_call", True):
                        failures = failures + 1 if request.get("error_type") in previous.RETRY_ERRORS else 0
                    _, answer = validate_answer(seed, question, slot["group"], request,
                                                 self.catalog().verify_quote)
                    if failures >= 3:
                        return
                    if answer is not None:
                        answers.append(answer)
                if len(answers) != len(questions):
                    continue
                request = self.request_primary(patch_id(slot),
                    core.revision_messages(seed, answers, system=bounded.PATCH_SYSTEM), budget, transport)
                if getattr(self, "_primary_new_in_call", True):
                    failures = failures + 1 if request.get("error_type") in previous.RETRY_ERRORS else 0
                if failures >= 3:
                    return

    def preflight(self):
        self.verify()
        plan, calls = read(self.inputs), []
        def transport(payload):
            calls.append(payload)
            content = json.loads(payload["messages"][1]["content"])
            system = payload["messages"][0]["content"]
            ref = content["source_windows"][0]["fragments"][0]["ref_id"]
            if system == previous.core.ANSWER_SYSTEM:
                result = {"answer": "Injected offline fixture, not semantic evidence.", "refs": [ref]}
            elif system == core.FIELDS_SYSTEM:
                result = {"known": [{"statement": "Injected offline fixture, not semantic evidence.", "refs": [ref]}],
                          "not_specified": [{"aspect": "Fixture boundary", "limitation": "No live inference was made."}]}
            elif system == bounded.PATCH_SYSTEM:
                result = {"not_established": json.loads(content["seed_draft"])["not_established"]}
            else:
                raise ValueError("Unregistered offline wire input")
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
                raise AssertionError("Offline preflight did not cover all 160 slots")
            seeds = {s["seed_id"]: s for s in plan["seeds"]}
            for slot in plan["slots"]:
                _, draft, protection = validate_patch(seeds[slot["seed_id"]], slot,
                    read(self.archive / (patch_id(slot) + ".json")), self.catalog().verify_quote)
                assert draft is not None and protection["unchanged"]
        finally:
            self.archive = actual_archive
        write_new(self.out / "preflight.public.json", {"passed": True, "mock_calls": len(calls),
            "live_calls": 0, "source_bound_final_fixtures": 20, "input_sha256": file_hash(self.inputs),
            "official_task_accuracy": None,
            "boundary": "Injected transport checks schema, isolation and wiring only; not research scores"})

    def summarize(self):
        self.verify()
        plan = read(self.inputs)
        buckets = {name: [] for name in ("FREE_QA", "FIELDS_QA", "FREE_PATCH", "FIELDS_PATCH")}
        records, requests = [], []
        incomplete = False
        for seed in plan["seeds"]:
            questions = plan["questions"][seed["seed_id"]]
            for slot in (s for s in plan["slots"] if s["seed_id"] == seed["seed_id"]):
                qa, answers = [], []
                missing_answer = False
                for question in questions:
                    qid = qa_id(slot, question["index"])
                    request = self._read_request(qid)
                    expected = core.answer_messages(seed, question, slot["group"])
                    self._collect_attempts(qid, expected, requests, buckets[slot["group"] + "_QA"])
                    status, answer = validate_answer(seed, question, slot["group"], request,
                                                     self.catalog().verify_quote)
                    qa.append({**question, "stage": status, "answer": answer})
                    missing_answer |= request is None
                    if answer is not None:
                        answers.append(answer)
                incomplete |= missing_answer
                patch = self._read_request(patch_id(slot))
                if len(answers) != len(questions):
                    self._reject_unearned([patch_id(slot)])
                    revision = previous.blocked_stage("not_run_due_to_incomplete_qa" if missing_answer else "not_run_due_to_qa")
                    draft, protection = None, None
                else:
                    expected = core.revision_messages(seed, answers, system=bounded.PATCH_SYSTEM)
                    self._collect_attempts(patch_id(slot), expected, requests, buckets[slot["group"] + "_PATCH"])
                    revision, draft, protection = validate_patch(seed, slot, patch, self.catalog().verify_quote)
                    incomplete |= patch is None
                errors = [q["stage"]["error_type"] for q in qa] + [revision["error_type"]]
                records.append({**slot, "status": revision["status"], "qa": qa,
                    "revision": revision, "request_id": patch["request_id"] if patch else None,
                    "final_request_id": patch["request_id"] if patch else None, "draft": draft,
                    "binding_status": revision["validation_status"],
                    "error_type": next((e for e in errors if e), None),
                    "usage": patch.get("usage") if patch else None, "protected_fields": protection})
        cost = billing_cost(requests, runtime_base.RATES)
        summary = {"schema_version": "workflow-scope-check-public-v1", "status": "partial" if incomplete else "completed",
            "slots_planned": 20, "seeds_planned": 5, "original_unknowns": 35,
            "qa_requests_planned": 140, "primary_requests_planned": 160, "new_plan_requests": 0,
            "records": records, "actual_model_requests": sum(r.get("actual_model_requests", 0) for r in requests),
            "known_tokens": sum(r["usage"]["total_tokens"] for r in requests if r.get("usage")),
            "unknown_usage_requests": sum(r.get("actual_model_requests", 0) for r in requests if not r.get("usage")),
            "estimated_known_cost_cny": cost["known_part_normalized_peak_cny"],
            "official_task_accuracy": None, "complete_agent_runs": 0, "published_cards": 0,
            "all_development_regression": True, "semantic_review": [],
            "validation_summary": {"fixed_final_slots": 20,
                "final_source_bound": sum(r["draft"] is not None for r in records),
                "final_structure_or_binding_rejected": sum(r["revision"]["validation_status"] == "rejected" for r in records),
                "final_request_failed": sum(r["revision"]["status"] == "request_failed" for r in records),
                "final_missing_or_prerequisite_blocked": sum(r["request_id"] is None for r in records),
                "answer_structure_or_binding_rejected": sum(q["stage"]["validation_status"] == "rejected" for r in records for q in r["qa"]),
                "completed_is_not_correct": True}}
        destination = self.out / "formation.public.json"
        if destination.exists():
            destination = self.out / ("formation-checkpoint-" + datetime.now().strftime("%Y%m%dT%H%M%S%f") + ".public.json")
        write_new(destination, summary)
        ui_name = destination.name.replace("formation", "ui-summary", 1)
        write_new(destination.with_name(ui_name), ui_summary(records, buckets, status=summary["status"]))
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
            "shared_cost_policy": "Archived plans reused identically; historical formation cost remains in prior ledger, no new planning calls",
            "boundary": "Historical development regression of candidate formation; not official task accuracy or new-task transfer"})
        print(json.dumps({"output": str(destination), "actual_requests": summary["actual_model_requests"],
                          "known_tokens": summary["known_tokens"]}), flush=True)
        return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "freeze", "preflight", "run", "summarize"))
    parser.add_argument("--root", type=Path, default=Path(r"D:\大四上实验课"))
    args = parser.parse_args()
    getattr(Formation(args.root), args.phase)()


if __name__ == "__main__":
    main()
