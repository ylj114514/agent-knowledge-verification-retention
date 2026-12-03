"""Controlled engineering fixtures only; these are not public benchmark scores."""
import importlib.util
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/demo_workflow_draft_intake.py"
SPEC = importlib.util.spec_from_file_location("workflow_intake_demo", SCRIPT)
demo = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(demo)


def test_sqlite_snapshot_preserves_source_and_has_independent_writes(tmp_path):
    source, target = tmp_path / "original.sqlite3", tmp_path / "snapshot.sqlite3"
    with sqlite3.connect(source) as db:
        db.execute("CREATE TABLE fixture(value TEXT)")
        db.execute("INSERT INTO fixture VALUES ('engineering fixture')")
    before = demo.digest(source)
    demo.snapshot_database(source, target)
    with sqlite3.connect(target) as db:
        assert db.execute("SELECT value FROM fixture").fetchone()[0] == "engineering fixture"
        db.execute("INSERT INTO fixture VALUES ('isolated mutation')")
    with sqlite3.connect(source) as db:
        assert db.execute("SELECT count(*) FROM fixture").fetchone()[0] == 1
    assert demo.digest(source) == before
    with pytest.raises(FileExistsError):
        demo.snapshot_database(source, target)
    assert demo.digest(source) == before


def test_exclusive_receipt_write_preserves_previous_output(tmp_path):
    target = tmp_path / "intake.public.json"
    demo.write_new(target, {"old": "engineering fixture"})
    before = target.read_bytes()
    with pytest.raises(FileExistsError):
        demo.write_new(target, {"new": "must not replace"})
    assert target.read_bytes() == before


def test_existing_out_directory_is_allowed_but_own_output_is_not(tmp_path):
    (tmp_path / "ledger.public.json").write_text('{"model_requests":0}', encoding="utf-8")
    own = tmp_path / "intake.public.json"
    demo.guard_outputs([own])
    own.write_text("{}", encoding="utf-8")
    with pytest.raises(FileExistsError):
        demo.guard_outputs([own])
    assert json.loads((tmp_path / "ledger.public.json").read_text()) == {"model_requests": 0}


def test_rejection_code_never_contains_exception_body():
    secret = "restricted paragraph and ACL member"
    assert demo._error_code(PermissionError(secret)) == "permission_denied"
    assert demo._error_code(ValueError(secret)) == "intake_validation_rejected"
    assert secret not in json.dumps(demo._blank_record("engineering-slot"))


def test_cli_without_explicit_execution_leaves_root_unchanged(tmp_path):
    result = subprocess.run([sys.executable, str(SCRIPT), "--root", str(tmp_path)],
                            capture_output=True, text=True, check=False)
    assert result.returncode == 2
    assert "--run-engineering-demo" in result.stderr
    assert not list(tmp_path.iterdir())


def test_cli_rerun_refuses_before_archive_or_database_access(tmp_path):
    output = tmp_path / "artifacts/memory_research/mr-v11" / demo.DAY / "intake.public.json"
    demo.write_new(output, {"retained": "engineering fixture prior receipt"})
    before = output.read_bytes()
    result = subprocess.run([sys.executable, str(SCRIPT), "--root", str(tmp_path),
                             "--run-engineering-demo"], capture_output=True, text=True,
                            check=False)
    assert result.returncode != 0
    assert "Demo output exists" in result.stderr
    assert output.read_bytes() == before
    assert not (tmp_path / "runtime").exists()


def test_fresh_child_rejects_extra_payload_fields(tmp_path, monkeypatch):
    def fixture_process(*args, **kwargs):
        return subprocess.CompletedProcess(args, 0,
            json.dumps({"ok": True, "knowledge_id": "fixture-id", "version": 1,
                        "status": "draft", "card_sha256": "fixture-hash",
                        "body": "restricted fixture paragraph"}), "")

    monkeypatch.setattr(demo.subprocess, "run", fixture_process)
    result = demo._fresh_read(tmp_path, tmp_path, "fixture-id", "local_student",
                              ["fixture-source"], tmp_path / "fixture.sqlite3", 0)
    assert result == {"ok": False, "reason_code": "fresh_process_receipt_invalid"}
    assert "restricted fixture" not in json.dumps(result)
