"""Injected execution receipts test UI isolation, not live task performance."""
import copy
import json
import sqlite3
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from enterprise_agent import workflow_scope_ui as ui


def artifact():
    records = [{"slot_id": f"r1-{source}-CRITIQUE-s2-r{repeat}-{group}",
                "source_id": source, "group": group, "repeat": repeat,
                "qa_planned": 7, "qa_completed": 7, "qa_bound": 7,
                "final_status": "completed", "final_bound": True, "semantic_status": "pending"}
               for source in sorted(ui.SOURCES) for repeat in (1, 2) for group in ui.GROUPS]
    groups = [{"group": name, "qa_planned": 70, "qa_completed": 70, "qa_bound": 70,
               "final_planned": 10, "final_completed": 10, "final_bound": 10,
               "actual_requests": 80, "known_tokens": 12345, "unknown_usage_requests": 0,
               "estimated_known_cost_cny": 0.0123, "elapsed_seconds": 50.0} for name in ui.GROUPS]
    return {"schema_version": "workflow-scope-ui-v1", "status": "completed",
            "kind": "historical_development_replay", "source_count": 5, "repeats": 2,
            "official_task_accuracy": None, "complete_agent_runs": 0, "published_cards": 0,
            "groups": groups, "records": records}


def save(root, value, name=None):
    path = root / (ui.PUBLIC if name is None else ui.PUBLIC.parent / name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def app(root):
    return AppTest.from_string("from enterprise_agent.workflow_scope_ui import render_workflow_scope_check\n"
                               f"render_workflow_scope_check({str(root)!r})").run(timeout=15)


def texts(at):
    return "\n".join(str(x.value) for name in ("info", "warning", "caption", "markdown") for x in getattr(at, name))


@pytest.fixture(autouse=True)
def no_database(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Read-only result UI must not open any database")
    monkeypatch.setattr(sqlite3, "connect", forbidden)


def test_missing_does_not_claim_run_or_write(tmp_path):
    at = app(tmp_path)
    assert not at.exception and not at.button and not at.dataframe
    assert "尚无公开回执" in texts(at)
    assert not list(tmp_path.rglob("*"))


def test_completed_is_pending_semantics_no_writes(tmp_path):
    path = save(tmp_path, artifact())
    before = path.read_bytes()
    at = app(tmp_path)
    assert not at.exception and not at.button and len(at.dataframe) == 2
    assert "语义尚待" in texts(at) and "不是新官方测试" in texts(at)
    assert "completed都不证明经验有效" in texts(at)
    assert set(at.dataframe[0].value["语义正确性"]) == {"待原文核查"}
    assert path.read_bytes() == before


def test_partial_unknown_cost_and_unrun_preserved(tmp_path):
    data = artifact()
    data["status"] = "partial"
    row, group = data["records"][0], data["groups"][0]
    row.update(qa_completed=6, qa_bound=6, final_status="not_run", final_bound=False)
    group.update(qa_completed=69, qa_bound=69, final_completed=9, final_bound=9,
                 actual_requests=79, unknown_usage_requests=1)
    save(tmp_path, data)
    at = app(tmp_path)
    assert not at.exception and "部分完成" in texts(at)
    assert at.dataframe[0].value.iloc[0]["已知部分估费/元"].startswith("≥")
    assert "未运行" in list(at.dataframe[1].value["最终输出"])


@pytest.mark.parametrize("field,value", [
    ("official_task_accuracy", 0.99), ("published_cards", 1), ("complete_agent_runs", 20),
    ("source_count", 20), ("repeats", True), ("kind", "official_test"),
    ("labels", "DO_NOT_DISPLAY"),
])
def test_top_boundary_or_evaluator_content_rejected(tmp_path, field, value):
    data = artifact()
    data[field] = value
    save(tmp_path, data)
    at = app(tmp_path)
    assert not at.exception and len(at.warning) == 1 and not at.dataframe
    assert "DO_NOT_DISPLAY" not in texts(at)


@pytest.mark.parametrize("field,value", [
    ("qa_planned", 69), ("qa_completed", 68), ("final_bound", 9), ("actual_requests", 1),
    ("known_tokens", True), ("estimated_known_cost_cny", -1), ("elapsed_seconds", "unknown"),
    ("unknown_usage_requests", 81), ("extra", "DO_NOT_DISPLAY"),
])
def test_group_inconsistency_rejected(tmp_path, field, value):
    data = artifact()
    data["groups"][0][field] = value
    save(tmp_path, data)
    with pytest.raises(ValueError):
        ui._read_public(tmp_path)


@pytest.mark.parametrize("field,value", [
    ("slot_id", "../runtime/private"), ("source_id", "t123456"), ("repeat", True),
    ("qa_bound", 8), ("final_status", "not_run"), ("semantic_status", "supported"),
    ("answer", "DO_NOT_DISPLAY"),
])
def test_row_content_or_unearned_semantics_rejected(tmp_path, field, value):
    data = artifact()
    data["records"][0][field] = value
    save(tmp_path, data)
    with pytest.raises(ValueError):
        ui._read_public(tmp_path)


def test_no_missing_or_duplicate_slots(tmp_path):
    data = artifact()
    data["records"].pop()
    save(tmp_path, data)
    with pytest.raises(ValueError):
        ui._read_public(tmp_path)
    data = artifact()
    data["records"][1] = copy.deepcopy(data["records"][0])
    save(tmp_path, data)
    with pytest.raises(ValueError):
        ui._read_public(tmp_path)


def test_duplicate_or_nonfinite_json_rejected(tmp_path):
    path = save(tmp_path, artifact())
    for text in ('{"status":"completed","status":"partial"}', '{"cost":NaN}'):
        path.write_text(text, encoding="utf-8")
        with pytest.raises(ValueError):
            ui._read_public(tmp_path)


def test_only_fixed_public_files_read_latest_checkpoint(tmp_path, monkeypatch):
    initial = save(tmp_path, artifact())
    later_data = artifact()
    later_data["groups"][0]["estimated_known_cost_cny"] = 0.5
    later = save(tmp_path, later_data, "ui-summary-checkpoint-20261203T190000000001.public.json")
    opened, original = [], Path.open
    def tracked(self, *args, **kwargs):
        opened.append(self.resolve())
        return original(self, *args, **kwargs)
    monkeypatch.setattr(Path, "open", tracked)
    assert ui._read_public(tmp_path)["groups"][0]["estimated_known_cost_cny"] == 0.5
    assert opened == [initial.resolve(), later.resolve()]


def test_bad_latest_not_silently_replaced_with_old_success(tmp_path):
    save(tmp_path, artifact())
    save(tmp_path, {"bad": "DO_NOT_DISPLAY"}, "ui-summary-checkpoint-20261203T190000000001.public.json")
    at = app(tmp_path)
    assert not at.exception and len(at.warning) == 1 and not at.dataframe
    assert "DO_NOT_DISPLAY" not in texts(at)


def test_linked_or_oversized_archive_rejected(tmp_path, monkeypatch):
    path = save(tmp_path, artifact())
    original = Path.is_symlink
    with monkeypatch.context() as change:
        change.setattr(Path, "is_symlink", lambda self: self == path or original(self))
        with pytest.raises(ValueError):
            ui._read_public(tmp_path)
    path.write_bytes(b" " * (4 * 1024 * 1024 + 1))
    with pytest.raises(ValueError):
        ui._read_public(tmp_path)
