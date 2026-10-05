"""New immutable content candidates and explicit deterministic fictional tests."""

import hashlib
import importlib.util
import sqlite3
from pathlib import Path

import pytest

from enterprise_agent.quality_feedback import CandidateFeedbackStore
from enterprise_agent.quality_versions import ContentVersionStore


def revision(store, **overrides):
    return store.create_revision(**{
        "content_id": "synthetic_candidate", "before_text": "单位：亿元\n研发投入250",
        "after_text": "单位：万元\n研发投入250", "reason": "明确标记的模拟单位错误",
        "evidence": [{"source_version": "fictional-v1", "is_synthetic": True}],
        "validation": {"executed": True, "after_passed": True},
        **overrides,
    })


def test_revision_creates_independent_version_and_keeps_original_bytes(tmp_path):
    original = tmp_path / "data" / "corpus" / "original.txt"
    original.parent.mkdir(parents=True)
    original.write_bytes(b"original-source")
    store = ContentVersionStore(tmp_path)
    first, second = revision(store), revision(store)
    assert first["revision_id"] != second["revision_id"]
    assert original.read_bytes() == b"original-source"
    assert first["review_status"] == "pending" and first["publication_status"] == "candidate_only"
    assert not first["index_modified"] and not first["active_content_version_changed"]
    loaded = store.get_revision(first["revision_id"])
    for key in ("before", "after"):
        path = tmp_path / loaded[f"{key}_file"]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == loaded[f"{key}_sha256"]
    assert len(store.list_revisions()) == 2


def test_revision_integrity_and_path_constraints(tmp_path):
    store = ContentVersionStore(tmp_path)
    record = revision(store)
    with pytest.raises(ValueError):
        store.get_revision("../../data/corpus")
    (tmp_path / record["after_file"]).write_text("tampered", encoding="utf-8")
    with pytest.raises(ValueError):
        store.get_revision(record["revision_id"])


@pytest.mark.parametrize("overrides", [
    {"scenario_kind": "unmarked_fake"}, {"validation": {"executed": False}},
    {"evidence": []}, {"after_text": "单位：亿元\n研发投入250"}, {"reason": ""},
])
def test_revision_requires_marked_evidence_and_executed_checks(tmp_path, overrides):
    with pytest.raises(ValueError):
        revision(ContentVersionStore(tmp_path), **overrides)


def test_feedback_requires_basis_conditions_and_remains_pending(tmp_path, monkeypatch):
    monkeypatch.setenv("TEST_API_KEY", "fictional-feedback-secret")
    store = CandidateFeedbackStore(tmp_path / "runtime" / "feedback.sqlite3")
    record = store.append("reusable_method", "核原文单位fictional-feedback-secret",
                          [{"source_version": "source-v1"}], ["明确单列财务表"], ["不适用于跨页表"])
    assert "fictional-feedback-secret" not in record["method"]
    assert record["review_status"] == "pending" and not record["eligible_for_agent_memory"]
    assert not record["indexed"] and store.get_candidate(record["candidate_id"]) == record
    assert len(store.list_candidates()) == 1
    with pytest.raises(ValueError):
        store.append("reusable_method", "没有条件", [{"source_version": "v1"}], [])
    with sqlite3.connect(store.db_path) as db:
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE quality_feedback_candidates SET kind='published'")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("DELETE FROM quality_feedback_candidates")


def test_demo_validation_comes_from_explicit_source_not_model():
    path = Path(__file__).resolve().parents[1] / "scripts" / "demo_quality_revision.py"
    spec = importlib.util.spec_from_file_location("quality_revision_script", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    source = "指标口径：合并范围研发投入。\n单位：万元\n研发投入250\n说明：含费用化和资本化部分。"
    wrong = source.replace("单位：万元", "单位：亿元")
    assert not module.validate_candidate(wrong, source, ["合并范围"])["passed"]
    correct = module.validate_candidate(source, source, ["合并范围"])
    assert correct["executed"] and correct["passed"]
    assert not module.validate_candidate(source, source, ["不存在的条件"])["passed"]
