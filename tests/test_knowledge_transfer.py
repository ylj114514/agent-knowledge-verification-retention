"""Synthetic transfer contracts, with task scope distinct from source ACLs."""

from copy import deepcopy

import pytest

from enterprise_agent.audit import AuditStore
from enterprise_agent.catalog import DataCatalog
from enterprise_agent.knowledge_store import DEFAULT_POLICY, KnowledgeStore
from enterprise_agent.knowledge_tools import KnowledgeToolService
from enterprise_agent.knowledge_validation import read_saved_candidate
from enterprise_agent.verification_store import VerificationStore

from test_knowledge_store import (
    context, corpus as corpus_fixture, payload, validation,
)

corpus = corpus_fixture


class FixtureIndex:
    index_version = "transfer-contract"
    config = {"retrieval": {"default_mode": "bm25", "top_k": 5}}

    def assert_current(self):
        return None


def method(store, doc, *, broad=True, dependency_kind="illustrative"):
    data = payload(doc, kind="method")
    data["dependencies"][0]["dependency_kind"] = dependency_kind
    if broad:
        data["conditions"]["companies"] = []
        data["conditions"]["report_periods"] = []
    draft = store.submit_draft(data, "local_reviewer")
    return store.review(draft["knowledge_id"], "approve", "local_reviewer",
                        "Source-checked synthetic method; transfer allowed only by reviewed scope", 1,
                        validation=validation(draft, store))


def service(root, doc, *, policy=None, **options):
    audit = AuditStore(root / "runtime/audit.sqlite3")
    run = audit.start_run("Synthetic method transfer", [doc["doc_id"]], mode="contract_test")
    claim = {"claim_id": "target", "statement": "Synthetic R&D verification",
             "claim_kind": "numeric_fact", "company": doc["company"],
             "report_period": doc["report_period"], "row_label": "R&D", "value": "12", "unit": "万元"}
    return KnowledgeToolService(DataCatalog(root), [doc["doc_id"]], audit,
                                run["task_id"], run["session_id"], FixtureIndex(), [claim],
                                knowledge_context={key: value for key, value in context(doc).items()
                                                   if key != "doc_ids"},
                                knowledge_policy=policy, execution_mode="contract_test", **options)


def test_reviewed_method_example_a_can_transfer_to_task_b_consistently(corpus):
    root, docs = corpus
    store = KnowledgeStore(root)
    card = method(store, docs[0])
    direct = store.search("R&D", context(docs[3]), "local_student")
    tools = service(root, docs[3])
    result = tools.dispatch("search_knowledge", {"query": "R&D"})
    assert result["ok"]
    assert [row["knowledge_id"] for row in result["results"]] == [card["knowledge_id"]]
    assert [row["knowledge_id"] for row in direct["results"]] == [card["knowledge_id"]]
    assert tools.allowed_doc_ids == [docs[3]["doc_id"]]
    assert not tools.dispatch("read_source_page", {"doc_id": docs[0]["doc_id"], "pdf_page": 1})["ok"]


def test_source_acl_not_task_scope_controls_example_readability(corpus):
    root, docs = corpus
    policy = deepcopy(DEFAULT_POLICY)
    policy["actors"]["local_student"]["doc_ids"] = [docs[3]["doc_id"]]
    store = KnowledgeStore(root, policy=policy)
    card = method(store, docs[0])
    direct = store.search("R&D", context(docs[3]), "local_student")
    result = service(root, docs[3], policy=policy).dispatch("search_knowledge", {"query": "R&D"})
    assert direct["results"] == result["results"] == []
    # The card, its ID, example source metadata and quote are not disclosed.
    assert card["knowledge_id"] not in str(result)
    assert docs[0]["sha256"] not in str(result)
    assert "Fictional A" not in str(result)


@pytest.mark.parametrize("dependency_kind", ["required", "factual"])
def test_required_sources_remain_inside_task_scope_without_poisoning_other_cards(corpus, dependency_kind):
    root, docs = corpus
    store = KnowledgeStore(root)
    denied = method(store, docs[0], dependency_kind=dependency_kind)
    allowed = method(store, docs[3])
    result = service(root, docs[3]).dispatch("search_knowledge", {"query": "R&D"})
    assert result["ok"]
    assert [row["knowledge_id"] for row in result["results"]] == [allowed["knowledge_id"]]
    rejected = next(row for row in result["excluded"] if row["knowledge_id"] == denied["knowledge_id"])
    assert "source_outside_task_documents" in rejected["reasons"]


def test_illustrative_does_not_override_object_applicability(corpus):
    root, docs = corpus
    store = KnowledgeStore(root)
    denied = method(store, docs[0], broad=False)
    allowed = method(store, docs[3])
    result = service(root, docs[3]).dispatch("search_knowledge", {"query": "R&D"})
    assert result["ok"] and [row["knowledge_id"] for row in result["results"]] == [allowed["knowledge_id"]]
    assert any(row["knowledge_id"] == denied["knowledge_id"] and
               "companies_mismatch_or_missing" in row["reasons"] for row in result["excluded"])


def test_tool_defense_filters_bad_card_and_retains_legal_results(corpus, monkeypatch):
    root, docs = corpus
    store = KnowledgeStore(root)
    allowed = method(store, docs[3])
    bad = deepcopy(allowed)
    bad.update(knowledge_id="unpublished_simulated_card", status="draft")
    tools = service(root, docs[3])
    monkeypatch.setattr(tools.knowledge_store, "search", lambda *args, **kwargs:
                        {"ok": True, "results": [bad, allowed], "excluded": []})
    result = tools.dispatch("search_knowledge", {"query": "R&D"})
    assert result["ok"]
    assert [row["knowledge_id"] for row in result["results"]] == [allowed["knowledge_id"]]
    assert result["excluded"][0]["reasons"] == ["status_draft"]


def test_frozen_research_only_exposes_search_and_blocks_mutation(corpus):
    root, docs = corpus
    tools = service(root, docs[3], readonly_knowledge=True)
    names = {tool.name for tool in tools.as_langchain_tools()}
    assert "search_knowledge" in names
    assert not {"submit_knowledge_draft", "report_knowledge_issue"}.intersection(names)
    for name, args in [("submit_knowledge_draft", {"payload": {}}),
                       ("report_knowledge_issue", {"knowledge_id": "some-id", "reason": "test"})]:
        assert not tools.dispatch(name, args)["ok"]


def test_isolated_origin_checks_only_declared_runtime_without_legacy_fallback(corpus):
    root, docs = corpus
    runtime = root / "experiment/runtime"
    audit = AuditStore(runtime / "audit.sqlite3")
    run = audit.start_run("Injected isolation provenance contract", [docs[0]["doc_id"]], mode="contract_test")
    record = {"task_id": run["task_id"], "session_id": run["session_id"], "claim_id": "origin_claim",
              "statement": "Synthetic source-provenance fixture", "status": "contradicted",
              "publication_status": "candidate_only", "evidence": payload(docs[0])["supporting_evidence"]}
    isolated = VerificationStore(runtime / "verification.sqlite3").append(record)
    legacy = VerificationStore(root / "runtime/verification.sqlite3").append(record)
    store = KnowledgeStore(root, db_path=root / "experiment/knowledge.sqlite3",
                           origin_runtime_dir=runtime, audit_db_path=audit.db_path)
    data = payload(docs[0], kind="method")
    data.update(origin_tasks=[run["task_id"]], origin_records=[isolated["record_id"]])
    draft = store.submit_draft(data, "local_reviewer")
    published = store.review(draft["knowledge_id"], "approve", "local_reviewer",
                             "Check explicit isolated fixture provenance", 1,
                             validation=validation(draft, store))
    assert published["validation"]["origin_records_checked"][0]["record_id"] == isolated["record_id"]
    assert published["validation"]["origin_tasks_checked"][0]["task_id"] == run["task_id"]
    with pytest.raises(ValueError, match="does not exist"):
        read_saved_candidate(root, legacy["record_id"], runtime_dir=runtime)
    with pytest.raises(ValueError, match="does not exist"):
        store.import_verification(legacy["record_id"], "local_reviewer")


def test_usage_reads_explicit_audit_database_not_historical_root(corpus):
    root, docs = corpus
    runtime = root / "experiment/runtime"
    audit = AuditStore(runtime / "audit.sqlite3")
    run = audit.start_run("Actual isolated read event", [docs[3]["doc_id"]], mode="contract_test")
    store = KnowledgeStore(root, db_path=root / "experiment/knowledge.sqlite3", audit_db_path=audit.db_path)
    published = method(store, docs[3])
    search_event = audit.record_event(run["task_id"], run["session_id"], "tool", "search_knowledge",
                                       result={"ok": True, "results": [published]})
    read = store.record_read(published["knowledge_id"], published["version"], "local_student",
                              run["task_id"], run["session_id"], context(docs[3]), event_id=search_event)
    original = DataCatalog(root).read_fragment(docs[3]["doc_id"], 1, 1, 4)
    event = audit.record_event(run["task_id"], run["session_id"], "tool", "read_document_fragment",
                                result=original)
    usage = store.record_usage(read["read_id"], "local_student", "needs_review", {"mode": "contract_test"},
                               tool_event_ids=[event], reason="Free method semantics not automatically verified")
    assert usage["actual_tool_observations"][0]["event_id"] == event
    assert usage["evidence_rechecked"]
    assert not (root / "runtime/audit.sqlite3").exists()
