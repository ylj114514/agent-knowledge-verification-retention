"""Controlled receipts validate UI boundaries; these are not model results."""
import copy
import json
import sqlite3
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from enterprise_agent import workflow_draft_intake_ui as ui


def artifact():
    row = {"slot_id": "fixture-r1-DRAFT", "knowledge_id": "k-fixture", "version": 1,
           "status": "draft", "import_status": "imported", "restarted_read_status": "same_draft",
           "formal_search_status": "excluded", "publish_status": "blocked", "reason_codes": ["pending_semantics"]}
    return {"schema_version": "workflow-draft-intake-public-v1", "status": "completed",
            "kind": "engineering_demo", "model_requests": 0, "published_cards": 0,
            "official_task_accuracy": None, "database_scope": "isolated_snapshot", "records": [row]}


def save(root, value):
    path = root / ui.PUBLIC
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def app(root):
    return AppTest.from_string("from enterprise_agent.workflow_draft_intake_ui import render_workflow_draft_intake\n"
                               f"render_workflow_draft_intake({str(root)!r})").run(timeout=15)


def texts(at):
    return "\n".join(str(x.value) for name in ("info", "warning", "caption", "markdown", "code") for x in getattr(at, name))


@pytest.fixture(autouse=True)
def no_database(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Read-only UI must not open a database")
    monkeypatch.setattr(sqlite3, "connect", forbidden)


def test_missing_is_not_run_no_writes_or_buttons(tmp_path):
    at = app(tmp_path)
    assert not at.exception and not at.button
    assert "尚未运行" in texts(at)
    assert not list(tmp_path.rglob("*"))


def test_completed_receipt_is_engineering_only(tmp_path):
    path = save(tmp_path, artifact())
    before = path.read_bytes()
    at = app(tmp_path)
    assert not at.exception and not at.button
    assert [m.value for m in at.metric] == ["1", "1 / 1", "0", "0"]
    assert "不等于经验正确" in texts(at)
    assert path.read_bytes() == before


def test_reimport_does_not_inflate_card_count(tmp_path):
    value = artifact()
    row = copy.deepcopy(value["records"][0])
    row["import_status"] = "deduplicated"
    value["records"].append(row)
    save(tmp_path, value)
    at = app(tmp_path)
    assert not at.exception and at.metric[0].value == "1" and at.metric[1].value == "2 / 2"


def test_partial_does_not_count_pending_or_failed_as_pass(tmp_path):
    value = artifact()
    value["status"] = "partial"
    value["records"][0]["restarted_read_status"] = "not_run"
    value["records"][0]["publish_status"] = "failed"
    save(tmp_path, value)
    at = app(tmp_path)
    assert not at.exception and at.metric[1].value == "0 / 1"
    assert "部分完成" in texts(at)


def test_rejected_has_no_fabricated_draft(tmp_path):
    value = artifact()
    row = value["records"][0]
    row.update(knowledge_id=None, version=None, status=None, import_status="rejected",
               restarted_read_status="not_run", formal_search_status="not_run", publish_status="not_run")
    save(tmp_path, value)
    at = app(tmp_path)
    assert not at.exception and at.metric[0].value == "0" and at.metric[1].value == "0 / 1"


@pytest.mark.parametrize("field,value", [
    ("model_requests", 1), ("published_cards", 1), ("official_task_accuracy", 1.0),
    ("database_scope", "production"), ("kind", "live_agent"), ("secret", "DO_NOT_DISPLAY"),
])
def test_wrong_top_boundary_is_rejected(tmp_path, field, value):
    data = artifact()
    data[field] = value
    save(tmp_path, data)
    at = app(tmp_path)
    assert not at.exception and len(at.warning) == 1 and not at.metric
    assert "DO_NOT_DISPLAY" not in texts(at)


@pytest.mark.parametrize("field,value", [
    ("status", "published"), ("version", True), ("publish_status", "approved"),
    ("restarted_read_status", "not_run"), ("knowledge_id", "../runtime/private"),
    ("reason_codes", ["PRIVATE quoted text or secret"]), ("body", "DO_NOT_DISPLAY"),
])
def test_invalid_card_or_completion_is_rejected(tmp_path, field, value):
    data = artifact()
    data["records"][0][field] = value
    save(tmp_path, data)
    at = app(tmp_path)
    assert not at.exception and len(at.warning) == 1 and not at.metric
    assert "DO_NOT_DISPLAY" not in texts(at)


def test_unknown_extra_labels_never_render(tmp_path):
    value = artifact()
    value["answers"] = {"standard_answer": "DO_NOT_DISPLAY"}
    save(tmp_path, value)
    at = app(tmp_path)
    assert not at.exception and len(at.warning) == 1
    assert "DO_NOT_DISPLAY" not in texts(at)


def test_duplicate_json_and_nonfinite_rejected(tmp_path):
    path = save(tmp_path, artifact())
    path.write_text('{"status":"completed","status":"partial"}', encoding="utf-8")
    with pytest.raises(ValueError):
        ui._read_public(tmp_path)
    path.write_text('{"cost":NaN}', encoding="utf-8")
    with pytest.raises(ValueError):
        ui._read_public(tmp_path)


def test_only_fixed_public_receipt_is_read(tmp_path, monkeypatch):
    path = save(tmp_path, artifact())
    opened = []
    original = Path.open
    def track(self, *args, **kwargs):
        opened.append(self.resolve())
        return original(self, *args, **kwargs)
    monkeypatch.setattr(Path, "open", track)
    assert ui._read_public(tmp_path)["status"] == "completed"
    assert opened == [path.resolve()]


def test_linked_archive_rejected(tmp_path, monkeypatch):
    path = save(tmp_path, artifact())
    original = Path.is_symlink
    monkeypatch.setattr(Path, "is_symlink", lambda self: self == path or original(self))
    with pytest.raises(ValueError):
        ui._read_public(tmp_path)


def test_empty_completed_not_success(tmp_path):
    value = artifact()
    value["records"] = []
    save(tmp_path, value)
    at = app(tmp_path)
    assert not at.exception and len(at.warning) == 1 and not at.metric
