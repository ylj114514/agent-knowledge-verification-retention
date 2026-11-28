"""Controlled engineering fixtures, never online or public-benchmark scores."""

import copy
import ipaddress
import json
import socket
import sqlite3
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from enterprise_agent.workflow_revision_ui import PUBLIC, _read_public, _validate_public
from enterprise_agent.workflow_rule_schema_v2 import bind_draft


@pytest.fixture(autouse=True)
def no_database_or_external_network(monkeypatch):
    original = socket.socket.connect

    def forbidden(*args, **kwargs):
        raise AssertionError("Replay cannot access database or external network")

    def local_only(connection, address):
        if isinstance(address, tuple):
            try:
                if ipaddress.ip_address(address[0]).is_loopback:
                    return original(connection, address)
            except ValueError:
                pass
        forbidden()

    monkeypatch.setattr(sqlite3, "connect", forbidden)
    monkeypatch.setattr(socket.socket, "connect", local_only)


def artifact():
    text = "Engineering fixture: inspect original conditions."
    clause = {"text": "Engineering proposed step, not verified.", "evidence": [{"source_id": "fixture", "quote": text}]}
    window = {"source_id": "fixture", "trajectory_id": "t000061", "state_index": 3,
              "field": "accessibility_tree", "char_start": 0, "char_end": len(text),
              "source_hash": "a" * 64, "source_version": "engineering-only", "text": text}
    payload = {"object": clause, "rules": [{"condition": clause, "action": clause, "exceptions": []}],
               "method_steps": ["Engineering step."], "not_established": ["Not verified."]}
    records = []
    for group in ("DIRECT", "CRITIQUE"):
        slot = f"r1-t000061-{group}"
        draft = bind_draft(payload, [window], lambda _: {"source_integrity": True, "status": "matched"}, formation_id=f"{slot}-s2")

        def stage(step):
            return {"request_id": f"{slot}-s{step}", "status": "completed",
                    "validation_status": "source_bound_semantics_pending", "error_type": None}
        records.append({"slot_id": slot, "source_id": "t000061", "group": group, "repeat": 1,
                        "stage1": stage(1), "stage2": stage(2), "final_request_id": f"{slot}-s2",
                        "request_id": f"{slot}-s2", "status": "completed", "binding_status": "source_bound_semantics_pending",
                        "error_type": None, "draft": draft,
                        "usage": {"prompt_tokens": 2, "completion_tokens": 1, "total_tokens": 3}})
    row = copy.deepcopy(records[1])
    row.update({"slot_id": "r2-t000061-CRITIQUE", "repeat": 2, "status": "not_run_due_to_stage1",
                "draft": None, "binding_status": "not_run", "usage": None, "error_type": "FixtureError",
                "request_id": None, "final_request_id": None,
                "stage1": {"request_id": "r2-t000061-CRITIQUE-s1", "status": "request_failed", "validation_status": "not_run", "error_type": "FixtureError"},
                "stage2": {"request_id": None, "status": "not_run_due_to_stage1", "validation_status": "not_run", "error_type": None}})
    records.append(row)
    return {"schema_version": "workflow-source-revision-public-v1", "status": "partial", "slots_planned": 20,
            "records": records, "known_tokens": 12, "actual_model_requests": 5, "unknown_usage_requests": 1,
            "estimated_known_cost_cny": None, "official_task_accuracy": None, "published_cards": 0,
            "complete_agent_runs": 0, "semantic_review": []}


def write(root, value):
    target = root / PUBLIC
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(value), encoding="utf-8")
    return target


def page(root):
    return AppTest.from_string("from pathlib import Path\n"
                               "from enterprise_agent.workflow_revision_ui import render_workflow_source_revision\n"
                               f"render_workflow_source_revision(Path({str(root)!r}))\n", default_timeout=20).run()


def shown(app):
    return "\n".join(str(e.value) for collection in (app.caption, app.markdown, app.text, app.info, app.error, app.metric, app.dataframe)
                     for e in collection)


def test_missing_is_not_run_without_writing(tmp_path):
    app = page(tmp_path)
    assert not app.exception and not app.metric and "尚未运行" in shown(app)
    assert list(tmp_path.iterdir()) == []


def test_replay_uses_only_public_file_keeps_failure_and_denominator(tmp_path, monkeypatch):
    target = write(tmp_path, artifact())
    before = target.read_bytes()
    original = Path.open
    opened = []

    def public_only(candidate, *args, **kwargs):
        if candidate.is_relative_to(tmp_path):
            assert candidate == target
            opened.append(candidate)
        return original(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "open", public_only)
    app = page(tmp_path)
    assert opened == [target] and not app.exception and not app.error and not app.success
    assert [m.value for m in app.metric] == ["5", "12", "1", "未知"]
    table = next(f.value for f in app.dataframe if "最终槽固定分母" in f.value.columns)
    assert list(table["最终槽固定分母"]) == [10, 10]
    assert list(table["第二步模型完成"]) == [1, 1]
    app.selectbox(key="mr11_revision_group").set_value("CRITIQUE").run()
    app.selectbox(key="mr11_revision_slot").set_value("r2-t000061-CRITIQUE").run()
    assert not app.exception and "FixtureError" in shown(app)
    assert "没有可展示的最终绑定草稿" in shown(app)
    assert "两步及实际重试" in shown(app) and "不是官方任务正确率" in shown(app)
    assert target.read_bytes() == before


@pytest.mark.parametrize("location", ["top", "row", "stage1", "stage2", "draft", "evidence", "usage"])
def test_unknown_fields_rejected_before_display(tmp_path, location):
    value = artifact()
    row = value["records"][0]
    target = {"top": value, "row": row, "stage1": row["stage1"], "stage2": row["stage2"],
              "draft": row["draft"], "evidence": row["draft"]["object"]["evidence"][0], "usage": row["usage"]}[location]
    target["answer"] = "HIDDEN_LABEL_SENTINEL"
    write(tmp_path, value)
    app = page(tmp_path)
    assert app.error and not app.exception and not app.metric
    assert "HIDDEN_LABEL_SENTINEL" not in shown(app)


@pytest.mark.parametrize("field,change", [("official_task_accuracy", 1), ("complete_agent_runs", 20),
                                          ("published_cards", 1), ("slots_planned", 4),
                                          ("estimated_known_cost_cny", float("nan"))])
def test_reject_effect_or_publication_claims(field, change):
    value = artifact()
    value[field] = change
    with pytest.raises(ValueError):
        _validate_public(value)


@pytest.mark.parametrize("change", ["duplicate", "foreign", "approved", "request", "completed", "review", "wrong_stage", "failed_intermediate", "wrong_formation"])
def test_slot_draft_and_review_boundaries(change):
    value = artifact()
    row = value["records"][0]
    if change == "duplicate":
        value["records"].append(copy.deepcopy(row))
    elif change == "foreign":
        row["draft"]["object"]["evidence"][0]["trajectory_id"] = "wrong"
    elif change == "approved":
        row["draft"]["publication_authorized"] = True
    elif change == "request":
        row["final_request_id"] = "different"
    elif change == "completed":
        row["stage2"]["status"] = "request_failed"
    elif change == "wrong_stage":
        row["stage1"]["request_id"] = "other-s1"
    elif change == "failed_intermediate":
        row["stage1"]["validation_status"] = "rejected"
    elif change == "wrong_formation":
        row["draft"]["formation_id"] = row["slot_id"]
    else:
        value["semantic_review"] = [{"slot_id": row["slot_id"], "reviewer_kind": "model",
                                     "status": "supported_with_limits", "findings": "Self assertion", "scope": "invalid"}]
    with pytest.raises(ValueError):
        _validate_public(value)


@pytest.mark.parametrize("content", ["null", "{", '{"status":1,"status":2}', "x" * (2 * 1024 * 1024 + 1)],
                         ids=["null", "malformed", "duplicate", "oversize"])
def test_damaged_reviewed_export_does_not_fallback(tmp_path, content):
    target = write(tmp_path, artifact())
    target.with_name("formation-reviewed.public.json").write_text(content, encoding="utf-8")
    app = page(tmp_path)
    assert not app.exception and app.error and not app.metric


@pytest.mark.parametrize("part", ["root", "directory", "file"])
@pytest.mark.parametrize("kind", ["is_symlink", "is_junction"])
def test_links_rejected_before_open(tmp_path, monkeypatch, part, kind):
    target = write(tmp_path, artifact())
    linked = {"root": tmp_path, "directory": target.parent, "file": target}[part]
    original = getattr(Path, kind, lambda _: False)
    monkeypatch.setattr(Path, kind, lambda p: p == linked or original(p), raising=False)

    def forbidden(*args, **kwargs):
        raise AssertionError("Linked artifact must not be opened")

    monkeypatch.setattr(Path, "open", forbidden)
    with pytest.raises(ValueError, match="Linked"):
        _read_public(tmp_path)


def test_reviewed_priority_and_assistant_scope(tmp_path):
    value = artifact()
    target = write(tmp_path, value)
    before = target.read_bytes()
    value["semantic_review"] = [{"slot_id": value["records"][0]["slot_id"], "reviewer_kind": "development_assistant",
                                 "status": "needs_revision", "findings": "Controlled fixture only.", "scope": "No task-effect proof."}]
    target.with_name("formation-reviewed.public.json").write_text(json.dumps(value), encoding="utf-8")
    app = page(tmp_path)
    assert not app.exception and not app.error
    table = next(frame.value for frame in app.dataframe if "reviewer_kind" in frame.value.columns)
    assert table.iloc[0]["status"] == "needs_revision"
    assert "不是模型批评、独立人工审核或发布许可" in shown(app)
    assert target.read_bytes() == before
