"""Controlled replay fixtures; not model runs or public benchmark scores."""
import copy
import hashlib
import ipaddress
import json
import socket
import sqlite3
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from enterprise_agent import workflow_factored_ui as ui
from test_workflow_unknown_ui import artifact as prior_artifact


@pytest.fixture(autouse=True)
def no_database_or_external_network(monkeypatch):
    original = socket.socket.connect

    def forbidden(*args, **kwargs):
        raise AssertionError("No database or external network in replay")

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
    base = prior_artifact()
    first = base["records"][0]
    seed = first["seed_id"]
    plan = {"request_id": "plan-" + seed, "status": "completed",
            "validation_status": "structure_valid_semantics_pending", "error_type": None}
    question = "What does the source explicitly specify?"
    rows = []
    for group, original in zip(ui.GROUPS, base["records"]):
        row = copy.deepcopy(original)
        row.pop("check")
        slot = seed + "-r1-" + group
        final = slot + "-patch"
        row.update(slot_id=slot, group=group, plan=copy.deepcopy(plan), request_id=final, final_request_id=final)
        row["revision"]["request_id"] = final
        row["draft"]["formation_id"] = final
        row["draft"]["protected_fields"] = copy.deepcopy(row["protected_fields"])
        quote = copy.deepcopy(row["draft"]["object"]["evidence"][0])
        bound = {"index": 0, "question": question, "answer": "Engineering answer, not verified.",
                 "refs": ["workflow-ref-fixture"], "evidence": [quote],
                 "semantic_status": "pending", "publication_authorized": False}
        row["qa"] = [{"index": 0, "question": question, "stage": {
            "request_id": "qa-" + slot + "-q0", "status": "completed",
            "validation_status": "source_bound_semantics_pending", "error_type": None}, "answer": bound}]
        rows.append(row)
    return {"schema_version": "workflow-factored-check-public-v1", "status": "partial",
        "slots_planned": 20, "seeds_planned": 5, "original_unknowns": 35,
        "shared_plans_planned": 5, "qa_requests_planned": 140, "primary_requests_planned": 165,
        "actual_model_requests": 5, "known_tokens": 12, "unknown_usage_requests": 1,
        "estimated_known_cost_cny": None, "official_task_accuracy": None, "complete_agent_runs": 0,
        "published_cards": 0, "records": rows, "semantic_review": [],
        "shared_plans": [{"seed_id": seed, "source_id": first["source_id"], "plan": plan,
                          "candidate": [{"index": 0, "question": question}]}],
        "validation_summary": {"fixed_final_slots": 20, "final_source_bound": 2,
            "final_structure_or_binding_rejected": 0, "final_request_failed": 0,
            "final_missing_or_prerequisite_blocked": 18, "plan_structure_rejected": 0,
            "answer_structure_or_binding_rejected": 0, "completed_is_not_correct": True}}


def write(root, value):
    target = root / ui.PUBLIC
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(value), encoding="utf-8")
    return target


def source_fixture(root, value):
    source_id = value["records"][0]["source_id"]
    text = value["records"][0]["qa"][0]["answer"]["evidence"][0]["quote"]
    source = {"trajectory_id": source_id, "states": [{"state_index": i, "url": "https://example.test/fixture",
        "action": None if i == 0 else "read", "accessibility_tree": text} for i in range(4)]}
    path = root / ui.SOURCE_ROOT / (source_id + ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(source), encoding="utf-8")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    registry = {"whole_source_verified": True, "source_revision": ui.SOURCE_VERSION,
        "committed_stream_sha256": ui.SOURCE_HASH,
        "projections": [{"neutral_trajectory_id": source_id, "projection_sha256": digest}]}
    registry_path = root / ui.REGISTRATION
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    registry_path.write_text(json.dumps(registry), encoding="utf-8")

    def fix(obj):
        if isinstance(obj, dict):
            if set(obj) == ui.old._EVIDENCE_FIELDS:
                obj.update(source_hash=digest, source_version=ui.SOURCE_VERSION)
            for child in obj.values():
                fix(child)
        elif isinstance(obj, list):
            for child in obj:
                fix(child)
    fix(value)
    before = {"schema_version": "workflow-factored-seed-context-v1", "publication_authorized": False,
        "semantic_status": "pending", "evaluator_content_read": False,
        "seeds": [{"seed_id": value["records"][0]["seed_id"], "source_id": source_id,
                   "not_established": ["Original engineering unknown."]}]}
    write(root, value).with_name("seed-context.public.json").write_text(json.dumps(before), encoding="utf-8")
    return path


def page(root, allowed=None):
    suffix = "" if allowed is None else f", readable_ids={allowed!r}"
    return AppTest.from_string("from enterprise_agent.workflow_factored_ui import render_workflow_factored_check\n"
        f"render_workflow_factored_check({str(root)!r}{suffix})", default_timeout=20).run()


def shown(app):
    return "\n".join(str(e.value) for group in (app.caption, app.markdown, app.info, app.error, app.text, app.dataframe) for e in group)


def test_valid_pending_replay_preserves_files_and_cannot_run_or_publish(tmp_path):
    value = artifact()
    source_fixture(tmp_path, value)
    files = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    app = page(tmp_path)
    assert not app.exception and not app.error and not app.success
    assert "pending不计为支持" in shown(app) and "不是账单" in shown(app)
    assert "Original engineering unknown" in shown(app)
    app.selectbox(key="factored_group").set_value("BLIND").run()
    assert not app.error and not app.exception
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == files
    assert not app.button


def test_missing_is_not_run_and_writes_nothing(tmp_path):
    app = page(tmp_path)
    assert not app.exception and not app.metric and "尚未运行" in shown(app)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("change", ["accuracy", "publish", "agent", "extra_label", "question", "request",
    "answer_authority", "answer_source", "answer_index", "protected", "duplicate_plan", "draft_id", "model_review"])
def test_invalid_experiment_boundaries_fail_closed(change):
    value = artifact()
    row = value["records"][0]
    if change == "accuracy":
        value["official_task_accuracy"] = 1.0
    elif change == "publish":
        value["published_cards"] = 1
    elif change == "agent":
        value["complete_agent_runs"] = 20
    elif change == "extra_label":
        row["gold_answer"] = "hidden"
    elif change == "question":
        row["qa"][0]["question"] = "Changed question only for one arm"
    elif change == "request":
        row["qa"][0]["stage"]["request_id"] = "foreign-request"
    elif change == "answer_authority":
        row["qa"][0]["answer"]["publication_authorized"] = True
    elif change == "answer_source":
        row["qa"][0]["answer"]["evidence"][0]["trajectory_id"] = "foreign"
    elif change == "answer_index":
        row["qa"][0]["answer"]["index"] = 1
    elif change == "protected":
        row["draft"]["protected_fields"]["after_sha256"] = "b" * 64
    elif change == "duplicate_plan":
        value["shared_plans"].append(copy.deepcopy(value["shared_plans"][0]))
    elif change == "draft_id":
        row["draft"]["formation_id"] = row["slot_id"]
    else:
        value["semantic_review"] = [{"slot_id": row["slot_id"], "reviewer_kind": "model",
            "status": "supported_with_limits", "scope": "fixture", "findings": "fixture"}]
    with pytest.raises(ValueError):
        ui._validate(value)


@pytest.mark.parametrize("change", ["source_changed", "quote_changed", "registry_changed"])
def test_source_integrity_failure_hides_originals_and_sensitive_details(tmp_path, change):
    value = artifact()
    source = source_fixture(tmp_path, value)
    if change == "source_changed":
        source.write_text(source.read_text(encoding="utf-8") + " ", encoding="utf-8")
    elif change == "registry_changed":
        path = tmp_path / ui.REGISTRATION
        registry = json.loads(path.read_text(encoding="utf-8"))
        registry["source_revision"] = "changed"
        path.write_text(json.dumps(registry), encoding="utf-8")
    else:
        quote = value["records"][0]["qa"][0]["answer"]["evidence"][0]
        quote["quote"] = "X" + quote["quote"][1:]
        write(tmp_path, value)
    app = page(tmp_path)
    assert app.error and not app.exception
    assert "Engineering answer" not in shown(app)
    assert "Original engineering unknown" not in shown(app)
    assert "t000061" not in shown(app)


def test_empty_acl_does_not_even_read_artifact(tmp_path, monkeypatch):
    monkeypatch.setattr(ui, "_read_public", lambda _: pytest.fail("No read without permission"))
    app = page(tmp_path, [])
    assert "没有可读取" in shown(app) and not app.metric and not app.error


def test_acl_cannot_be_expanded(tmp_path):
    app = page(tmp_path, ["not-authorized"])
    assert app.error and not app.exception and not app.metric


def test_inapplicable_acl_never_returns_other_source_content(tmp_path):
    source_fixture(tmp_path, artifact())
    app = page(tmp_path, ["t000018"])
    assert not app.exception and not app.error
    assert "Engineering answer" not in shown(app) and "t000061" not in shown(app)


def test_broken_reviewed_export_never_falls_back(tmp_path):
    source_fixture(tmp_path, artifact())
    (tmp_path / ui.PUBLIC).with_name("formation-reviewed.public.json").write_text('{"bad":1}', encoding="utf-8")
    app = page(tmp_path)
    assert app.error and not app.exception and not app.metric


@pytest.mark.parametrize("raw", ['{"status":1,"status":2}', '{"x":NaN}', 'null'])
def test_invalid_or_duplicate_public_json_rejected(tmp_path, raw):
    target = write(tmp_path, artifact())
    target.write_text(raw, encoding="utf-8")
    with pytest.raises(ValueError):
        ui._read_public(tmp_path)


def test_linked_public_file_is_rejected(tmp_path, monkeypatch):
    target = write(tmp_path, artifact())
    original = Path.is_symlink
    monkeypatch.setattr(Path, "is_symlink", lambda p: p == target or original(p))
    with pytest.raises(ValueError):
        ui._read_public(tmp_path)


def test_completed_but_rejected_remains_failure(tmp_path):
    value = artifact()
    row = value["records"][0]
    row.update(draft=None, protected_fields=None, binding_status="rejected", error_type="ValueError")
    row["revision"].update(validation_status="rejected", error_type="ValueError")
    value["validation_summary"].update(final_source_bound=1, final_structure_or_binding_rejected=1)
    source_fixture(tmp_path, value)
    app = page(tmp_path)
    assert not app.exception and not app.error and not app.success
    table = next(f.value for f in app.dataframe if "最终格式或引用被拒" in f.value.columns)
    assert table["最终格式或引用被拒"][0] == 1
    assert "尚无通过原文绑定" in shown(app)


def test_reads_only_fixed_public_exports_and_projected_source(tmp_path, monkeypatch):
    value = artifact()
    source = source_fixture(tmp_path, value)
    paths = {tmp_path / ui.PUBLIC, tmp_path / ui.REGISTRATION, source,
             (tmp_path / ui.PUBLIC).with_name("seed-context.public.json")}
    original = Path.open
    def guarded(path, *args, **kwargs):
        if path.is_relative_to(tmp_path):
            assert path in paths, f"Unexpected read: {path.name}"
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, "open", guarded)
    app = page(tmp_path)
    assert not app.error and not app.exception
