"""Replay archived workflow drafts into an isolated SQLite snapshot; never call a model."""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

DAY = "20261202-draft-intake-v1"
ARCHIVE = Path("artifacts/memory_research/mr-v11/20261201-factored-check-v1/formation.public.json")


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def value_digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":")).encode()).hexdigest()


def write_new(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def guard_outputs(paths):
    if any(Path(path).exists() for path in paths):
        raise FileExistsError("Demo output exists; choose a separately planned experiment version")


def snapshot_database(source, destination):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if not source.is_file() or source == destination:
        raise ValueError("Expected a separate existing production SQLite source")
    guard_outputs([destination])
    destination.parent.mkdir(parents=True, exist_ok=True)
    # The source connection is read only; SQLite backup includes committed WAL data.
    with destination.open("xb"):
        pass
    with sqlite3.connect(source.as_uri() + "?mode=ro", uri=True) as original:
        with sqlite3.connect(destination) as isolated:
            original.backup(isolated)


def original_database_hashes(root):
    runtime = Path(root) / "runtime"
    return {p.name: digest(p) for p in sorted(runtime.glob("*.sqlite3*")) if p.is_file()}


def _blank_record(slot):
    return {"slot_id": slot, "knowledge_id": None, "version": None, "status": None,
            "import_status": "not_run", "restarted_read_status": "not_run",
            "formal_search_status": "not_run", "publish_status": "not_run",
            "reason_codes": []}


def _error_code(error):
    # Do not export exception messages, which may contain source content or ACL details.
    if isinstance(error, PermissionError):
        return "permission_denied"
    if isinstance(error, ValueError):
        return "intake_validation_rejected"
    if isinstance(error, OSError):
        return "io_error"
    return "unexpected_engineering_error"


def read_child(request_path):
    """A fresh interpreter reads one real saved draft; emit no draft or ACL text."""
    from enterprise_agent.workflow_draft_intake import read_import

    request = json.loads(Path(request_path).read_text(encoding="utf-8"))
    try:
        result = read_import(request["root"], request["knowledge_id"],
                             actor_id=request["actor_id"], readable_ids=request["readable_ids"],
                             db_path=request["db_path"])
        card = result["card"]
        receipt = {"ok": True, "knowledge_id": result["knowledge_id"],
                   "version": result["version"], "status": result["status"],
                   "card_sha256": value_digest(card)}
    except Exception as error:
        receipt = {"ok": False, "reason_code": _error_code(error)}
    print(json.dumps(receipt, ensure_ascii=False))
    return 0 if receipt["ok"] else 1


def _fresh_read(root, runtime, knowledge_id, actor_id, readable_ids, db_path, number):
    request_path = runtime / f"restart-{number:02d}.private.json"
    write_new(request_path, {"root": str(root), "knowledge_id": knowledge_id,
                            "actor_id": actor_id, "readable_ids": readable_ids,
                            "db_path": str(db_path)})
    process = subprocess.run([sys.executable, str(Path(__file__).resolve()),
                              "--read-child", str(request_path)], cwd=root,
                             capture_output=True, text=True, timeout=60, check=False)
    # stderr is intentionally not exported; it might contain restricted paths or content.
    if process.returncode != 0:
        return {"ok": False, "reason_code": "fresh_process_read_failed"}
    try:
        result = json.loads(process.stdout)
        keys = {"ok", "knowledge_id", "version", "status", "card_sha256"}
        if set(result) != keys:
            raise ValueError("Unexpected child receipt")
        return result
    except (ValueError, TypeError):
        return {"ok": False, "reason_code": "fresh_process_receipt_invalid"}


def _check_saved(root, runtime, card, actor_id, readable_ids, db_path, number):
    from enterprise_agent.knowledge_store import KnowledgeStore
    from enterprise_agent.workflow_draft_intake import read_import

    checks = {}
    child = _fresh_read(root, runtime, card["knowledge_id"], actor_id, readable_ids,
                        db_path, number)
    checks["fresh_process"] = child
    checks["restart_same_draft"] = bool(
        child.get("ok") and child["knowledge_id"] == card["knowledge_id"]
        and child["version"] == card["version"] and child["status"] == "draft"
        and child["card_sha256"] == value_digest(card))
    try:
        read_import(root, card["knowledge_id"], actor_id=actor_id, readable_ids=[],
                    db_path=db_path)
        checks["source_permission_narrowing"] = {"denied": False, "payload_returned": True}
    except PermissionError:
        checks["source_permission_narrowing"] = {"denied": True, "payload_returned": False}
    store = KnowledgeStore(root, db_path=db_path, audit_db_path=runtime / "audit.sqlite3")
    context = {"task_types": ["workflow_rule_verification"],
               "doc_ids": [dep["doc_id"] for dep in card["dependencies"]]}
    found = store.search("Workflow proposal", context, actor_id, limit=20)
    excluded = next((x for x in found["excluded"]
                     if x["knowledge_id"] == card["knowledge_id"]), None)
    checks["formal_search_excluded"] = bool(
        all(x["knowledge_id"] != card["knowledge_id"] for x in found["results"])
        and excluded and "status_draft" in excluded["reasons"])
    # No review action, fake reviewer identity or fabricated supports decision.
    try:
        store.validator.validate_publication(card, {})
        checks["missing_validation_blocked"] = False
    except ValueError:
        checks["missing_validation_blocked"] = True
    source_blockers = []
    for dependency in card["dependencies"]:
        try:
            store.validator.source(dependency["doc_id"], dependency["source_version"])
            source_blockers.append(False)
        except ValueError:
            source_blockers.append(True)
    checks["workflow_source_adapter_blocked"] = bool(source_blockers and all(source_blockers))
    checks["publication_check_boundary"] = (
        "validate_publication rejected empty validation before source checks; "
        "validator.source independently rejected workflow dependencies; no review was attempted")
    return checks


def run_demo(root):
    from enterprise_agent.workflow_draft_intake import import_workflow_draft

    root = Path(root).resolve()
    output = root / "artifacts/memory_research/mr-v11" / DAY
    runtime = root / "runtime/memory_research/mr-v11" / DAY
    db_path = runtime / "knowledge.snapshot.sqlite3"
    public_path, checks_path = output / "intake.public.json", output / "verification.public.json"
    started = runtime / "demo.started.json"
    # Root-owned baseline and ledger may already exist. Never overwrite either.
    guard_outputs([db_path, public_path, checks_path, started])
    archive_path = root / ARCHIVE
    archive = json.loads(archive_path.read_text(encoding="utf-8"))
    slots = archive["records"]
    if len(slots) != 20 or len({x["slot_id"] for x in slots}) != 20:
        raise ValueError("Expected all 20 fixed archived slots; no selection is permitted")
    readable_ids = sorted({x["source_id"] for x in slots})
    actor_id = "local_student"
    before = original_database_hashes(root)
    write_new(started, {"kind": "engineering_demo", "model_requests": 0,
                        "started_at_utc": datetime.now(timezone.utc).isoformat(),
                        "archive_sha256": digest(archive_path), "planned_slots": 20,
                        "original_database_hashes": before})
    snapshot_database(root / "runtime/knowledge.sqlite3", db_path)
    snapshot_initial = digest(db_path)
    records, validations = [], []
    all_ok = True
    for number, slot in enumerate(slots):
        row = _blank_record(slot["slot_id"])
        expected_candidate = slot.get("draft") is not None
        verification = {"slot_id": slot["slot_id"], "archived_candidate_available": expected_candidate}
        try:
            result = import_workflow_draft(root, slot["slot_id"], actor_id=actor_id,
                                           readable_ids=readable_ids, db_path=db_path)
            card = result["card"]
            row.update(knowledge_id=result["knowledge_id"], version=result["version"],
                       status=result["status"],
                       import_status="imported" if result["saved"] else "deduplicated")
            again = import_workflow_draft(root, slot["slot_id"], actor_id=actor_id,
                                          readable_ids=readable_ids, db_path=db_path)
            verification["idempotent"] = bool(
                not again["saved"] and again["knowledge_id"] == result["knowledge_id"]
                and again["version"] == result["version"]
                and value_digest(again["card"]) == value_digest(card))
            checks = _check_saved(root, runtime, card, actor_id, readable_ids, db_path, number)
            verification.update(checks)
            row["restarted_read_status"] = "same_draft" if checks["restart_same_draft"] else "failed"
            row["formal_search_status"] = "excluded" if checks["formal_search_excluded"] else "failed"
            blocked = checks["missing_validation_blocked"] and checks["workflow_source_adapter_blocked"]
            row["publish_status"] = "blocked" if blocked else "failed"
            verification["passed"] = bool(expected_candidate and result["status"] == "draft"
                and verification["idempotent"] and checks["restart_same_draft"]
                and checks["formal_search_excluded"] and blocked
                and checks["source_permission_narrowing"]["denied"])
            row["reason_codes"] = ["unpublished_draft_only", "workflow_publication_unsupported",
                                   "semantics_and_transfer_not_validated"]
        except Exception as error:
            if row["knowledge_id"] is None:
                row["import_status"] = "rejected"
            row["reason_codes"].append(_error_code(error))
            verification["passed"] = bool(not expected_candidate and isinstance(error, ValueError)
                                           and str(error) == "workflow_final_candidate_not_generated"
                                           and row["knowledge_id"] is None)
            verification["error_type"] = type(error).__name__
            if not expected_candidate and str(error) == "workflow_final_candidate_not_generated":
                row["reason_codes"].append("archived_final_not_generated")
        all_ok = all_ok and verification["passed"]
        records.append(row)
        validations.append(verification)
    after = original_database_hashes(root)
    originals_unchanged = before == after
    all_ok = all_ok and originals_unchanged
    public = {"schema_version": "workflow-draft-intake-public-v1",
              "status": "completed" if all_ok else "partial", "kind": "engineering_demo",
              "model_requests": 0, "published_cards": 0, "official_task_accuracy": None,
              "database_scope": "isolated_snapshot", "records": records}
    verification = {"schema_version": "workflow-draft-intake-engineering-checks-v1",
                    "model_requests": 0, "agent_runs": 0, "tokens": 0,
                    "effectiveness_claim": False, "independent_human_review": False,
                    "reviewer_kind": "development_assistant_and_program_checks",
                    "database_scope": "isolated_snapshot", "archive_sha256": digest(archive_path),
                    "snapshot_initial_sha256": snapshot_initial,
                    "snapshot_final_sha256": digest(db_path),
                    "original_database_hashes_before": before,
                    "original_database_hashes_after": after,
                    "original_databases_unchanged": originals_unchanged,
                    "records": validations, "checks_passed": all_ok,
                    "fixed_slots": 20,
                    "boundary": "Engineering replay of existing model outputs, not new public benchmark capability scores. No review action or publication."}
    write_new(checks_path, verification)
    write_new(public_path, public)
    print(json.dumps({"status": public["status"], "receipt": str(public_path),
                      "fixed_slots": 20, "model_requests": 0}, ensure_ascii=False))
    return 0 if all_ok else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--run-engineering-demo", action="store_true")
    parser.add_argument("--read-child", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.read_child:
        return read_child(args.read_child)
    if not args.run_engineering_demo:
        parser.error("Explicit --run-engineering-demo is required; no model calls are involved")
    return run_demo(args.root.resolve())


if __name__ == "__main__":
    raise SystemExit(main())
