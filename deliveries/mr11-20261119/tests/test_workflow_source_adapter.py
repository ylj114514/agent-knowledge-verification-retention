"""Offline engineering fixtures for source access and exact quotation binding.

These tests exercise file/permission failures, not model or benchmark capability.
"""

import copy
import hashlib
import json
import os
from pathlib import Path

import pytest

from enterprise_agent.workflow_source_adapter import RegisteredWorkflowSource, WorkflowSourceError


@pytest.fixture
def registered(tmp_path):
    root = tmp_path / "registered"
    root.mkdir()
    source = {"trajectory_id": "t1", "states": [
        {"state_index": 0, "url": "https://example.invalid/来源", "action": None,
         "accessibility_tree": "说明\n中文🙂 answer 是原文字串。\n尾部"},
        {"state_index": 1, "url": "https://example.invalid/form", "action": "click('7')",
         "accessibility_tree": "Description: example"},
    ]}
    path = root / "t1.json"
    path.write_text(json.dumps(source, ensure_ascii=False), encoding="utf-8")
    manifest = [{"trajectory_id": "t1", "relative_path": "t1.json",
                 "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "version": "fixture-v1"}]
    return root, path, manifest, source


def test_read_is_fresh_and_metadata_requires_valid_current_source(registered):
    root, path, manifest, source = registered
    adapter = RegisteredWorkflowSource(root, manifest, {"t1"})
    result = adapter.read_trajectory("t1")
    assert result == source
    result["states"][0]["accessibility_tree"] = "caller mutation"
    assert adapter.read_trajectory("t1") == source
    assert adapter.metadata("t1") == {"trajectory_id": "t1", "source_hash": manifest[0]["sha256"],
                                      "source_version": "fixture-v1"}
    path.write_text("changed source", encoding="utf-8")
    with pytest.raises(WorkflowSourceError, match="^source_changed$"):
        adapter.metadata("t1")


def test_denied_and_unknown_sources_do_not_read_or_reveal_paths(registered, monkeypatch):
    root, path, manifest, _ = registered
    adapter = RegisteredWorkflowSource(root, manifest, {"missing"})
    monkeypatch.setattr(Path, "read_bytes", lambda self: pytest.fail("unauthorized source read"))
    for method in (adapter.read_trajectory, adapter.metadata):
        for identifier in ("t1", "missing", "unregistered"):
            with pytest.raises(WorkflowSourceError) as error:
                method(identifier)
            assert error.value.code == "source_unavailable"
            assert str(error.value) == "source_unavailable"
            assert str(path) not in repr(error.value)


@pytest.mark.parametrize("relative", ["../outside.json", "/outside.json", "C:/outside.json",
                                     "C:outside.json", "\\\\host\\share\\x.json", "t1.json:stream",
                                     "sub/../t1.json", "sub\\..\\t1.json", "t1.json."])
def test_paths_cannot_escape_or_use_windows_aliases(registered, monkeypatch, relative):
    root, _, manifest, _ = registered
    manifest[0]["relative_path"] = relative
    adapter = RegisteredWorkflowSource(root, manifest, {"t1"})
    monkeypatch.setattr(Path, "read_bytes", lambda self: pytest.fail("unsafe path was opened"))
    with pytest.raises(WorkflowSourceError, match="^source_unavailable$"):
        adapter.read_trajectory("t1")


def test_quote_binds_unicode_offsets_url_hash_and_version(registered):
    root, _, manifest, source = registered
    adapter = RegisteredWorkflowSource(root, manifest, {"t1"})
    text = source["states"][0]["accessibility_tree"]
    start = text.index("中文🙂")
    reference = adapter.make_quote("t1", 0, "accessibility_tree", start, start + 3)
    assert reference == {"trajectory_id": "t1", "state_index": 0, "field": "accessibility_tree",
                         "char_start": start, "char_end": start + 3,
                         "source_hash": manifest[0]["sha256"], "source_version": "fixture-v1",
                         "quote": "中文🙂"}
    matched = {"source_integrity": True, "status": "matched", "semantic_status": "not_assessed"}
    assert adapter.verify_quote(reference) == matched
    locator = {key: value for key, value in reference.items() if key != "quote"}
    assert adapter.verify_quote(locator, "中文🙂") == matched
    url = source["states"][0]["url"]
    assert adapter.verify_quote(adapter.make_quote("t1", 0, "url", 0, len(url))) == matched
    assert len("中文🙂".encode("utf-8")) != reference["char_end"] - reference["char_start"]


@pytest.mark.parametrize("field,value", [("quote", "invented"), ("source_hash", "0" * 64),
                                         ("source_version", "different-v2"), ("state_index", 1)])
def test_reference_tampering_returns_mismatch_not_semantic_approval(registered, field, value):
    root, _, manifest, _ = registered
    adapter = RegisteredWorkflowSource(root, manifest, {"t1"})
    reference = adapter.make_quote("t1", 0, "accessibility_tree", 0, 2)
    reference[field] = value
    assert adapter.verify_quote(reference) == {
        "source_integrity": False, "status": "mismatch", "semantic_status": "not_assessed"}


@pytest.mark.parametrize("change", [{"field": "action"}, {"field": "thought"},
                                   {"field": []}, {"state_index": True}, {"state_index": -1},
                                   {"state_index": 3}, {"char_start": -1}, {"char_start": True},
                                   {"char_start": "0"}, {"char_end": 0}, {"char_end": 999},
                                   {"quote": None}, {"answer": "forbidden metadata"}])
def test_invalid_reference_shape_fields_and_bounds_fail_closed(registered, change):
    root, _, manifest, _ = registered
    adapter = RegisteredWorkflowSource(root, manifest, {"t1"})
    reference = adapter.make_quote("t1", 0, "accessibility_tree", 0, 2)
    reference.update(change)
    with pytest.raises(WorkflowSourceError, match="^invalid_reference$"):
        adapter.verify_quote(reference)


def test_quote_acl_precedes_locator_validation_and_file_access(registered, monkeypatch):
    root, _, manifest, _ = registered
    adapter = RegisteredWorkflowSource(root, manifest, set())
    monkeypatch.setattr(Path, "read_bytes", lambda self: pytest.fail("ACL must precede I/O"))
    for operation in (lambda: adapter.make_quote("t1", -1, "thought", -1, -1),
                      lambda: adapter.verify_quote({"trajectory_id": "t1", "private": "x"}),
                      lambda: adapter.verify_quote({"trajectory_id": "missing", "private": "x"})):
        with pytest.raises(WorkflowSourceError, match="^source_unavailable$"):
            operation()


@pytest.mark.parametrize("method", ["read", "metadata", "make_quote", "verify_quote"])
def test_every_operation_rehashes_even_with_unchanged_mtime(registered, method):
    root, path, manifest, _ = registered
    adapter = RegisteredWorkflowSource(root, manifest, {"t1"})
    reference = adapter.make_quote("t1", 0, "accessibility_tree", 0, 2)
    before = path.stat()
    path.write_bytes(path.read_bytes().replace(b"example", b"changed"))
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    operations = {"read": lambda: adapter.read_trajectory("t1"),
                  "metadata": lambda: adapter.metadata("t1"),
                  "make_quote": lambda: adapter.make_quote("t1", 0, "accessibility_tree", 0, 2),
                  "verify_quote": lambda: adapter.verify_quote(reference)}
    with pytest.raises(WorkflowSourceError, match="^source_changed$") as error:
        operations[method]()
    assert str(path) not in repr(error.value)
    assert "changed" not in str(error.value).removeprefix("source_changed")


def test_registration_and_acl_are_defensive_snapshots(registered):
    root, _, manifest, _ = registered
    allowed = {"t1"}
    adapter = RegisteredWorkflowSource(root, manifest, allowed)
    manifest[0]["version"] = "caller mutation"
    manifest.append({**manifest[0], "trajectory_id": "private"})
    allowed.add("private")
    assert adapter.metadata("t1")["source_version"] == "fixture-v1"
    with pytest.raises(WorkflowSourceError, match="^source_unavailable$"):
        adapter.metadata("private")


@pytest.mark.parametrize("permissions", [None, "t1", [None], [False], [[]]])
def test_acl_must_be_an_explicit_id_collection(registered, permissions):
    root, _, manifest, _ = registered
    with pytest.raises(WorkflowSourceError, match="^invalid_acl$"):
        RegisteredWorkflowSource(root, manifest, permissions)


def test_duplicate_or_extra_manifest_fields_are_rejected(registered):
    root, _, manifest, _ = registered
    for entries in ([manifest[0], manifest[0]], [{**manifest[0], "answer": "not registration"}]):
        with pytest.raises(WorkflowSourceError, match="^invalid_manifest$"):
            RegisteredWorkflowSource(root, entries, {"t1"})


@pytest.mark.parametrize("fault", ["thought", "answer", "extra_top", "wrong_identity", "bool_index",
                                  "noncontiguous", "arrival_action", "tree_type", "action_type",
                                  "empty_states", "duplicate_key", "invalid_json"])
def test_only_strict_projected_states_are_accepted(registered, fault):
    root, path, manifest, original = registered
    source = copy.deepcopy(original)
    if fault in {"thought", "answer"}:
        source["states"][1][fault] = "restricted sentinel"
    elif fault == "extra_top":
        source["evaluation"] = "restricted sentinel"
    elif fault == "wrong_identity":
        source["trajectory_id"] = "different"
    elif fault == "bool_index":
        source["states"][0]["state_index"] = False
    elif fault == "noncontiguous":
        source["states"][1]["state_index"] = 2
    elif fault == "arrival_action":
        source["states"][0]["action"] = "unexpected action"
    elif fault == "tree_type":
        source["states"][0]["accessibility_tree"] = {"answer": "restricted sentinel"}
    elif fault == "action_type":
        source["states"][1]["action"] = []
    elif fault == "empty_states":
        source["states"] = []
    body = json.dumps(source, ensure_ascii=False)
    if fault == "duplicate_key":
        body = body.replace('"trajectory_id": "t1"', '"trajectory_id": "x", "trajectory_id": "t1"')
    elif fault == "invalid_json":
        body = "restricted sentinel: not JSON"
    path.write_text(body, encoding="utf-8")
    manifest[0]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    adapter = RegisteredWorkflowSource(root, manifest, {"t1"})
    with pytest.raises(WorkflowSourceError, match="^invalid_source$") as error:
        adapter.read_trajectory("t1")
    assert "restricted sentinel" not in str(error.value)
    assert str(path) not in repr(error.value)


def test_missing_and_unreadable_files_have_redacted_errors(registered, monkeypatch):
    root, path, manifest, _ = registered
    adapter = RegisteredWorkflowSource(root, manifest, {"t1"})
    def denied(self):
        raise PermissionError(f"private content at {self}")
    monkeypatch.setattr(Path, "read_bytes", denied)
    with pytest.raises(WorkflowSourceError, match="^source_unavailable$") as error:
        adapter.read_trajectory("t1")
    assert error.value.__suppress_context__
    path.unlink()
    with pytest.raises(WorkflowSourceError, match="^source_unavailable$"):
        adapter.metadata("t1")


def test_link_target_outside_registration_root_is_not_read(registered, tmp_path, monkeypatch):
    root, path, manifest, _ = registered
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "source.json").write_bytes(path.read_bytes())
    link = root / "link"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError as error:
        if os.name != "nt":
            pytest.skip(f"OS does not permit test links: {type(error).__name__}")
        # Windows directory junctions exercise the same resolved-path boundary
        # without requiring the symlink privilege or changing system settings.
        import _winapi

        try:
            _winapi.CreateJunction(str(outside), str(link))
        except OSError as junction_error:
            if getattr(junction_error, "winerror", None) in {5, 1314}:
                pytest.skip("Windows permissions deny both symlink and junction creation")
            raise
    manifest[0]["relative_path"] = "link/source.json"
    adapter = RegisteredWorkflowSource(root, manifest, {"t1"})
    monkeypatch.setattr(Path, "read_bytes", lambda self: pytest.fail("outside target was read"))
    with pytest.raises(WorkflowSourceError, match="^source_unavailable$"):
        adapter.read_trajectory("t1")
