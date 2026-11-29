"""Offline replay fixtures, not model runs or effect scores."""
import copy
import json

import pytest
from streamlit.testing.v1 import AppTest

from test_workflow_revision_ui import artifact as old_artifact
from enterprise_agent.workflow_unknown_ui import PUBLIC, _validate


def artifact():
    old = old_artifact()
    rows = []
    for group in ("FULL", "PATCH"):
        row = copy.deepcopy(old["records"][0])
        seed = "r1-t000061-DIRECT-s2"
        slot = seed + "-r1-" + group
        row.update(slot_id=slot, seed_id=seed, group=group, request_id=slot, final_request_id=slot)
        row["check"] = row.pop("stage1")
        row["check"]["request_id"] = "check-" + seed
        row["revision"] = row.pop("stage2")
        row["revision"]["request_id"] = slot
        row["draft"]["formation_id"] = slot
        row["protected_fields"] = {"before_sha256": "a"*64, "after_sha256": "a"*64, "unchanged": True}
        if group == "PATCH":
            row["draft"]["protected_fields"] = copy.deepcopy(row["protected_fields"])
        rows.append(row)
    return {"schema_version": "workflow-bounded-unknown-public-v1", "status": "partial",
        "slots_planned": 76, "seeds_planned": 19, "shared_checks_planned": 19, "primary_requests_planned": 95,
        "actual_model_requests": 3, "known_tokens": 12, "unknown_usage_requests": 0,
        "estimated_known_cost_cny": 0.0001, "official_task_accuracy": None,
        "complete_agent_runs": 0, "published_cards": 0, "records": rows,
        "shared_checks": [], "semantic_review": []}


def page(root):
    return AppTest.from_string("from enterprise_agent.workflow_unknown_ui import render_workflow_unknown_revision\n"
        f"render_workflow_unknown_revision({str(root)!r})", default_timeout=20).run()


def write(root, value):
    path = root / PUBLIC
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def test_real_shape_replay_keeps_pending_and_fixed_denominator(tmp_path, monkeypatch):
    import sqlite3
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: pytest.fail("No database access"))
    path = write(tmp_path, artifact())
    before = path.read_bytes()
    app = page(tmp_path)
    assert not app.exception and not app.error and not app.success
    table = next(d.value for d in app.dataframe if "固定最终槽" in d.value.columns)
    assert list(table["固定最终槽"]) == [38, 38]
    app.selectbox(key="unknown_group").set_value("PATCH").run()
    assert not app.exception and not app.error
    assert path.read_bytes() == before


def test_missing_artifact_is_not_a_success(tmp_path):
    app = page(tmp_path)
    assert not app.exception and not app.metric
    assert any("尚无" in v.value for v in app.info)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("change", ["accuracy", "publish", "agent", "patch_change", "unbound", "foreign", "extra"])
def test_invalid_effect_and_patch_claims_are_rejected(change):
    value = artifact()
    if change == "accuracy":
        value["official_task_accuracy"] = 0.9
    elif change == "publish":
        value["published_cards"] = 1
    elif change == "agent":
        value["complete_agent_runs"] = 76
    elif change == "patch_change":
        value["records"][1]["protected_fields"]["after_sha256"] = "b" * 64
    elif change == "unbound":
        value["records"][0]["check"]["validation_status"] = "rejected"
    elif change == "foreign":
        value["records"][0]["draft"]["object"]["evidence"][0]["trajectory_id"] = "foreign"
    else:
        value["records"][0]["answer"] = "HIDDEN_LABEL"
    with pytest.raises(ValueError):
        _validate(value)


def test_broken_reviewed_file_does_not_fallback_to_prior_success(tmp_path):
    path = write(tmp_path, artifact())
    path.with_name("formation-reviewed.public.json").write_text('{"bad":1}', encoding="utf-8")
    app = page(tmp_path)
    assert not app.exception and app.error and not app.metric
