"""Actual bounded source/Decimal/candidate checks on explicit fictional fixtures."""

import hashlib
import json
import sqlite3

import pytest
from pydantic import ValidationError

from enterprise_agent.audit import AuditStore
from enterprise_agent.catalog import DataCatalog
from enterprise_agent.verification import (
    VerificationClaim,
    VerificationValidationError,
    normalize_claims,
    render_verification_report,
    validate_verification_report,
)
from enterprise_agent.verification_store import VerificationStore
from enterprise_agent.verification_tools import VerificationToolService


class SourceIndex:
    index_version = "verification-source-fixture"
    config = {"retrieval": {"default_mode": "bm25", "top_k": 5, "candidate_k": 20, "rrf_k": 60}}

    def __init__(self, catalog):
        self.catalog = catalog
        self.changed = False

    def assert_current(self):
        if self.changed:
            raise ValueError("Fixture index changed; rebuild required")

    def read(self, evidence_id, doc_ids=None, available_on=None):
        if evidence_id not in {"fixture:alpha:full", "fixture:alpha:row", "fixture:alpha:bad",
                               "fixture:beta:full"}:
            raise ValueError("Unknown fixture identifier")
        doc_id = evidence_id.split(":")[1]
        if doc_id not in doc_ids:
            raise ValueError("outside task scope")
        start, count = (6, 1) if evidence_id.endswith(":row") else (1, 8)
        if evidence_id.endswith(":bad"):
            start, count = 7, 1
        result = self.catalog.read_fragment(doc_id, 1, start_line=start, max_lines=count)
        return {**result, "evidence_id": evidence_id, "source_version": result["sha256"],
                "index_version": self.index_version}


@pytest.fixture
def source_root(tmp_path):
    corpus = tmp_path / "data" / "corpus"
    raw = tmp_path / "data" / "raw"
    corpus.mkdir(parents=True)
    raw.mkdir()
    documents = []
    for doc_id, period, published in [("alpha", "2023", "2024-03-01"),
                                      ("beta", "2024", "2025-03-01")]:
        text = (f"【模拟资料，不是真实披露】\n企业：虚构企业\n报告期：{period}\n"
                "指标口径：合并范围研发投入总额及营业收入。\n单位：万元\n"
                "研发投入总额 | 1500\n营业收入 | 100000\n"
                "说明：研发投入包括费用化和资本化部分。")
        path = raw / f"{doc_id}.txt"
        path.write_text(text, encoding="utf-8")
        (corpus / f"{doc_id}.json").write_text(json.dumps([{
            "pdf_page": 1, "printed_page": None, "text": text,
            "parse_status": "synthetic_fixture_checked",
        }], ensure_ascii=False), encoding="utf-8")
        documents.append({
            "doc_id": doc_id, "company": "虚构企业", "report_period": period,
            "publication_date": published, "url": None, "is_synthetic": True,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "raw_path": f"data/raw/{doc_id}.txt", "pages_path": f"data/corpus/{doc_id}.json",
        })
    (corpus / "catalog.json").write_text(json.dumps(documents, ensure_ascii=False), encoding="utf-8")
    return tmp_path


def make_service(root, claims=None, options=None):
    catalog = DataCatalog(root)
    audit = AuditStore(root / "runtime" / "audit.sqlite3")
    run = audit.start_run("核验工具合同", ["alpha", "beta"], mode="contract_test")
    index = SourceIndex(catalog)
    service = VerificationToolService(catalog, ["alpha", "beta"], audit,
                                      run["task_id"], run["session_id"], index,
                                      claims or [claim()], options)
    return service, audit


def claim(**overrides):
    return {"claim_id": "rd", "claim_kind": "numeric_fact",
            "statement": "虚构企业2023年度研发投入总额1500万元。",
            "company": "虚构企业", "report_period": "2023", "row_label": "研发投入总额",
            "value": "1500", "unit": "万元", "evidence_ids": ["fixture:alpha:full"],
            **overrides}


def read_check(service, identifier="fixture:alpha:full", claim_id="rd"):
    assert service.dispatch("read_evidence_context", {"evidence_id": identifier})["ok"]
    return service.dispatch("check_claim", {"claim_id": claim_id})


@pytest.mark.parametrize("changes,status,issue", [
    ({}, "supported", None),
    ({"unit": "亿元"}, "contradicted", "unit_or_metric_mismatch"),
    ({"value": "1600"}, "contradicted", "unsupported_citation"),
    ({"report_period": "2024"}, "contradicted", "company_or_period_mismatch"),
    ({"company": "其他公司"}, "contradicted", "company_or_period_mismatch"),
    ({"row_label": "净利润"}, "insufficient_evidence", "unsupported_citation"),
    ({"company": None}, "needs_human_review", None),
    ({"unit": "万元人民币"}, "needs_human_review", "unit_or_metric_mismatch"),
    ({"source_version": "old-source"}, "needs_human_review", "missing_source_metadata"),
    ({"required_context": ["不存在的其他限制"]}, "insufficient_evidence", "context_omission"),
])
def test_numeric_outcomes_use_actual_source(source_root, changes, status, issue):
    service, audit = make_service(source_root, [claim(**changes)])
    result = read_check(service)
    assert result["ok"] and result["status"] == status, result
    if issue:
        assert issue in result["issue_types"]
    assert audit.events(service.task_id)[-1]["name"] == "check_claim"
    assert result["evidence"][0]["raw_text"]
    if status == "supported":
        assert result["source_rechecks"][0]["source_file_hash_verified"]
        assert "statement" in result["unverified_scope"][0]


def test_fragment_exact_typo_and_actual_omission(source_root):
    service, _ = make_service(source_root)
    text = service.catalog._pages("alpha")[0]["text"]
    for identifier, submitted, context, expected, issue in [
        ("complete", text, ["合并范围"], "supported", None),
        ("typo", text.replace("1500", "1600"), [], "contradicted", "parse_error"),
        ("omitted", text.replace("指标口径：合并范围研发投入总额及营业收入。\n", ""),
         ["合并范围"], "contradicted", "context_omission"),
        ("unknown_context", text, ["不在原文的限制"], "insufficient_evidence", "context_omission"),
    ]:
        service, _ = make_service(source_root, [claim(claim_id=identifier,
            claim_kind="fragment_fidelity", submitted_text=submitted, required_context=context)])
        result = read_check(service, claim_id=identifier)
        assert result["status"] == expected, result
        if issue:
            assert issue in result["issue_types"]


def test_unread_unknown_and_date_excluded_evidence_not_proof(source_root):
    service, _ = make_service(source_root)
    assert not service.dispatch("check_claim", {"claim_id": "rd"})["ok"]
    insufficient = service.dispatch("check_claim", {"claim_id": "rd", "evidence_ids": []})
    assert insufficient["status"] == "insufficient_evidence"
    assert not service.dispatch("read_evidence_context", {"evidence_id": "invented"})["ok"]
    bounded, _ = make_service(source_root, options={"available_on": "2024-04-01"})
    assert bounded.allowed_doc_ids == ["alpha"]
    assert not bounded.dispatch("read_evidence_context", {"evidence_id": "fixture:beta:full"})["ok"]


def test_numeric_required_context_is_not_invented_from_same_value(source_root):
    service, _ = make_service(source_root, [claim(evidence_ids=["fixture:alpha:row"],
                                               required_context=["合并范围"])])
    result = read_check(service, identifier="fixture:alpha:row")
    assert result["status"] == "insufficient_evidence"
    # Calling a reader with context does not silently substitute a wider citation.
    assert result["evidence"][0]["line_start"] == result["evidence"][0]["line_end"] == 6


def test_source_recheck_detects_modified_file_and_index(source_root):
    service, _ = make_service(source_root)
    first = read_check(service)
    assert first["status"] == "supported"
    (source_root / "data" / "raw" / "alpha.txt").write_text("changed", encoding="utf-8")
    result = service.dispatch("check_claim", {"claim_id": "rd"})
    assert result["status"] == "needs_human_review" and "parse_error" in result["issue_types"]
    assert not service.dispatch("read_source_page", {"doc_id": "alpha", "pdf_page": 1})["ok"]
    service.index.changed = True
    assert not service.dispatch("save_verification_record", {
        "claim_id": "rd", "check_ids": [first["check_id"]],
    })["ok"]


def test_full_source_read_and_path_boundary(source_root):
    service, _ = make_service(source_root)
    result = service.dispatch("read_source_page", {"doc_id": "alpha", "pdf_page": 1})
    assert result["ok"] and result["is_synthetic"] and result["source_file_hash_verified"]
    assert result["evidence_id"] in service.evidence
    assert not service.dispatch("read_source_page", {"doc_id": "alpha", "pdf_page": 2})["ok"]
    service.catalog._documents["alpha"]["raw_path"] = "../outside.txt"
    assert not service.dispatch("read_source_page", {"doc_id": "alpha", "pdf_page": 1})["ok"]


def test_multicolumn_table_and_missing_amount_stay_conservative(source_root):
    for row, status in [("研发投入总额 | 1500 | 1400", "needs_human_review"),
                        ("研发投入总额 | 未提供", "insufficient_evidence")]:
        path = source_root / "data" / "raw" / "alpha.txt"
        text = path.read_text(encoding="utf-8").replace("研发投入总额 | 1500", row)
        path.write_text(text, encoding="utf-8")
        pages_path = source_root / "data" / "corpus" / "alpha.json"
        pages = json.loads(pages_path.read_text(encoding="utf-8"))
        pages[0]["text"] = text
        pages_path.write_text(json.dumps(pages, ensure_ascii=False), encoding="utf-8")
        catalog_path = source_root / "data" / "corpus" / "catalog.json"
        documents = json.loads(catalog_path.read_text(encoding="utf-8"))
        documents[0]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        catalog_path.write_text(json.dumps(documents, ensure_ascii=False), encoding="utf-8")
        service, _ = make_service(source_root)
        assert read_check(service)["status"] == status
        # Restore fixture input for the next independently specified case.
        path.write_text(text.replace(row, "研发投入总额 | 1500"), encoding="utf-8")


def rewrite_fixture(root, raw_text, parsed_text=None, period="2023"):
    raw = root / "data" / "raw" / "alpha.txt"
    raw.write_text(raw_text, encoding="utf-8")
    pages_path = root / "data" / "corpus" / "alpha.json"
    pages = json.loads(pages_path.read_text(encoding="utf-8"))
    pages[0]["text"] = raw_text if parsed_text is None else parsed_text
    pages_path.write_text(json.dumps(pages, ensure_ascii=False), encoding="utf-8")
    catalog_path = root / "data" / "corpus" / "catalog.json"
    documents = json.loads(catalog_path.read_text(encoding="utf-8"))
    documents[0]["sha256"] = hashlib.sha256(raw.read_bytes()).hexdigest()
    documents[0]["report_period"] = period
    catalog_path.write_text(json.dumps(documents, ensure_ascii=False), encoding="utf-8")


@pytest.mark.parametrize("heading,status", [
    ("2023年度研发情况", "contradicted"),
    ("2024年度 2023年度", "needs_human_review"),
    ("2024年度研发情况", "supported"),
])
def test_table_year_binds_values_and_overrides_report_cover(source_root, heading, status):
    rewrite_fixture(source_root, f"2024年度报告\n{heading}\n单位：万元\n研发投入总额 | 1500",
                    period="2024")
    service, _ = make_service(source_root, [claim(report_period="2024")])
    result = read_check(service)
    assert result["status"] == status, result
    assert result["period_binding"]["catalog_year_alone_not_proof"]
    assert result["period_binding"]["heading"] == heading
    assert any(item["evidence_id"].startswith("source-period:") for item in result["evidence"])
    if status != "supported":
        assert "company_or_period_mismatch" in result["issue_types"]


def test_no_explicit_source_period_does_not_use_catalog_as_proof(source_root):
    rewrite_fixture(source_root, "研发情况\n单位：万元\n研发投入总额 | 1500")
    service, _ = make_service(source_root)
    assert read_check(service)["status"] == "needs_human_review"


def test_prior_year_data_can_be_supported_by_later_report_explicit_table(source_root):
    rewrite_fixture(source_root,
                    "2024年度报告\n2023年度研发情况\n单位：万元\n研发投入总额 | 1500", period="2024")
    service, _ = make_service(source_root, [claim(report_period="2023")])
    result = read_check(service)
    assert result["status"] == "supported", result
    assert result["value_period"] == "2023"
    assert result["source_cover_periods"] == [{"doc_id": "alpha", "source_cover_period": "2024"}]
    assert result["period_binding"]["years"] == ["2023"]


def test_invalid_thousands_grouping_cannot_be_silently_cleaned(source_root):
    rewrite_fixture(source_root, "2023年度资料\n单位：万元\n研发投入总额 | 1,50,0")
    service, _ = make_service(source_root)
    result = read_check(service)
    assert result["status"] == "needs_human_review"


def test_horizontal_space_audit_keeps_layout_and_number_boundaries(source_root):
    raw = "2023年度资料\n单位：万元\n研发投入总额                 1500"
    parsed = "2023年度资料\n单位：万元\n研发投入总额      1500"
    rewrite_fixture(source_root, raw, parsed)
    service, _ = make_service(source_root)
    result = read_check(service)
    assert result["status"] == "supported", result
    source_check = result["source_rechecks"][0]
    assert source_check["normalized_text_equal"] and not source_check["layout_equal"]
    assert source_check["layout_not_verified"]
    service, _ = make_service(source_root, [claim(claim_kind="fragment_fidelity")])
    assert read_check(service)["status"] == "needs_human_review"
    # A space inside a number is a token boundary, not harmless horizontal padding.
    rewrite_fixture(source_root, raw, parsed.replace("1500", "1 500"))
    service, _ = make_service(source_root)
    result = read_check(service)
    assert result["status"] == "needs_human_review" and "parse_error" in result["issue_types"]


def test_new_good_evidence_cannot_silently_replace_original_bad_citation(source_root):
    service, _ = make_service(source_root, [claim(evidence_ids=["fixture:alpha:bad"])])
    for identifier in ("fixture:alpha:bad", "fixture:alpha:full"):
        assert service.dispatch("read_evidence_context", {"evidence_id": identifier})["ok"]
    omitted = service.dispatch("check_claim", {
        "claim_id": "rd", "evidence_ids": ["fixture:alpha:full"],
    })
    assert omitted["status"] == "insufficient_evidence"
    assert "unsupported_citation" in omitted["issue_types"]
    together = service.dispatch("check_claim", {
        "claim_id": "rd", "evidence_ids": ["fixture:alpha:bad", "fixture:alpha:full"],
    })
    assert together["status"] == "needs_human_review"
    assert together["submitted_evidence_ids"] == ["fixture:alpha:bad"]
    assert together["supplemental_evidence_ids"] == ["fixture:alpha:full"]
    assert "unsupported_citation" in together["issue_types"]


def test_calculation_does_not_claim_unexecuted_scope_checks(source_root):
    service, _ = make_service(source_root, [claim(claim_kind="calculation", calculation={
        "operation": "add", "operands": ["1", "2"], "unit": "数值",
        "expected_value": "3", "expected_unit": "数值",
    })])
    result = read_check(service)
    assert result["check_methods"] == ["whitelisted_decimal_calculation"]
    assert "公司和报告期" in result["unverified_scope"]
    assert result["status"] == "needs_human_review"


@pytest.mark.parametrize("expected,status", [("1.5", "needs_human_review"), ("15", "contradicted")])
def test_calculation_checks_arithmetic_but_not_operand_meaning(source_root, expected, status):
    service, audit = make_service(source_root, [claim(claim_kind="calculation", calculation={
        "operation": "percentage", "operands": ["1500", "100000"], "unit": "万元",
        "decimal_places": 2, "expected_value": expected, "expected_unit": "%",
    })])
    result = read_check(service)
    assert result["status"] == status
    assert result["calculation"]["result"] == "1.5"
    assert result["calculation"]["scope"].startswith("arithmetic_only")
    assert any(event["event_type"] == "calculation" for event in audit.events(service.task_id))
    converted = service.dispatch("convert_unit", {"value": "1500", "from_unit": "万元",
        "to_unit": "亿元", "evidence_ids": ["fixture:alpha:full"]})
    assert converted["ok"] and converted["result"] == "0.15"


def test_saved_report_requires_actual_current_records_and_all_claims(source_root):
    service, _ = make_service(source_root)
    check = read_check(service)
    assert not service.dispatch("save_verification_record", {"claim_id": "rd", "check_ids": ["fake"]})["ok"]
    saved = service.dispatch("save_verification_record", {"claim_id": "rd", "check_ids": [check["check_id"]]})
    report = validate_verification_report({"record_ids": [saved["record_id"]], "summary": "模型说明。"}, service)
    assert report["records"][0]["status"] == "supported"
    assert report["publication_status"] == "candidate_only"
    assert "PDF页" in render_verification_report(report)
    with pytest.raises(VerificationValidationError):
        validate_verification_report({"record_ids": ["invented"], "summary": "正确"}, service)
    with pytest.raises(VerificationValidationError):
        validate_verification_report({"record_ids": [saved["record_id"]], "summary": "正确",
                                      "status": "supported"}, service)
    service.claims["second"] = VerificationClaim.model_validate(claim(claim_id="second"))
    with pytest.raises(VerificationValidationError):
        validate_verification_report({"record_ids": [saved["record_id"]], "summary": "正确"}, service)


def test_store_is_append_only_redacted_and_integrity_checked(source_root, monkeypatch):
    monkeypatch.setenv("TEST_API_KEY", "fictional-sensitive-secret")
    store = VerificationStore(source_root / "runtime" / "candidates.sqlite3")
    base = {"task_id": "task", "session_id": "session", "claim_id": "claim",
            "statement": "fictional-sensitive-secret", "status": "needs_human_review",
            "publication_status": "candidate_only"}
    first, second = store.append(base), store.append(base)
    assert first["record_id"] != second["record_id"]
    assert first["statement"] == "[REDACTED]" and first["review_status"] == "pending"
    assert store.get_record(first["record_id"]) == first
    assert len(store.list_records(task_id="task")) == 2
    with sqlite3.connect(store.db_path) as db:
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE verification_candidates SET claim_id='changed'")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("DELETE FROM verification_candidates")
    with pytest.raises(ValueError):
        store.append({**base, "publication_status": "published"})


def test_claim_bounds_no_extra_or_arbitrary_code():
    assert len(normalize_claims([claim()])) == 1
    with pytest.raises(ValueError):
        normalize_claims([claim(), claim()])
    with pytest.raises(ValueError):
        normalize_claims([])
    for changes in [{"value": "NaN"}, {"value": "1e100"}, {"reasoning": "private"},
                    {"required_context": [""]}, {"statement": "x" * 3001},
                    {"calculation": {"operation": "exec", "operands": ["1", "2"],
                                     "expected_value": "3", "expected_unit": "数值"}}]:
        with pytest.raises((ValidationError, ValueError)):
            VerificationClaim.model_validate(claim(**changes))
