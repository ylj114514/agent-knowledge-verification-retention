"""Source-grounded synthetic contract tests for knowledge publication."""

import hashlib
import json
import sqlite3

import pytest

from enterprise_agent.audit import AuditStore
from enterprise_agent.knowledge_store import KnowledgeStore
from enterprise_agent.verification_store import VerificationStore


@pytest.fixture
def corpus(tmp_path):
    (tmp_path / "data/raw").mkdir(parents=True)
    (tmp_path / "data/corpus/pages").mkdir(parents=True)
    documents = []
    for doc_id, company, year, publication, value in [
        ("old", "Fictional A", "2024", "2025-03-01", "18"),
        ("corrected", "Fictional A", "2024", "2025-04-01", "20"),
        ("prior", "Fictional A", "2023", "2024-03-01", "16"),
        ("other", "Fictional B", "2024", "2025-03-02", "12"),
    ]:
        text = f"{company} {year}\nUnit: million yuan\nR&D {value} million yuan\nIncludes expense and capitalisation."
        raw = tmp_path / f"data/raw/{doc_id}.txt"
        raw.write_text(text, encoding="utf-8")
        page_path = tmp_path / f"data/corpus/pages/{doc_id}.json"
        page_path.write_text(json.dumps([{"pdf_page": 1, "text": text, "parse_status": "fictional_checked"}]), encoding="utf-8")
        documents.append({"doc_id": doc_id, "company": company, "report_period": year,
                          "publication_date": publication, "sha256": hashlib.sha256(raw.read_bytes()).hexdigest(),
                          "raw_path": str(raw.relative_to(tmp_path)), "pages_path": str(page_path.relative_to(tmp_path)), "is_synthetic": True})
    (tmp_path / "data/corpus/catalog.json").write_text(json.dumps(documents), encoding="utf-8")
    return tmp_path, documents


def payload(doc, kind="fact", value=None, readers=None):
    evidence_id = f"{doc['doc_id']}:p1:L1-4"
    item = {"evidence_id": evidence_id, "doc_id": doc["doc_id"], "source_version": doc["sha256"]}
    result = {"kind": kind, "title": "R&D check", "body": "Read the R&D amount and table unit.",
              "why_save": "Avoid repeating unit mistakes.", "verification_plan": "Read original rows and compare exact amount/unit.",
              "conditions": {"companies": [doc["company"]], "report_periods": [doc["report_period"]], "metrics": ["R&D"], "task_types": ["knowledge_verification"]},
              "steps": ["Read original source", "Check unit", "Check period and scope"],
              "exceptions": ["Do not infer missing disclosures."], "metric_scope": "Includes expense and capitalisation",
              "supporting_evidence": [item], "dependencies": [{"doc_id": doc["doc_id"], "source_version": doc["sha256"], "evidence_ids": [evidence_id]}],
              "is_synthetic": True}
    if value is not None:
        result["fact"] = {"company": doc["company"], "report_period": doc["report_period"], "metric": "R&D", "value": value, "unit": "million yuan"}
    if readers:
        result["reader_ids"] = readers
    return result


def context(doc):
    return {"companies": [doc["company"]], "report_periods": [doc["report_period"]], "task_types": ["knowledge_verification"], "metrics": ["R&D"], "doc_ids": [doc["doc_id"]], "available_on": "2025-05-01"}


def validation(card, store):
    original = store.validator.evidence(card["supporting_evidence"][0])
    return {"source_checks": [{"evidence_id": original["evidence_id"], "quote": original["raw_text"], "assessment": "Exact original rows and unit checked."}],
            "semantic_review": {"decision": "supports", "rationale": "Explicit fictional fixture workflow approval; not independent financial review."},
            "review_mode": "program_demo", "human_review_status": "pending"}


def publish(store, doc, kind="fact", value=None):
    draft = store.submit_draft(payload(doc, kind, value), "local_reviewer")
    return store.review(draft["knowledge_id"], "approve", "local_reviewer", "Source-grounded fixture approval", 1, validation=validation(draft, store))


def test_draft_not_formal_and_restart_persistence(corpus):
    root, docs = corpus
    store = KnowledgeStore(root)
    draft = store.submit_draft(payload(docs[0]), "local_student")
    assert not store.search("R&D", context(docs[0]), "local_student")["results"]
    published = store.review(draft["knowledge_id"], "approve", "local_reviewer", "Concrete source review", 1, validation=validation(draft, store))
    found = KnowledgeStore(root).search("R&D", context(docs[0]), "local_student")["results"]
    assert found[0]["knowledge_id"] == published["knowledge_id"]
    assert found[0]["version"] == 2


def test_model_cannot_mint_status_identity_or_review(corpus):
    root, docs = corpus
    store = KnowledgeStore(root)
    for field in ("status", "version", "owner_id", "reviewer", "roles"):
        with pytest.raises(ValueError, match="program managed"):
            store.submit_draft({**payload(docs[0]), field: "published"}, "local_student")
    draft = store.submit_draft(payload(docs[0]), "local_student")
    with pytest.raises(PermissionError):
        store.review(draft["knowledge_id"], "approve", "local_student", "Approve myself", 1, validation=validation(draft, store))
    with pytest.raises(PermissionError):
        store.search("R&D", context(docs[0]), "unknown_actor")


def test_passed_boolean_and_unmatched_quote_do_not_approve(corpus):
    root, docs = corpus
    store = KnowledgeStore(root)
    draft = store.submit_draft(payload(docs[0]), "local_student")
    with pytest.raises(ValueError):
        store.review(draft["knowledge_id"], "approve", "local_reviewer", "Claimed check", 1, validation={"passed": True})
    check = validation(draft, store)
    check["source_checks"][0]["quote"] = "R&D 999 million yuan"
    with pytest.raises(ValueError, match="actual original"):
        store.review(draft["knowledge_id"], "approve", "local_reviewer", "Wrong quote", 1, validation=check)
    assert store.get_card(draft["knowledge_id"], "local_student")["version"] == 1


@pytest.mark.parametrize("wrong_value", ["999", "1", "8", "NaN"])
def test_wrong_numeric_fact_blocked_even_with_reviewer_claim(corpus, wrong_value):
    root, docs = corpus
    store = KnowledgeStore(root)
    draft = store.submit_draft(payload(docs[0], value=wrong_value), "local_reviewer")
    with pytest.raises(ValueError):
        store.review(draft["knowledge_id"], "approve", "local_reviewer", "Reviewing wrong value", 1, validation=validation(draft, store))


@pytest.mark.parametrize("field,value", [("companies", ["Wrong company"]), ("report_periods", ["2023"]), ("metrics", ["Other metric"]), ("task_types", ["unrelated_task"]), ("available_on", "2025-02-28"), ("doc_ids", ["other"]), ("doc_ids", [])])
def test_applicability_filter_before_ranking(corpus, field, value):
    root, docs = corpus
    store = KnowledgeStore(root)
    publish(store, docs[0])
    result = store.search("R&D", {**context(docs[0]), field: value}, "local_student")
    assert not result["results"] and result["excluded"]


def test_missing_constrained_context_rejected(corpus):
    root, docs = corpus
    store = KnowledgeStore(root)
    publish(store, docs[0])
    assert not store.search("R&D", {}, "local_student")["results"]


def test_acl_does_not_leak_private_card_or_exclusion(corpus):
    root, docs = corpus
    store = KnowledgeStore(root)
    draft = store.submit_draft(payload(docs[0], readers=["local_reviewer"]), "local_reviewer")
    published = store.review(draft["knowledge_id"], "approve", "local_reviewer", "Private approval", 1, validation=validation(draft, store))
    with pytest.raises(PermissionError):
        store.get_card(published["knowledge_id"], "local_student")
    with pytest.raises(PermissionError):
        store.history(published["knowledge_id"], "local_student")
    result = store.search("R&D", context(docs[0]), "local_student")
    assert not result["results"] and not result["excluded"]


def test_issue_pending_excluded_and_old_version_kept(corpus):
    root, docs = corpus
    store = KnowledgeStore(root)
    card = publish(store, docs[0])
    issue = store.report_issue(card["knowledge_id"], "local_student", "Scope uncertain; actual evidence needed", "task_x", expected_version=2)
    assert issue["card"]["status"] == "pending_review"
    assert not store.search("R&D", context(docs[0]), "local_student")["results"]
    old = store.get_card(card["knowledge_id"], "local_student", version=2)
    assert old["status"] == "published" and old["effective_status"] == "superseded"
    assert store.history(card["knowledge_id"], "local_reviewer")["events"][-1]["reason"] == "Scope uncertain; actual evidence needed"


def test_source_correction_selective_illustrative_and_new_year_preserved(corpus):
    root, docs = corpus
    store = KnowledgeStore(root)
    old, corrected, prior, other = docs
    cards = [publish(store, doc) for doc in (old, prior, other)]
    method_data = payload(old, kind="method")
    method_data["dependencies"][0]["dependency_kind"] = "illustrative"
    method = store.submit_draft(method_data, "local_reviewer")
    method = store.review(method["knowledge_id"], "approve", "local_reviewer", "Illustrative source does not bind method value", 1, validation=validation(method, store))
    result = store.notify_source_change(old["doc_id"], old["sha256"], corrected["doc_id"], "local_reviewer", "Explicit fictional correction")
    assert [item["knowledge_id"] for item in result["affected"]] == [cards[0]["knowledge_id"]]
    assert store.get_card(cards[0]["knowledge_id"], "local_student")["status"] == "pending_review"
    for card in cards[1:] + [method]:
        assert store.get_card(card["knowledge_id"], "local_student")["status"] == "published"
    annual = store.notify_source_change(prior["doc_id"], prior["sha256"], old["doc_id"], "local_reviewer", "New year does not revoke historical fact", "new_annual_report")
    assert annual["affected"] == []
    with pytest.raises(ValueError, match="new year"):
        store.notify_source_change(prior["doc_id"], prior["sha256"], old["doc_id"], "local_reviewer", "Invalid correction label")


def test_fact_cannot_use_illustrative_dependency_but_method_can_cross_docs(corpus):
    root, docs = corpus
    store = KnowledgeStore(root)
    fact_data = payload(docs[0], value="18")
    fact_data["dependencies"][0]["dependency_kind"] = "illustrative"
    fact = store.submit_draft(fact_data, "local_student")
    with pytest.raises(ValueError, match="evade source correction"):
        store.review(fact["knowledge_id"], "approve", "local_reviewer", "Cannot bypass dependency updates", 1, validation=validation(fact, store))
    method_data = payload(docs[0], kind="method")
    method_data["dependencies"][0]["dependency_kind"] = "illustrative"
    method_data["conditions"]["companies"] = []
    method_data["conditions"]["report_periods"] = []
    method = store.submit_draft(method_data, "local_reviewer")
    method = store.review(method["knowledge_id"], "approve", "local_reviewer", "General method grounded in one explicit example", 1, validation=validation(method, store))
    result = store.search("R&D", context(docs[3]), "local_student")
    assert [item["knowledge_id"] for item in result["results"]] == [method["knowledge_id"]]
    assert not store.search("R&D", {**context(docs[3]), "doc_ids": []}, "local_student")["results"]


def test_revision_new_evidence_and_optimistic_guard(corpus):
    root, docs = corpus
    store = KnowledgeStore(root)
    card = publish(store, docs[0], value="18")
    with pytest.raises(ValueError, match="Concurrent"):
        store.review(card["knowledge_id"], "modify", "local_reviewer", "Stale version", 1, changes={"body": "new"})
    revised = store.review(card["knowledge_id"], "modify", "local_reviewer", "Correction original now available", 2, changes=payload(docs[1], value="20"))
    assert revised["status"] == "pending_review" and revised["version"] == 3
    approved = store.review(card["knowledge_id"], "approve", "local_reviewer", "Rechecked corrected document", 3, validation=validation(revised, store))
    assert approved["version"] == 4 and approved["fact"]["value"] == "20"
    assert store.get_card(card["knowledge_id"], "local_reviewer", 2)["fact"]["value"] == "18"


def test_rejection_and_revocation_keep_history(corpus):
    root, docs = corpus
    store = KnowledgeStore(root)
    draft = store.submit_draft(payload(docs[0]), "local_student")
    rejected = store.review(draft["knowledge_id"], "reject", "local_reviewer", "Insufficient semantic scope", 1)
    assert rejected["status"] == "revoked"
    assert len(store.history(draft["knowledge_id"], "local_student")["revisions"]) == 2
    with pytest.raises(ValueError, match="fresh draft"):
        store.review(draft["knowledge_id"], "approve", "local_reviewer", "Cannot resurrect", 2, validation=validation(rejected, store))


def test_database_revisions_events_dependencies_immutable(corpus):
    root, docs = corpus
    store = KnowledgeStore(root)
    publish(store, docs[0])
    with sqlite3.connect(store.db_path) as db:
        for table in ("knowledge_revisions", "knowledge_events", "knowledge_dependencies"):
            with pytest.raises(sqlite3.IntegrityError, match="immutable"):
                db.execute(f"DELETE FROM {table}")


def test_duplicate_and_conflict_are_suggestions_not_replacements(corpus):
    root, docs = corpus
    store = KnowledgeStore(root)
    original = publish(store, docs[0], value="18")
    duplicate = store.submit_draft(payload(docs[0], value="18"), "local_student")
    assert duplicate["suggestions"][0]["kind"] == "merge_candidate"
    altered = payload(docs[0], value="19")
    altered["body"] = "R&D is claimed to be 19; requires source review."
    conflict = store.submit_draft(altered, "local_student")
    assert any(item["kind"] == "conflict_candidate" for item in conflict["suggestions"])
    assert store.get_card(original["knowledge_id"], "local_student")["version"] == 2


def test_original_hash_and_parsed_text_tamper_block(corpus):
    root, docs = corpus
    store = KnowledgeStore(root)
    draft = store.submit_draft(payload(docs[0]), "local_student")
    check = validation(draft, store)
    parsed = root / docs[0]["pages_path"]
    parsed.write_text(json.dumps([{"pdf_page": 1, "text": "Faked company\nUnit: yuan\nR&D 999\nFake scope"}]), encoding="utf-8")
    fresh = KnowledgeStore(root)
    with pytest.raises(ValueError, match="differs from original"):
        fresh.review(draft["knowledge_id"], "approve", "local_reviewer", "Reject corrupted parse", 1, validation=check)
    (root / docs[0]["raw_path"]).write_text("tampered original", encoding="utf-8")
    with pytest.raises(ValueError, match="hash mismatch"):
        fresh.validator.source(docs[0]["doc_id"], docs[0]["sha256"])


def test_registered_ev_identity_is_not_raw_text_hash(corpus):
    root, docs = corpus
    doc = docs[0]
    # The existing project's ev suffix identifies the chunk, not the text hash.
    text = json.loads((root / doc["pages_path"]).read_text())[0]["text"]
    evidence_id = "ev:old:p1:L1-4:1234567890abcdef1234"
    chunk = {"evidence_id": evidence_id, "doc_id": "old", "source_version": doc["sha256"],
             "pdf_page": 1, "line_start": 1, "line_end": 4,
             "raw_text_sha256": hashlib.sha256(text.encode()).hexdigest()}
    directory = root / "data/indexes/registered-fixture"
    directory.mkdir(parents=True)
    chunks = directory / "chunks.jsonl"
    chunks.write_text(json.dumps(chunk) + "\n", encoding="utf-8")
    (directory / "manifest.json").write_text(json.dumps({"indexed_artifacts_sha256": {"chunks.jsonl": hashlib.sha256(chunks.read_bytes()).hexdigest()}}), encoding="utf-8")
    (root / "config").mkdir()
    (root / "config/retrieval.json").write_text(json.dumps({"index_dir": "data/indexes/registered-fixture"}), encoding="utf-8")
    store = KnowledgeStore(root)
    result = store.validator.evidence({"evidence_id": evidence_id, "doc_id": "old", "source_version": doc["sha256"]})
    assert result["raw_text"] == text
    chunks.write_text("tampered chunk\n", encoding="utf-8")
    with pytest.raises(ValueError, match="manifest integrity"):
        KnowledgeStore(root).validator.evidence({"evidence_id": evidence_id, "doc_id": "old", "source_version": doc["sha256"]})


def test_program_demo_cannot_approve_real_fact(corpus):
    root, docs = corpus
    store = KnowledgeStore(root)
    data = payload(docs[0])
    data["is_synthetic"] = False
    draft = store.submit_draft(data, "local_student")
    with pytest.raises(ValueError, match="synthetic knowledge"):
        store.review(draft["knowledge_id"], "approve", "local_reviewer", "Not independent human", 1, validation=validation(draft, store))


def test_import_candidate_does_not_mutate_or_publish_old_store(corpus):
    root, docs = corpus
    old_store = VerificationStore(root / "runtime/verification.sqlite3")
    evidence = payload(docs[0])["supporting_evidence"][0]
    record = old_store.append({"task_id": "task_old", "session_id": "session_old", "claim_id": "old_claim", "statement": "Old supported only within checked scope", "publication_status": "candidate_only", "status": "supported", "evidence": [evidence], "claim": {"company": docs[0]["company"], "report_period": "2024", "row_label": "R&D", "value": "18", "unit": "million yuan"}, "checked_fields": ["value", "unit"]})
    before = old_store.get_record(record["record_id"])
    store = KnowledgeStore(root)
    imported = store.import_verification(record["record_id"], "local_student")
    assert imported["status"] == "draft" and imported["origin"]["import_is_not_approval"]
    assert imported["conditions"]["companies"] == [docs[0]["company"]]
    assert imported["fact"]["value"] == "18"
    assert old_store.get_record(record["record_id"]) == before
    assert not store.search("supported", context(docs[0]), "local_student")["results"]


def test_retrieval_not_use_and_real_later_evidence_events_required(corpus):
    root, docs = corpus
    store = KnowledgeStore(root)
    card = publish(store, docs[0], kind="fact", value="18")
    audit = AuditStore(root / "runtime/audit.sqlite3")
    task = audit.start_run("Check R&D", [docs[0]["doc_id"]], mode="contract_test")
    read = store.record_read(card["knowledge_id"], 2, "local_student", task["task_id"], task["session_id"], context(docs[0]))
    assert read["reuse_confirmed"] is False
    with pytest.raises(ValueError, match="model claims alone"):
        store.record_usage(read["read_id"], "local_student", "used_verified", {"passed": True})
    assert store.record_usage(read["read_id"], "local_student", "not_used", {"reason": "No matching subsequent checks"})["reuse_confirmed"] is False
    fragment = store.validator.evidence(card["supporting_evidence"][0])
    event_id = audit.record_event(task["task_id"], task["session_id"], "tool", "read_source_page", result=fragment)
    with pytest.raises(ValueError, match="do not confirm"):
        store.record_usage(read["read_id"], "local_student", "used_verified", {"unit_field_checked": "million yuan"}, [event_id], "Only read, no actual fact check")
    claim = {"claim_kind": "numeric_fact", "company": docs[0]["company"], "report_period": "2024",
             "row_label": "R&D", "value": "18", "unit": "million yuan"}
    result = {"ok": True, "claim": claim, "check_id": "fixture_actual_check", "status": "supported",
              "checked_fields": ["company", "report_period", "row_label", "value", "unit", "source_version"],
              "evidence": [fragment]}
    check_id = audit.record_event(task["task_id"], task["session_id"], "tool", "check_claim", result=result)
    used = store.record_usage(read["read_id"], "local_student", "used_verified", {"unit_field_checked": "million yuan"}, [event_id, check_id], "Program matched observed unit checks")
    assert used["evidence_rechecked"] and used["reuse_confirmed"]
    different = audit.start_run("Other session", [docs[0]["doc_id"]], mode="contract_test")
    foreign_event = audit.record_event(different["task_id"], different["session_id"], "tool", "read_source_page", result=fragment)
    with pytest.raises(ValueError, match="same task/session"):
        store.record_usage(read["read_id"], "local_student", "used_verified", {}, [foreign_event])
