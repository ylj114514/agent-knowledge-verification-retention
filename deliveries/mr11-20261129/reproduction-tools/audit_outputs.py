"""Read-only reconciliation of frozen sources, real requests and the budget ledger."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path("D:/大四上实验课")
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
import run_memory_research_v11_bounded_unknown as m
from enterprise_agent.memory_research_v3_analysis import billing_cost
from enterprise_agent.paper_reproduction_model import (
    file_hash,
    utc_now,
    write_new,
)
from enterprise_agent.workflow_evidence_refs import model_evidence_refs


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def validate_request(row, intent, expected, configuration, *, live=True):
    require(row["input"]["messages"] == expected, "Actual input differs from frozen construction")
    payload = row["input"]
    require(set(payload) == {"model", "messages", "temperature", "max_tokens", "n", "thinking"},
            "Unexpected request payload fields")
    require(payload["max_tokens"] == 3000 and payload["temperature"] == 0 and payload["n"] == 1,
            "Shared model/output parameters differ")
    require(payload["model"] == configuration.model_name and payload["thinking"] == {"type": "disabled"},
            "Model or thinking setting differs")
    digest = hashlib.sha256(json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")).hexdigest()
    require(digest == row["input_sha256"], "Request payload hash differs")
    if live:
        require(row["execution_mode"] == "live_model", "Mock archive cannot count as live")
    require(row["kind"] == "reflection" and row["namespace"] == "mr-v8", "Auxiliary request identity differs")
    if row["status"] != "not_run_budget":
        require(intent is not None, "Admitted request has no intent")
        for key in ("request_id", "input", "input_sha256", "authorization_sha256", "execution_mode"):
            require(intent[key] == row[key], "Intent and response provenance differ: " + key)


def ledger_readonly(path):
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as connection:
        connection.row_factory = sqlite3.Row
        rows = [dict(r) for r in connection.execute("SELECT * FROM requests ORDER BY request_id")]
        actor_count = connection.execute("SELECT count(*) FROM episodes").fetchone()[0]
    return rows, actor_count


def main():
    f = m.Formation(ROOT)
    f.verify()
    plan = m.read(f.inputs)
    summary = m.read(f.out / "formation.public.json")
    costs = m.read(f.out / "formation.public.cost.json")
    catalog = f.catalog()
    config = f.cfg()
    require(summary["slots_planned"] == 76 and len(summary["records"]) == 76, "Fixed final denominator changed")
    require(summary["seeds_planned"] == 19 and len(plan["seeds"]) == 19, "Fixed seed denominator changed")
    require(summary["complete_agent_runs"] == summary["published_cards"] == 0, "Formation cannot claim Agent runs/publication")
    require(summary["official_task_accuracy"] is None, "Formation cannot claim official task accuracy")
    records = {r["slot_id"]: r for r in summary["records"]}
    checks = {r["seed_id"]: r for r in summary["shared_checks"]}
    expected_requests = {}
    quote_count = 0
    source_windows = 0
    for seed in plan["seeds"]:
        for window, provided in zip(seed["windows"], seed["source_content"]["source_windows"], strict=True):
            refs = [r for r in seed["refs"] if r["source_id"] == window["source_id"]]
            require(provided == {"source_id": window["source_id"], "fragments": model_evidence_refs(refs)},
                    "Source projection differs")
            require("".join(r["text"] for r in refs) == window["text"], "Source was truncated or reordered")
            locator = {k: v for k, v in window.items() if k not in {"source_id", "text"}}
            locator["quote"] = window["text"]
            checked = catalog.verify_quote(locator)
            require(checked["status"] == "matched" and checked["source_integrity"], "Source ACL/hash/version mismatch")
            source_windows += 1
        cid = m.check_id(seed)
        expected_requests[cid] = (m.messages(seed), "SHARED_CHECK", seed["seed_id"])
        cp = f.archive / (cid + ".json")
        first = m.read(cp) if cp.exists() else None
        status, bound = m.validate_check(seed, first, catalog.verify_quote)
        require(checks[seed["seed_id"]]["check"] == status, "Public shared check differs from primary")
        require(checks[seed["seed_id"]]["candidate"] == bound, "Public check candidate differs")
        if bound:
            quote_count += sum(len(x["evidence"]) for x in bound["items"])
        for slot in (s for s in plan["slots"] if s["seed_id"] == seed["seed_id"]):
            public = records[slot["slot_id"]]
            rp = f.archive / (slot["slot_id"] + ".json")
            row = m.read(rp) if rp.exists() else None
            if bound is None:
                require(row is None, "Final generated after invalid/failed primary shared check")
                require(public["draft"] is None and public["final_request_id"] is None,
                        "Public result replaces unavailable primary")
                continue
            expected_requests[slot["slot_id"]] = (m.messages(seed, group=slot["group"], feedback=first["text"]),
                                                   slot["group"], seed["seed_id"])
            revision, draft, protection = m.validate_revision(seed, slot, row, catalog.verify_quote)
            require(public["revision"] == revision and public["draft"] == draft, "Public final differs from primary")
            require(public["protected_fields"] == protection, "Protected-field audit differs")
            if slot["group"] == "PATCH" and draft is not None:
                require(protection["unchanged"] and protection["before_sha256"] == protection["after_sha256"],
                        "PATCH changed a protected field")
            if draft:
                clauses = [draft["object"]]
                for rule in draft["rules"]:
                    clauses.extend([rule["action"], *rule["exceptions"]])
                    if rule["condition"] is not None:
                        clauses.append(rule["condition"])
                quote_count += sum(len(c["evidence"]) for c in clauses)
        related = [s for s in plan["slots"] if s["seed_id"] == seed["seed_id"]]
        require(len(related) == 4, "Shared-check replication count differs")
        if bound:
            for repeat in (1, 2):
                pair = [s for s in related if s["repeat"] == repeat]
                inputs = [expected_requests[s["slot_id"]][0][1] for s in pair]
                require(len(inputs) == 2 and inputs[0] == inputs[1], "Arms receive different source/check content")

    requests, audit, seen = [], [], set()
    buckets = {"SHARED_CHECK": [], "FULL": [], "PATCH": []}
    for primary_id, (expected, bucket, seed_id) in expected_requests.items():
        primary_path = f.archive / (primary_id + ".json")
        primary = m.read(primary_path) if primary_path.exists() else None
        for suffix in ("", "-retry1"):
            rid = primary_id + suffix
            path = f.archive / (rid + ".json")
            intent_path = f.archive / (rid + ".intent.json")
            require(not intent_path.exists() or path.exists(), "Unresolved paid intent remains")
            if not path.exists():
                continue
            row = m.read(path)
            require(row["request_id"] == rid, "Archived request ID differs")
            if suffix:
                require(primary and primary["status"] == "request_failed" and primary.get("error_type") in m.RETRY_ERRORS,
                        "Retry not justified by primary network fault")
            intent = m.read(intent_path) if intent_path.exists() else None
            validate_request(row, intent, expected, config)
            payload = json.loads(row["input"]["messages"][1]["content"])
            expected_keys = {"source_windows", "seed_draft"} | ({"source_check"} if bucket != "SHARED_CHECK" else set())
            require(set(payload) == expected_keys, "Non-source metadata entered model input")
            seen.add(path.name)
            if intent_path.exists():
                seen.add(intent_path.name)
            requests.append(row)
            buckets[bucket].append(row)
            audit.append({"request_id": rid, "seed_id": seed_id, "bucket": bucket,
                          "request_sha256": file_hash(path), "input_matches_freeze": True,
                          "intent_matches_response": intent is not None,
                          "status": row["status"], "supplementary_retry": bool(suffix),
                          "response_model": row.get("response_model"), "finish_reason": row.get("finish_reason")})
    require({p.name for p in f.archive.glob("*.json")} == seen, "Unexpected/unresolved archive files")
    for key, value in (("actual_model_requests", sum(r.get("actual_model_requests", 0) for r in requests)),
                       ("known_tokens", sum(r["usage"]["total_tokens"] for r in requests if r.get("usage"))),
                       ("unknown_usage_requests", sum(r.get("actual_model_requests", 0) for r in requests if not r.get("usage")))):
        require(summary[key] == value, "Public usage total differs: " + key)
    require(costs["cost"] == billing_cost(requests, m.runtime_base.RATES), "Total cost differs from usage")
    for name, values in buckets.items():
        require(costs["per_bucket"][name]["cost"] == billing_cost(values, m.runtime_base.RATES), "Bucket cost differs")

    ledger, actors = ledger_readonly(f.ledger)
    admitted = {r["request_id"]: r for r in requests if r["status"] != "not_run_budget"}
    require({r["request_id"] for r in ledger} == set(admitted), "Ledger IDs differ from admitted archives")
    for row in ledger:
        saved = admitted[row["request_id"]]
        require(row["actual_calls"] == saved["actual_model_requests"] and row["status"] == saved["status"],
                "Ledger outcome differs from actual archive")
        expected_tokens = saved["usage"]["total_tokens"] if saved.get("usage") else None
        require(row["reported_tokens"] == expected_tokens and row["charged_tokens"] == saved["charged_tokens"],
                "Ledger usage differs from archived usage")
    require(actors == 0, "Auxiliary formation recorded as Agent episode")
    databases = m.read(f.out / "baseline.public.json")["root_databases"]
    for db in databases:
        require(file_hash(ROOT / db["path"]) == db["sha256"], "Root database changed: " + db["path"])
    f.verify()
    ledger_result = {"at": utc_now(), "read_only_connection": True, "agent_runs": {"actor": actors},
                     "reserved_requests": len(ledger), "actual_requests": sum(r["actual_calls"] for r in ledger),
                     "known_reported_tokens": sum(r["reported_tokens"] or 0 for r in ledger),
                     "unknown_usage_requests": sum(r["reported_tokens"] is None for r in ledger),
                     "charged_tokens": sum(r["charged_tokens"] for r in ledger),
                     "statuses": {s: sum(r["status"] == s for r in ledger) for s in sorted({r["status"] for r in ledger})},
                     "limits": m.LIMITS, "model_cost_money": None, "account_bill_verified": False}
    receipt = {"at": utc_now(), "records": audit, "frozen_files_verified": len(m.read(f.out / "freeze.public.json")["files"]),
               "all_frozen_files_match": True, "registered_source_windows_verified": source_windows,
               "accepted_quote_count": quote_count, "same_sources_and_checks_across_groups": True,
               "first_attempt_primary_chain_verified": True, "ledger_intent_response_reconciled": True,
               "root_databases_unchanged": len(databases), "evaluator_content_in_model_input": False,
               "semantic_correctness_established": False, "published_cards": 0, "complete_agent_runs": 0,
               "costs_are_usage_estimates_not_account_bill": True}
    write_new(f.out / "source-audit.public.json", receipt)
    write_new(f.out / "ledger.final.public.json", ledger_result)
    print(json.dumps({"audited_request_records": len(audit), "actual_requests": summary["actual_model_requests"],
                      "known_tokens": summary["known_tokens"], "source_windows": source_windows,
                      "source_quotes": quote_count, "root_databases_unchanged": len(databases)}))


if __name__ == "__main__":
    main()
