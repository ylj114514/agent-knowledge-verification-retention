import json

import pytest

from enterprise_agent.audit import AuditStore


def test_audit_is_durable_and_separates_sessions(tmp_path, monkeypatch):
    monkeypatch.setenv("ENTERPRISE_AGENT_API_KEY", "test-secret-123456")
    store = AuditStore(tmp_path / "audit.sqlite3")
    first = store.start_run("query", ["doc"], mode="tool_demo")
    second = store.start_run("other", [])
    store.record_event(**first, event_type="tool", name="read", arguments={"api_key": "x"},
                       result={"text": "test-secret-123456", "value": "12.5"})
    store.finish_run(first["task_id"], "completed", None, "tools_only", 0, 1)
    reopened = AuditStore(tmp_path / "audit.sqlite3")
    exported = reopened.export_run(first["task_id"])
    assert exported["run"]["mode"] == "tool_demo"
    assert first["session_id"] != second["session_id"]
    assert "test-secret-123456" not in json.dumps(exported)
    assert exported["events"][0]["result"]["value"] == "12.5"
    assert reopened.events(second["task_id"]) == []
    with pytest.raises(ValueError, match="mismatch"):
        reopened.record_event(first["task_id"], second["session_id"], "tool", "read")
