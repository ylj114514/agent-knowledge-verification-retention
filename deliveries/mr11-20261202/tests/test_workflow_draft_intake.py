"""Controlled engineering fixtures only; no new model or benchmark scores."""
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import sqlite3

import pytest

from enterprise_agent import workflow_draft_intake as intake
from enterprise_agent.knowledge_store import KnowledgeStore
from test_workflow_factored_ui import artifact, source_fixture, write


@pytest.fixture
def sample(tmp_path, monkeypatch):
    value = artifact()
    source_fixture(tmp_path, value)
    path = write(tmp_path, value)
    monkeypatch.setattr(intake, "ARCHIVE_SHA256", hashlib.sha256(path.read_bytes()).hexdigest())
    row = value["records"][0]
    return tmp_path, value, row["slot_id"], row["source_id"]


def test_preparation_preserves_rules_and_remains_pending(sample):
    root, value, slot, source = sample
    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    _, payload, origin = intake._prepare(root, slot, "local_student", [source])
    draft = value["records"][0]["draft"]
    assert payload["origin_tasks"] == [] and payload["reader_ids"] == ["local_student"]
    assert payload["dependencies"][0]["doc_id"] == "workflow:" + source
    assert origin["workflow_draft"] == draft
    assert origin["publication_authorized"] is False and origin["semantic_status"] == "pending"
    assert draft["rules"][0]["action"]["text"] in payload["body"]
    assert {p: p.read_bytes() for p in root.rglob("*") if p.is_file()} == before


@pytest.mark.parametrize("scope", [None, [], ["unregistered"], "t000061", [None]])
def test_invalid_source_scope_rejected_before_archive_read(sample, monkeypatch, scope):
    root, _, slot, _ = sample
    monkeypatch.setattr(intake.archive, "_read_json", lambda *a, **k: pytest.fail("Unauthorized read"))
    with pytest.raises(PermissionError):
        intake._prepare(root, slot, "local_student", scope)


def test_valid_but_different_source_scope_denied(sample, monkeypatch):
    root, _, slot, source = sample
    other = next(s for s in intake.archive.reference.SOURCES if s != source)
    monkeypatch.setattr(intake.archive, "_read_json", lambda *a, **k: pytest.fail("Unauthorized archive read"))
    with pytest.raises(PermissionError):
        intake._prepare(root, slot, "local_student", [other])


def test_changed_archive_and_source_fail_closed(sample):
    root, _, slot, source = sample
    path = root / intake.archive.PUBLIC
    original = path.read_bytes()
    path.write_bytes(original + b" ")
    with pytest.raises(ValueError, match="archive_integrity"):
        intake._prepare(root, slot, "local_student", [source])
    path.write_bytes(original)
    source_path = root / intake.archive.SOURCE_ROOT / (source + ".json")
    source_path.write_bytes(source_path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="source_verification"):
        intake._prepare(root, slot, "local_student", [source])


def test_trusted_policy_doc_scope_still_required(sample):
    root, _, slot, source = sample
    policy = deepcopy(intake.DEFAULT_POLICY)
    policy["actors"]["local_student"]["doc_ids"] = [source]
    target = root / "config/knowledge_policy.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(policy), encoding="utf-8")
    with pytest.raises(PermissionError, match="policy_source"):
        intake._prepare(root, slot, "local_student", [source])


def call_import(sample, **kwargs):
    root, _, slot, source = sample
    return intake.import_workflow_draft(root, slot, actor_id="local_student",
                                       readable_ids=[source], **kwargs)


def counts(path):
    with sqlite3.connect(path) as db:
        return {name: db.execute("SELECT COUNT(*) FROM " + name).fetchone()[0]
                for name in ("knowledge_cards", "knowledge_revisions", "knowledge_events",
                             "knowledge_dependencies", "workflow_draft_imports")}


def test_atomic_idempotence_restart_and_no_formal_search(sample):
    root, _, _, source = sample
    first = call_import(sample)
    second = call_import(sample)
    assert first["saved"] is True and second["saved"] is False
    assert first["card"] == second["card"]
    database = root / "runtime/knowledge.sqlite3"
    assert set(counts(database).values()) == {1}
    before = database.read_bytes()
    restarted = intake.read_import(root, first["knowledge_id"], actor_id="local_student", readable_ids=[source])
    assert restarted["card"] == first["card"] and database.read_bytes() == before
    store = KnowledgeStore(root)
    found = store.search("Workflow", {"task_types": ["workflow_rule_verification"],
                                      "doc_ids": ["workflow:" + source]}, "local_student")
    assert found["results"] == []
    assert "status_draft" in found["excluded"][0]["reasons"]


def test_concurrent_imports_make_exactly_one_revision(sample):
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: call_import(sample), range(8)))
    assert len({r["knowledge_id"] for r in results}) == 1
    assert sum(r["saved"] for r in results) == 1
    assert set(counts(sample[0] / "runtime/knowledge.sqlite3").values()) == {1}


def test_event_failure_rolls_back_draft_and_mapping(sample, monkeypatch):
    def failed(*args, **kwargs):
        raise RuntimeError("Controlled transaction failure")
    monkeypatch.setattr(KnowledgeStore, "_insert_event", failed)
    with pytest.raises(RuntimeError, match="Controlled"):
        call_import(sample)
    with sqlite3.connect(sample[0] / "runtime/knowledge.sqlite3") as db:
        assert db.execute("SELECT COUNT(*) FROM knowledge_cards").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM knowledge_revisions").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM knowledge_dependencies").fetchone()[0] == 0
        assert not db.execute("SELECT name FROM sqlite_master WHERE name='workflow_draft_imports'").fetchall()


def test_owner_only_even_other_actor_has_source_permission(sample):
    root, _, _, source = sample
    saved = call_import(sample)
    with pytest.raises(PermissionError):
        intake.read_import(root, saved["knowledge_id"], actor_id="local_reviewer", readable_ids=[source])
    with pytest.raises(PermissionError):
        KnowledgeStore(root).get_card(saved["knowledge_id"], "local_reviewer")


@pytest.mark.parametrize("action", ["read", "repeat_import"])
@pytest.mark.parametrize("change", ["source", "archive", "acl"])
def test_current_source_or_permission_failure_never_returns_cached_draft(sample, action, change):
    root, _, slot, source = sample
    saved = call_import(sample)
    database = root / "runtime/knowledge.sqlite3"
    before = database.read_bytes()
    allowed = [source]
    if change == "source":
        path = root / intake.archive.SOURCE_ROOT / (source + ".json")
        path.write_bytes(path.read_bytes() + b" ")
    elif change == "archive":
        path = root / intake.archive.PUBLIC
        path.write_bytes(path.read_bytes() + b" ")
    else:
        allowed = [next(s for s in intake.archive.reference.SOURCES if s != source)]
    with pytest.raises((ValueError, PermissionError)):
        if action == "read":
            intake.read_import(root, saved["knowledge_id"], actor_id="local_student", readable_ids=allowed)
        else:
            intake.import_workflow_draft(root, slot, actor_id="local_student", readable_ids=allowed)
    assert database.read_bytes() == before


def test_publication_validator_still_blocks_workflow_source(sample):
    root, _, slot, source = sample
    # The owner may also hold reviewer role; source support remains an independent gate.
    saved = intake.import_workflow_draft(root, slot, actor_id="local_reviewer", readable_ids=[source])
    store = KnowledgeStore(root)
    card = deepcopy(saved["card"])
    card["exceptions"] = card["exceptions"] or ["Controlled validation fixture only."]
    evidence = card["supporting_evidence"][0]
    review = {"source_checks": [{"evidence_id": evidence["evidence_id"], "quote": evidence["quote"],
                                 "assessment": "Controlled engineering review attempt."}],
              "semantic_review": {"decision": "supports", "rationale": "Controlled engineering attempt, not actual approval."}}
    with pytest.raises(ValueError, match="not a registered source"):
        store.validator.validate_publication(card, review)
    assert store.get_card(saved["knowledge_id"], "local_reviewer")["status"] == "draft"


def test_missing_final_candidate_does_not_create_database(sample, monkeypatch):
    root, value, slot, source = sample
    row = value["records"][0]
    row["draft"] = None
    row["status"] = "not_run_due_to_qa"
    row["binding_status"] = "not_assessed"
    path = write(root, value)
    monkeypatch.setattr(intake, "ARCHIVE_SHA256", hashlib.sha256(path.read_bytes()).hexdigest())
    with pytest.raises(ValueError, match="not_generated"):
        intake.import_workflow_draft(root, slot, actor_id="local_student", readable_ids=[source])
    assert not (root / "runtime/knowledge.sqlite3").exists()


def test_reviewed_or_evaluator_file_is_never_read(sample):
    root, _, _, _ = sample
    (root / intake.archive.PUBLIC).with_name("formation-reviewed.public.json").write_text("NOT JSON", encoding="utf-8")
    (root / intake.archive.PUBLIC).parent.joinpath("semantic-review.public.json").write_text("SECRET_EVALUATION_SENTINEL", encoding="utf-8")
    result = call_import(sample)
    assert "SECRET_EVALUATION_SENTINEL" not in json.dumps(result)


def test_two_owners_get_separate_scoped_drafts(sample):
    root, _, slot, source = sample
    a = call_import(sample)
    b = intake.import_workflow_draft(root, slot, actor_id="local_reviewer", readable_ids=[source])
    assert a["knowledge_id"] != b["knowledge_id"]
    assert b["card"]["reader_ids"] == ["local_reviewer"]
    assert set(counts(root / "runtime/knowledge.sqlite3").values()) == {2}


def test_repeated_exact_evidence_is_deduplicated_not_silently_cut(sample):
    root, value, slot, source = sample
    _, payload, origin = intake._prepare(root, slot, "local_student", [source])
    draft = value["records"][0]["draft"]
    clauses = [draft["object"]]
    for rule in draft["rules"]:
        clauses.extend([rule["action"], *rule["exceptions"]])
        if rule["condition"] is not None:
            clauses.append(rule["condition"])
    unique = {intake._digest(q) for clause in clauses for q in clause["evidence"]}
    assert len(payload["supporting_evidence"]) == len(unique)
    assert origin["workflow_draft"] == draft


@pytest.mark.parametrize("case", ["evidence_limit", "body_limit"])
def test_conversion_limits_reject_without_creating_db(sample, monkeypatch, case):
    root, value, slot, source = sample
    row = deepcopy(value["records"][0])
    quote = row["draft"]["object"]["evidence"][0]
    metadata = {"trajectory_id": source, "source_hash": quote["source_hash"],
                "source_version": quote["source_version"]}
    # Isolate the bounded converter from source binding; these are not public results.
    if case == "evidence_limit":
        row["draft"]["rules"] = [{"condition": None,
            "action": {"text": "Controlled rule", "semantic_status": "pending",
                       "evidence": [{**quote, "char_start": i * 4 + j,
                                     "char_end": i * 4 + j + 1, "quote": "x"} for j in range(4)]},
            "exceptions": [], "semantic_status": "pending"} for i in range(8)]
        message = "evidence_limit"
    else:
        row["draft"]["rules"] = [deepcopy(row["draft"]["rules"][0]) for _ in range(8)]
        for rule in row["draft"]["rules"]:
            rule["action"]["text"] = "Long controlled action. " * 50
        message = "body must be bounded"
    monkeypatch.setattr(intake, "_load_candidate", lambda *a, **k: (row, metadata))
    with pytest.raises(ValueError, match=message):
        call_import(sample)
    assert not (root / "runtime/knowledge.sqlite3").exists()


@pytest.mark.parametrize("change", ["published", "candidate_hash", "quote", "semantic_label"])
def test_forged_authority_or_source_identity_rejected(sample, monkeypatch, change):
    root, value, _, _ = sample
    draft = value["records"][0]["draft"]
    if change == "published":
        draft["status"] = "published"
    elif change == "candidate_hash":
        draft["object"]["evidence"][0]["source_hash"] = "f" * 64
    elif change == "quote":
        draft["object"]["evidence"][0]["quote"] = "Forged original source quote."
    else:
        value["semantic_review"] = [{"slot_id": value["records"][0]["slot_id"],
            "reviewer_kind": "development_assistant", "status": "supported_with_limits",
            "findings": "Controlled scoring metadata should never be imported.", "scope": "fixture"}]
    path = write(root, value)
    monkeypatch.setattr(intake, "ARCHIVE_SHA256", hashlib.sha256(path.read_bytes()).hexdigest())
    with pytest.raises(ValueError):
        call_import(sample)
    assert not (root / "runtime/knowledge.sqlite3").exists()


def test_mapping_history_is_immutable(sample):
    call_import(sample)
    with sqlite3.connect(sample[0] / "runtime/knowledge.sqlite3") as db:
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            db.execute("DELETE FROM workflow_draft_imports")
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            db.execute("UPDATE workflow_draft_imports SET slot_id='changed'")
