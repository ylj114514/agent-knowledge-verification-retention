"""Replay, freeze and run the fixed paired reference-capacity development study."""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

import run_memory_research_v11_scope_check as old
from enterprise_agent import workflow_reference_capacity as core
from enterprise_agent.memory_research_v3_analysis import billing_cost
from enterprise_agent.paper_methods_runtime import PaperMethodsBudget
from enterprise_agent.paper_reproduction_model import file_hash, utc_now, write_new

VERSION = "20261204-reference-capacity-v1"
GROUPS = ("CAP6", "CAP24")
read = old.read


class Formation(old.Formation):
    def __init__(self, root):
        super().__init__(root)
        self.prior = old.Formation(root)
        self.out = self.out.with_name(VERSION)
        self.runtime = self.runtime.with_name(VERSION)
        self.inputs = self.runtime / "formation-inputs.json"
        self.archive = self.runtime / "mr-v8/requests"
        self.ledger = self.runtime / "mr-v8/budget.sqlite3"
        self.auth = self.runtime / "mr-v8/authorization.json"

    def authorization(self, ledger, mock=False):
        auth = super().authorization(ledger, mock)
        auth["experiment_id"] = "mr-v8-" + VERSION
        if not mock:
            auth["user_authorization_quote"] = "接着跑完整真实配对"
        return auth

    def replay(self):
        self.prior.verify()
        data = read(self.prior.inputs)
        records = read(self.prior.out / "formation.public.json")["records"]
        historical = {r["slot_id"]: r for r in records}
        rows = []
        verify = self.catalog().verify_quote
        for seed in data["seeds"]:
            for slot in data["slots"]:
                if slot["seed_id"] != seed["seed_id"] or slot["group"] != "FIELDS":
                    continue
                for question in data["questions"][seed["seed_id"]]:
                    rid = old.qa_id(slot, question["index"])
                    path = self.prior.archive / (rid + ".json")
                    req = read(path)
                    if req["input"]["messages"] != old.core.answer_messages(seed, question, "FIELDS"):
                        raise ValueError("Archived primary differs from the original question")
                    row = {"id": rid, "sha256": file_hash(path), "request_status": req["status"]}
                    bound = {}
                    for group in GROUPS:
                        bound[group] = None
                        if req["status"] != "completed":
                            row[group] = "request_failed"
                            continue
                        try:
                            bound[group] = core.bind_answer(req["text"], seed, question, group, verify)
                            row[group] = "bound"
                        except ValueError as error:
                            row[group] = str(error)
                    prior_answer = historical[slot["slot_id"]]["qa"][question["index"]]["answer"]
                    if bound["CAP6"] != prior_answer or (prior_answer and bound["CAP24"] != prior_answer):
                        raise ValueError("Legacy result was not preserved")
                    if row["CAP6"] != row["CAP24"]:
                        if row["CAP6"] != "At most six distinct source references are allowed" or not bound["CAP24"]:
                            raise ValueError("Change beyond capacity")
                        row["distinct_refs"] = len(bound["CAP24"]["refs"])
                    rows.append(row)
        if len(rows) != 70:
            raise ValueError("Incomplete historical replay")
        write_new(self.out / "replay.public.json", {"rows": rows, "live_requests": 0,
                  "semantic_review": False, "historical_scores_rewritten": False})

    def prepare(self):
        prior = self.prior.verify()
        plan = read(self.prior.inputs)
        plan["version"] = VERSION
        for slot in plan["slots"]:
            group = {"FREE": "CAP6", "FIELDS": "CAP24"}[slot["group"]]
            slot["slot_id"] = slot["slot_id"].rsplit("-", 1)[0] + "-" + group
            slot["group"] = group
        write_new(self.inputs, plan)
        files = dict(prior["files"])
        paths = [self.inputs, Path(__file__), Path(core.__file__), self.out / "replay.public.json",
                 self.prior.out / "freeze.public.json", self.prior.out / "evaluator/scoring-protocol.public.json",
                 self.root / "docs/memory-research-mr11/capacity-protocol-20261204.md",
                 self.root / "tests/test_workflow_reference_capacity.py"]
        for path in paths:
            files[path.relative_to(self.root).as_posix()] = file_hash(path)
        write_new(self.out / "freeze.public.json", {"at": utc_now(), "provider": self.cfg().public_dict(),
                  "groups": GROUPS, "systems": core.SYSTEMS, "patch": old.bounded.PATCH_SYSTEM,
                  "limits": old.LIMITS, "order": plan["slots"], "qa_count": 140, "patch_slots": 20,
                  "files": files})

    def walk(self, budget=None, transport=None):
        plan = read(self.inputs)
        verify = self.catalog().verify_quote
        failures = 0
        records, calls = [], {g: [] for g in GROUPS}
        def request(rid, messages, group):
            nonlocal failures
            if budget is None:
                self._collect_attempts(rid, messages, [], calls[group])
                return self._read_request(rid)
            req = self.request_primary(rid, messages, budget, transport)
            if self._primary_new_in_call:
                failures = failures + 1 if req.get("error_type") in old.previous.RETRY_ERRORS else 0
                if failures >= 3 or (req["status"] == "request_failed"
                                     and req.get("error_type") not in old.previous.RETRY_ERRORS):
                    raise old.runtime_base.DailyWindowClosed("Sustained service or account failure")
            return req
        seeds = {s["seed_id"]: s for s in plan["seeds"]}
        for slot in plan["slots"]:
            seed, group = seeds[slot["seed_id"]], slot["group"]
            qa, answers = [], []
            for question in plan["questions"][seed["seed_id"]]:
                rid = old.qa_id(slot, question["index"])
                req = request(rid, core.answer_messages(seed, question, group), group)
                status = old.bounded.request_status(req)
                bound = None
                if req and req["status"] == "completed":
                    try:
                        bound = core.bind_answer(req["text"], seed, question, group, verify)
                        status["validation_status"] = "source_bound_semantics_pending"
                        answers.append(bound)
                    except (ValueError, TypeError, KeyError) as error:
                        status.update(validation_status="rejected", validation_error=str(error))
                qa.append({**question, "id": rid, "stage": status, "answer": bound})
            draft = None
            if len(qa) == len(answers):
                patch = request(old.patch_id(slot), core.revision_messages(
                    seed, answers, system=old.bounded.PATCH_SYSTEM), group)
                stage, draft, _ = old.validate_patch(seed, slot, patch, verify)
            else:
                self._reject_unearned([old.patch_id(slot)])
                stage = old.previous.blocked_stage("not_run_due_to_qa")
            records.append({**slot, "qa": qa, "revision": stage, "draft": draft})
        return records, calls

    def execute_slots(self, plan, budget, transport=None):
        self.walk(budget, transport)

    def preflight(self):
        self.verify()
        base = self.out / "offline-wire/mr-v8"
        ledger, auth = base / "budget.sqlite3", base / "authorization.json"
        write_new(auth, self.authorization(ledger, True))
        budget = PaperMethodsBudget(ledger, auth, allow_contract=True, protocol="mr-v8")
        calls = []
        def fixture(payload):
            system, content = payload["messages"]
            data = json.loads(content["content"])
            calls.append(system["content"])
            if system["content"] in core.SYSTEMS.values():
                refs = [r["ref_id"] for r in data["source_windows"][0]["fragments"]]
                result = {"known": [{"statement": "Offline fixture", "refs": refs[:6]}],
                          "not_specified": []}
                if system["content"] == core.SYSTEMS["CAP24"]:
                    result["known"].append({"statement": "Second offline fixture", "refs": refs[6:9]})
            elif system["content"] == old.bounded.PATCH_SYSTEM:
                result = {"not_established": json.loads(data["seed_draft"])["not_established"]}
            else:
                raise ValueError("Unknown fixture request")
            return {"choices": [{"message": {"content": json.dumps(result)}, "finish_reason": "stop"}],
                    "model": self.cfg().model_name, "usage": {"prompt_tokens": 100, "completion_tokens": 50,
                    "total_tokens": 150, "prompt_cache_hit_tokens": 0, "prompt_cache_miss_tokens": 100}}
        archive = self.archive
        try:
            self.archive = base / "requests"
            records, _ = self.walk(budget, fixture)
            if len(calls) != 160 or sum(r["draft"] is not None for r in records) != 20:
                raise ValueError("Offline end-to-end coverage incomplete")
        finally:
            self.archive = archive
        write_new(self.out / "preflight.public.json", {"passed": True, "mock_requests": len(calls),
                  "live_requests": 0, "input_sha256": file_hash(self.inputs)})

    def summarize(self):
        self.verify()
        records, calls = self.walk()
        incomplete = any(q["stage"]["status"] == "not_run" for r in records for q in r["qa"])
        incomplete |= any(r["revision"]["status"] == "not_run" for r in records)
        name = "checkpoint-" + datetime.now().strftime("%Y%m%dT%H%M%S%f") if incomplete else "formation"
        groups = {}
        for group, items in calls.items():
            arm = [r for r in records if r["group"] == group]
            groups[group] = {"qa_bound": sum(q["answer"] is not None for r in arm for q in r["qa"]),
                "final_bound": sum(r["draft"] is not None for r in arm),
                "actual_requests": sum(i.get("actual_model_requests", 0) for i in items),
                "known_tokens": sum(i["usage"]["total_tokens"] for i in items if i.get("usage")),
                "unknown_usage_requests": sum(i.get("actual_model_requests", 0) for i in items if not i.get("usage")),
                "cost": billing_cost(items, old.runtime_base.RATES)}
        result = {"partial": incomplete, "groups": groups, "records": records, "semantic_status": "pending",
                  "complete_agent_runs": 0, "published_cards": 0}
        write_new(self.runtime / (name + ".json"), result)
        write_new(self.out / (name + ".public.json"), {k: v for k, v in result.items() if k != "records"})
        print(json.dumps(groups), flush=True)
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("replay", "prepare", "preflight", "run", "summarize"))
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    getattr(Formation(args.root), args.phase)()
