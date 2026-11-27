"""Controlled engineering UI fixtures; never public benchmark or online scores."""

import copy
import ipaddress
import json
import socket
import sqlite3
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from enterprise_agent.workflow_reference_ui import PUBLIC, _read_public, _validate_public
from enterprise_agent.workflow_rule_schema_v2 import bind_draft as bind_multi


@pytest.fixture(autouse=True)
def no_database_or_external_network(monkeypatch):
    original = socket.socket.connect

    def forbidden(*args, **kwargs):
        raise AssertionError("UI engineering check forbids database and external network")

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
    quote = "Engineering fixture only: if requested, inspect the condition."
    clause = {"text": "Engineering proposed clause, not a verified finding.",
              "evidence": [{"source_id": "fixture", "quote": quote}]}
    window = {"source_id": "fixture", "trajectory_id": "t000061", "state_index": 3,
              "field": "accessibility_tree", "char_start": 0, "char_end": len(quote),
              "source_hash": "a" * 64, "source_version": "engineering-only", "text": quote}
    shared = {"object": clause, "not_established": ["Engineering uncertainty."],
              "method_steps": ["Engineering proposed step; not executed."]}
    rule = {"condition": clause, "action": clause, "exceptions": []}
    records = []
    for group, binder, payload in (
            ("QUOTE", bind_multi, {**shared, "rules": [rule, copy.deepcopy(rule)]}),
            ("REF", bind_multi, {**shared, "rules": [rule, copy.deepcopy(rule)]})):
        slot = f"r1-t000061-{group}"
        draft = binder(payload, [window], lambda _: {"source_integrity": True, "status": "matched"},
                       formation_id=slot)
        records.append({"slot_id": slot, "source_id": "t000061", "group": group, "repeat": 1,
                        "status": "completed", "binding_status": "source_bound_semantics_pending",
                        "draft": draft, "error_type": None, "request_id": slot,
                        "usage": {"prompt_tokens": 2, "completion_tokens": 1, "total_tokens": 3}})
    records.append({"slot_id": "r2-t000061-REF", "source_id": "t000061", "group": "REF", "repeat": 2,
                    "status": "request_failed", "binding_status": "no_complete_draft", "draft": None,
                    "error_type": "FixtureTimeout", "request_id": "fixture-failure", "usage": None})
    return {"schema_version": "workflow-rule-formation-public-v1", "status": "partial", "slots_planned": 20,
            "records": records, "known_tokens": 6, "actual_model_requests": 3, "unknown_usage_requests": 1,
            "estimated_known_cost_cny": None, "official_task_accuracy": None, "published_cards": 0,
            "semantic_review": []}


def write(root, value):
    path = root / PUBLIC
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    return path


def page(root):
    return AppTest.from_string(
        "from pathlib import Path\n"
        "from enterprise_agent.workflow_reference_ui import render_workflow_reference_formation\n"
        f"render_workflow_reference_formation(Path({str(root)!r}))\n", default_timeout=20).run()


def shown(app):
    return "\n".join(str(element.value) for collection in
                     (app.caption, app.markdown, app.text, app.info, app.error, app.metric, app.dataframe, app.json)
                     for element in collection)


def test_missing_does_not_read_old_results_or_write(tmp_path):
    app = page(tmp_path)
    assert not app.exception and not app.error and not app.metric
    assert "尚未运行" in shown(app) and list(tmp_path.iterdir()) == []


def test_ui_both_formats_pending_failure_and_cost_are_not_fabricated(tmp_path, monkeypatch):
    path = write(tmp_path, artifact())
    before = path.read_bytes()
    original = Path.open
    opened = []

    def public_only(candidate, *args, **kwargs):
        if candidate.is_relative_to(tmp_path):
            assert candidate == path
            opened.append(candidate)
        return original(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "open", public_only)
    app = page(tmp_path)
    assert opened == [path]
    assert not app.exception and not app.error and not app.success
    assert [m.value for m in app.metric] == ["3", "6", "1", "未知"]
    assert "不是官方任务正确率" in shown(app)
    assert "引用一致不代表语义正确" in shown(app)
    app.selectbox(key="mr11_reference_group").set_value("REF").run()
    assert not app.exception
    table = next(frame.value for frame in app.dataframe if "规则" in frame.value.columns)
    assert len(table) == 2
    app.selectbox(key="mr11_reference_slot").set_value("r2-t000061-REF").run()
    assert not app.exception and "FixtureTimeout" in shown(app)
    assert "本槽没有可展示" in shown(app) and "Engineering proposed clause" not in shown(app)
    assert path.read_bytes() == before


@pytest.mark.parametrize("target", ["top", "record", "draft", "rule", "clause", "evidence", "usage"])
def test_extra_metadata_rejected_before_display(tmp_path, target):
    value = artifact()
    row = value["records"][1]
    targets = {"top": value, "record": row, "draft": row["draft"], "rule": row["draft"]["rules"][0],
               "clause": row["draft"]["object"], "evidence": row["draft"]["object"]["evidence"][0],
               "usage": row["usage"]}
    targets[target]["answer"] = "UNSAFE_EXTRA_SENTINEL"
    write(tmp_path, value)
    app = page(tmp_path)
    assert not app.exception and app.error and not app.metric
    assert "UNSAFE_EXTRA_SENTINEL" not in shown(app)


@pytest.mark.parametrize("change", ["duplicate", "wrong_slot", "group", "repeat", "source", "approved", "foreign_quote"])
def test_slot_and_authority_boundaries(change):
    value = artifact()
    row = value["records"][1]
    if change == "duplicate":
        value["records"].append(copy.deepcopy(row))
    elif change == "wrong_slot":
        row["slot_id"] = "other"
    elif change == "group":
        row["group"] = "OTHER"
    elif change == "repeat":
        row["repeat"] = True
    elif change == "source":
        row["source_id"] = "unregistered"
    elif change == "approved":
        row["draft"]["rules"][0]["semantic_status"] = "approved"
    else:
        row["draft"]["rules"][0]["action"]["evidence"][0]["trajectory_id"] = "foreign"
    with pytest.raises(ValueError):
        _validate_public(value)


@pytest.mark.parametrize("field,item", [("official_task_accuracy", 1.0), ("published_cards", 1),
                                      ("slots_planned", 4), ("estimated_known_cost_cny", float("nan"))])
def test_summary_does_not_accept_task_effect_claim(field, item):
    value = artifact()
    value[field] = item
    with pytest.raises(ValueError):
        _validate_public(value)


@pytest.mark.parametrize("kind", ["malformed", "duplicate", "null", "oversize"])
def test_bad_archive_is_unavailable_without_fallback(tmp_path, kind):
    path = write(tmp_path, artifact())
    path.write_text({"malformed": "{", "duplicate": '{"status":1,"status":2}',
                     "null": "null", "oversize": "x" * (2 * 1024 * 1024 + 1)}[kind], encoding="utf-8")
    app = page(tmp_path)
    assert not app.exception and app.error and not app.dataframe


@pytest.mark.parametrize("linked", ["root", "directory", "file"])
@pytest.mark.parametrize("method", ["is_symlink", "is_junction"])
def test_link_rejected_before_open(tmp_path, monkeypatch, linked, method):
    target = write(tmp_path, artifact())
    linked_path = {"root": tmp_path, "directory": target.parent, "file": target}[linked]
    original = getattr(Path, method, lambda _: False)
    monkeypatch.setattr(Path, method, lambda path: path == linked_path or original(path), raising=False)

    def forbidden(*args, **kwargs):
        raise AssertionError("Linked path must not be read")

    monkeypatch.setattr(Path, "open", forbidden)
    with pytest.raises(ValueError, match="Linked"):
        _read_public(tmp_path)


def test_missing_condition_and_review_do_not_publish(tmp_path):
    value = artifact()
    value["records"][1]["draft"]["rules"][0]["condition"] = None
    value["semantic_review"] = [{"slot_id": "r1-t000061-REF", "reviewer_kind": "development_assistant",
                                 "status": "needs_revision", "findings": "Engineering review fixture.",
                                 "scope": "No independent human review or task effect."}]
    write(tmp_path, value)
    app = page(tmp_path)
    app.selectbox(key="mr11_reference_group").set_value("REF").run()
    assert not app.exception and not app.success
    table = next(frame.value for frame in app.dataframe if "规则" in frame.value.columns)
    assert "不代表无条件适用" in table.iloc[0]["条件"]
    review = next(frame.value for frame in app.dataframe if "reviewer_kind" in frame.value.columns)
    assert review.iloc[0]["status"] == "needs_revision"
    assert "pending、未发布" in shown(app)


def test_reviewed_export_precedes_original_without_overwriting(tmp_path):
    value = artifact()
    original = write(tmp_path, value)
    before = original.read_bytes()
    value["estimated_known_cost_cny"] = 0.1
    reviewed = original.with_name("formation-reviewed.public.json")
    reviewed.write_text(json.dumps(value), encoding="utf-8")
    assert _read_public(tmp_path) == value
    assert original.read_bytes() == before


@pytest.mark.parametrize("content", ["null", "{", "x" * (2 * 1024 * 1024 + 1)],
                         ids=["null", "malformed", "oversize"])
def test_damaged_reviewed_export_never_falls_back(tmp_path, content):
    original = write(tmp_path, artifact())
    original.with_name("formation-reviewed.public.json").write_text(content, encoding="utf-8")
    app = page(tmp_path)
    assert not app.exception and app.error and not app.metric


@pytest.mark.parametrize("group", ["QUOTE", "REF"])
def test_both_groups_require_the_same_bound_multirule_schema(group):
    value = artifact()
    row = next(item for item in value["records"] if item["group"] == group)
    row["draft"]["schema_version"] = "workflow-rule-draft-v1"
    with pytest.raises(ValueError, match="multi-rule version"):
        _validate_public(value)


def test_comparison_explains_reference_mechanism_and_regression_scope(tmp_path):
    write(tmp_path, artifact())
    app = page(tmp_path)
    assert not app.exception and not app.error
    text = shown(app)
    assert "全部为开发回归" in text
    assert "QUOTE 让模型抄写原句" in text and "REF 让模型选择固定证据编号" in text
    assert "REF 编号有效不代表所选证据支持说法" in text
    assert "3 新来源" not in text
    table = next(frame.value for frame in app.dataframe if "组别" in frame.value.columns)
    assert list(table["组别"]) == ["QUOTE", "REF"]
    assert list(table["固定分母"]) == [10, 10]
