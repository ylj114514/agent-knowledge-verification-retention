"""Controlled delivery/source contracts, never public benchmark ability scores."""

from __future__ import annotations

import copy

import pytest

from enterprise_agent.audit import AuditStore
from enterprise_agent.knowledge_prefetch import KnowledgeDelivery, build_prefetch_query
from enterprise_agent.knowledge_store import DEFAULT_POLICY, KnowledgeStore
from enterprise_agent.knowledge_usage_v3 import SCORER_VERSION, score_delivery, score_table_method
from enterprise_agent.knowledge_validation import KnowledgeValidator
from enterprise_agent.public_benchmark_data import PublicBenchmarkCatalog, load_tasks

from test_knowledge_store import context, corpus as corpus_fixture, payload, validation
from test_public_benchmark_data import collect_fixture

corpus = corpus_fixture


def _method(store, doc, *, broad=True):
    data = payload(doc, kind="method")
    data["dependencies"][0]["dependency_kind"] = "illustrative"
    if broad:
        data["conditions"]["companies"] = []
        data["conditions"]["report_periods"] = []
    draft = store.submit_draft(data, "local_reviewer")
    return store.review(draft["knowledge_id"], "approve", "local_reviewer",
                        "Controlled synthetic source-reviewed method", 1,
                        validation=validation(draft, store))


def _delivery(root, doc, *, policy=None):
    audit = AuditStore(root / "delivery/audit.sqlite3")
    run = audit.start_run("Controlled knowledge-delivery check", [doc["doc_id"]], mode="contract_test")
    store = KnowledgeStore(root, audit_db_path=audit.db_path, policy=policy)
    return KnowledgeDelivery(store, context(doc), "local_student", run["task_id"],
                             run["session_id"], audit)


def _card():
    return {"knowledge_id": "controlled-method", "version": 2, "kind": "method", "status": "published",
            "conditions": {"companies": [], "report_periods": [], "metrics": [],
                           "task_types": ["tabfact_verification"]},
            "dependencies": [{"doc_id": "train.csv", "dependency_kind": "illustrative"}]}


def _contract(card, *, semantic=False):
    return {"schema_version": SCORER_VERSION, "contract_id": "controlled-filter-count-v3",
            "knowledge_id": card["knowledge_id"], "knowledge_version": card["version"],
            "review": {"status": "reviewed", "mode": "developer_check",
                       "reason": "Controlled engineering execution contract; not independent review"},
            "semantic_review_required": semantic,
            "steps": [{"step_id": "read", "kind": "read_original_table", "requires_full_table": True},
                      {"step_id": "header", "kind": "bind_headers", "after": ["read"],
                       "columns": ["name"]},
                      {"step_id": "rows", "kind": "select_rows", "after": ["header"],
                       "require_filter": True},
                      {"step_id": "count", "kind": "table_operation", "after": ["rows"],
                       "operations": ["count"], "columns": ["name"], "require_filter": True}]}


def _observations():
    return [
        {"event_id": 10, "name": "read_table", "result": {
            "ok": True, "table_id": "test.csv", "source_version": "commit",
            "source_hash_verified": True, "original_csv_sha256": "csv-hash", "row_count": 2,
            "headers": ["name", "count"], "rows": [["alpha", "10"], ["beta", "2"]], "row_ids": [1, 2]}},
        {"event_id": 11, "name": "table_operation", "result": {
            "ok": True, "table_id": "test.csv", "source_version": "commit",
            "source_hash_verified": True, "original_csv_sha256": "csv-hash",
            "operation": "count", "header_binding": None,
            "filter_predicates": [{"column_index": 0, "header": "name", "operator": "eq", "value": "alpha"}],
            "candidate_row_ids": [1, 2], "selected_row_ids": [1], "result": "1"}},
    ]


def _table_context():
    return {"doc_ids": ["test.csv"], "task_types": ["tabfact_verification"]}


def test_not_queried_is_not_no_applicable(corpus):
    root, docs = corpus
    delivery = _delivery(root, docs[3])
    _method(delivery.store, docs[0])
    assert delivery.finalize([])["outcome"] == "not_queried"
    assert delivery.finalize([])["query_count"] == 0


def test_empty_success_and_failed_query_are_separate(corpus, monkeypatch):
    root, docs = corpus
    delivery = _delivery(root, docs[3])
    assert delivery.search("R&D")["ok"]
    assert delivery.finalize([])["outcome"] == "no_applicable_after_query"
    failing = _delivery(root, docs[3])

    def fail(*args, **kwargs):
        raise OSError("Do not expose restricted-private-source here")

    monkeypatch.setattr(failing.store, "search", fail)
    result = failing.prefetch("R&D")
    assert not result["ok"] and "restricted-private-source" not in str(result)
    summary = failing.finalize([])
    assert summary["outcome"] == "query_failed" and summary["program_prefetch_queries"] == 1


def test_found_is_not_read_or_provided(corpus):
    root, docs = corpus
    delivery = _delivery(root, docs[3])
    published = _method(delivery.store, docs[0])
    found = delivery.search("R&D")
    assert found["results"][0]["knowledge_id"] == published["knowledge_id"]
    assert delivery.finalize([])["outcome"] == "found_not_provided"
    assert delivery.store.history(published["knowledge_id"], "local_student")["reads"] == []
    assert "reviewer" not in found["results"][0]


def test_actual_provision_records_version_and_exact_auxiliary_content(corpus):
    root, docs = corpus
    delivery = _delivery(root, docs[3])
    published = _method(delivery.store, docs[0])
    supplied = delivery.record_provided(delivery.prefetch("R&D"))
    assert supplied["results"][0]["version"] == 2
    assert supplied["mode"] == "program_prefetch"
    assert supplied["model_content"]["auxiliary_knowledge"][0]["knowledge_id"] == published["knowledge_id"]
    assert supplied["provided_model_content_json"]
    assert len(delivery.store.history(published["knowledge_id"], "local_student")["reads"]) == 1
    assert delivery.record_provided({"query_event_id": supplied["query_event_id"]}) == supplied
    assert len(delivery.store.history(published["knowledge_id"], "local_student")["reads"]) == 1
    assert delivery.finalize([])["outcome"] == "needs_human_review"
    with pytest.raises(ValueError, match="actual query"):
        delivery.record_provided({"query_event_id": 9999})


def test_acl_blocks_illustrative_method_without_leaking_source(corpus):
    root, docs = corpus
    store = KnowledgeStore(root)
    published = _method(store, docs[0])
    policy = copy.deepcopy(DEFAULT_POLICY)
    policy["actors"]["local_student"]["doc_ids"] = [docs[3]["doc_id"]]
    delivery = _delivery(root, docs[3], policy=policy)
    found = delivery.prefetch("R&D")
    assert found["results"] == []
    assert published["knowledge_id"] not in str(found)
    assert docs[0]["sha256"] not in str(found)


def test_one_inapplicable_card_does_not_break_legal_result(corpus):
    root, docs = corpus
    delivery = _delivery(root, docs[3])
    denied = _method(delivery.store, docs[0], broad=False)
    allowed = _method(delivery.store, docs[3])
    found = delivery.prefetch("R&D")
    assert [item["knowledge_id"] for item in found["results"]] == [allowed["knowledge_id"]]
    assert any(item["knowledge_id"] == denied["knowledge_id"] for item in found["excluded"])


def test_version_change_after_search_is_not_silently_provided(corpus):
    root, docs = corpus
    delivery = _delivery(root, docs[3])
    card = _method(delivery.store, docs[0])
    found = delivery.prefetch("R&D")
    delivery.store.review(card["knowledge_id"], "revoke", "local_reviewer", "Controlled revoked fixture", 2)
    supplied = delivery.record_provided(found)
    assert supplied["model_content"]["auxiliary_knowledge"] == []
    assert delivery.finalize([])["outcome"] == "found_not_provided"


def test_prefetch_trusted_statement_query_has_no_label_interface():
    query = build_prefetch_query("There are three rows in the table.")
    assert "There are three" in query and len(query) <= 500
    with pytest.raises(ValueError):
        build_prefetch_query("statement", "other")
    with pytest.raises(TypeError):
        build_prefetch_query("statement", answer=1)


def test_defined_method_observes_exact_headers_rows_operation():
    card = _card()
    result = score_table_method(card, _observations(), 5, _table_context(), _contract(card))
    assert result["outcome"] == "correct_execution"
    assert result["coverage"]["matched_steps"] == 4
    assert result["tool_event_ids"] == [10, 11]
    assert result["causal_attribution"] == "not_established"


@pytest.mark.parametrize("mutation", ["bad_header", "wrong_row", "wrong_version", "wrong_hash", "wrong_operation", "no_filter", "partial_table"])
def test_unrelated_or_incomplete_operation_does_not_prove_adoption(mutation):
    card, observations = _card(), _observations()
    source, operation = observations[0]["result"], observations[1]["result"]
    if mutation == "bad_header":
        operation["filter_predicates"][0]["header"] = "invented-header"
    elif mutation == "wrong_row":
        operation["selected_row_ids"] = [999]
    elif mutation == "wrong_version":
        operation["source_version"] = "future-commit"
    elif mutation == "wrong_hash":
        operation["original_csv_sha256"] = "future-hash"
    elif mutation == "wrong_operation":
        operation["operation"] = "max"
    elif mutation == "no_filter":
        operation["filter_predicates"] = []
    else:
        source["row_ids"], source["rows"] = [1], [["alpha", "10"]]
    result = score_table_method(card, observations, 5, _table_context(), _contract(card))
    assert result["outcome"] != "correct_execution"


def test_arbitrary_calculate_or_check_claim_never_satisfies_table_method():
    card = _card()
    rows = [{"event_id": 10, "name": "calculate", "result": {"ok": True, "result": "1"}},
            {"event_id": 11, "name": "check_claim", "result": {"ok": True, "status": "supported"}}]
    result = score_table_method(card, rows, 5, _table_context(), _contract(card))
    assert result["outcome"] == "provided_no_usage" and result["coverage"]["matched_steps"] == 0


def test_unresolved_semantics_stay_pending():
    card = _card()
    result = score_table_method(card, _observations(), 5, _table_context(), _contract(card, semantic=True))
    assert result["outcome"] == "needs_human_review"


def test_inapplicable_read_is_not_automatically_misuse():
    card = _card()
    card["conditions"]["task_types"] = ["other-task"]
    result = score_table_method(card, _observations(), 5, _table_context(), _contract(card))
    assert result["outcome"] == "needs_human_review"
    actual = _observations() + [{"event_id": 12, "event_type": "knowledge_application",
                                "name": "apply_knowledge", "result": {
                                    "ok": True, "origin": "trusted_program_checkpoint",
                                    "knowledge_id": card["knowledge_id"], "version": 2}}]
    assert score_table_method(card, actual, 5, _table_context(), _contract(card))["outcome"] == "misused_inapplicable"


def test_delivery_distinguishes_provided_no_usage_from_correct_execution():
    card = _card()
    events = [
        {"event_id": 3, "event_type": "knowledge_query", "name": "search_knowledge", "result": {
            "origin": "trusted_knowledge_delivery", "ok": True, "mode": "program_prefetch", "results": [card]}},
        {"event_id": 5, "event_type": "knowledge_provision", "name": "provide_knowledge", "result": {
            "origin": "trusted_knowledge_delivery", "query_event_id": 3,
            "model_content": {"auxiliary_knowledge": [card]}}},
    ]
    contracts = {"controlled-method:2": _contract(card)}
    assert score_delivery(events, [], _table_context(), contracts)["outcome"] == "provided_no_usage"
    scored = score_delivery(events, _observations(), _table_context(), contracts)
    assert scored["outcome"] == "correct_execution" and scored["program_prefetch_queries"] == 1


def test_generic_validator_checks_original_csv_and_row_identity(tmp_path, monkeypatch):
    collect_fixture(tmp_path, monkeypatch)
    catalog = PublicBenchmarkCatalog(tmp_path, "fixture-v1")
    table = catalog.table(load_tasks(tmp_path, "fixture-v1", "train")[0]["table_id"])
    validator = KnowledgeValidator(tmp_path, public_catalog=catalog)
    item = {"doc_id": table["table_id"], "source_version": table["source_version"],
            "evidence_id": f"tabfact:{table['table_id']}:{table['original_csv_sha256'][:16]}:r1"}
    source = validator.source(item["doc_id"], item["source_version"])
    assert "company" not in source and "report_period" not in source
    evidence = validator.evidence(item)
    assert evidence["pdf_page"] is None and evidence["row_ids"] == [1]
    assert "alpha # 10" in evidence["raw_text"]
    with pytest.raises(ValueError, match="row is outside"):
        validator.evidence({**item, "evidence_id": item["evidence_id"].rsplit("r", 1)[0] + "r999"})
    with pytest.raises(ValueError, match="version"):
        validator.source(item["doc_id"], "future-version")
    with pytest.raises(ValueError, match="registered source"):
        KnowledgeValidator(tmp_path).source(item["doc_id"], item["source_version"])


def test_generic_real_source_still_requires_real_review_not_program_demo(tmp_path, monkeypatch):
    collect_fixture(tmp_path, monkeypatch)
    catalog = PublicBenchmarkCatalog(tmp_path, "fixture-v1")
    table = catalog.table(load_tasks(tmp_path, "fixture-v1", "train")[0]["table_id"])
    validator = KnowledgeValidator(tmp_path, public_catalog=catalog)
    item = {"doc_id": table["table_id"], "source_version": table["source_version"],
            "evidence_id": f"tabfact:{table['table_id']}:{table['original_csv_sha256'][:16]}:r1"}
    card = {"kind": "method", "is_synthetic": False, "steps": ["Read headers and original rows"],
            "exceptions": ["Do not infer absent table fields"], "supporting_evidence": [item],
            "dependencies": [{"doc_id": item["doc_id"], "source_version": item["source_version"],
                              "dependency_kind": "illustrative"}], "origin_records": [], "origin_tasks": []}
    check = {"review_mode": "program_demo", "human_review_status": "pending",
             "source_checks": [{"evidence_id": item["evidence_id"],
                                "quote": validator.evidence(item)["raw_text"], "assessment": "Controlled source check"}],
             "semantic_review": {"decision": "supports", "rationale": "Controlled proposed fixture decision"}}
    with pytest.raises(ValueError, match="explicit synthetic"):
        validator.validate_publication(card, check)


def test_preview_sizes_exact_content_without_faking_reads_or_provision(corpus):
    root, docs = corpus
    delivery = _delivery(root, docs[3])
    published = _method(delivery.store, docs[0])
    found = delivery.prefetch("R&D")
    preview = delivery.preview_provided(found)
    assert preview["model_content"]["auxiliary_knowledge"]
    assert delivery.store.history(published["knowledge_id"], "local_student")["reads"] == []
    assert delivery.finalize([])["outcome"] == "found_not_provided"
    actual = delivery.record_provided(found)
    assert actual["model_content"] == preview["model_content"]
    with pytest.raises(ValueError, match="real task query"):
        delivery.preview_provided({"query_event_id": 99999})


def test_preview_rechecks_revoked_card_without_leaking_body(corpus):
    root, docs = corpus
    delivery = _delivery(root, docs[3])
    card = _method(delivery.store, docs[0])
    found = delivery.prefetch("R&D")
    delivery.store.review(card["knowledge_id"], "revoke", "local_reviewer", "Controlled revoked fixture", 2)
    assert delivery.preview_provided(found)["model_content"]["auxiliary_knowledge"] == []
    assert delivery.finalize([])["outcome"] == "found_not_provided"
