"""Read-only quality checks use explicit source fixtures, never scoring labels."""

import hashlib
import json

import pytest

from enterprise_agent.catalog import DataCatalog
from enterprise_agent.quality_corpus import (
    CorpusQualityAuditor,
    normalized_lines,
    read_registered_source_page,
    save_quality_audit,
    text_sha256,
)


class FixtureIndex:
    index_version = "quality-fixture-index"
    manifest = {"embedding_truncated_chunks": 0}

    def __init__(self, root):
        self.catalog = DataCatalog(root)
        document = self.catalog._documents["fictional"]
        page = self.catalog._pages("fictional")[0]
        lines = page["text"].splitlines()
        self.chunks = []
        for identifier, start, end in [("whole", 1, len(lines)), ("row", 6, 6)]:
            raw = "\n".join(lines[start - 1:end])
            self.chunks.append({
                "evidence_id": identifier, "doc_id": "fictional", "company": document["company"],
                "report_period": document["report_period"], "publication_date": document["publication_date"],
                "sha256": document["sha256"], "source_version": document["sha256"],
                "pdf_page": 1, "line_start": start, "line_end": end,
                "raw_text": raw, "raw_text_sha256": text_sha256(raw),
            })

    def assert_current(self):
        pass

    def read(self, evidence_id):
        chunk = next(chunk for chunk in self.chunks if chunk["evidence_id"] == evidence_id)
        return {"ok": True, **chunk, "index_version": self.index_version}


@pytest.fixture
def quality_root(tmp_path):
    text = ("【模拟开发资料】\n企业：虚构质量样本公司\n报告期：2024\n"
            "指标口径：合并范围研发投入总额。\n单位：万元\n研发投入总额 | 250\n"
            "说明：研发投入包括费用化和资本化部分。")
    corpus, raw = tmp_path / "data" / "corpus", tmp_path / "data" / "raw"
    corpus.mkdir(parents=True)
    raw.mkdir()
    (raw / "fictional.txt").write_text(text, encoding="utf-8", newline="\n")
    (corpus / "fictional.json").write_text(json.dumps([{
        "pdf_page": 1, "printed_page": None, "parse_status": "synthetic_fixture_checked", "text": text,
    }], ensure_ascii=False), encoding="utf-8")
    (corpus / "catalog.json").write_text(json.dumps([{
        "doc_id": "fictional", "company": "虚构质量样本公司", "report_period": "2024",
        "publication_date": "2025-03-01", "sha256": hashlib.sha256((raw / "fictional.txt").read_bytes()).hexdigest(),
        "raw_path": "data/raw/fictional.txt", "pages_path": "data/corpus/fictional.json",
        "url": None, "is_synthetic": True,
    }], ensure_ascii=False), encoding="utf-8")
    return tmp_path


def auditor(root):
    return CorpusQualityAuditor(root, FixtureIndex(root))


def test_traceability_exact_original_location_and_heuristic_context(quality_root):
    instance = auditor(quality_root)
    whole, row = [instance.trace_chunk(chunk) for chunk in instance.index.chunks]
    assert whole["fragment_matches_parsed_span"] and whole["metadata_matches_registration"]
    assert row["original_location"]["line_start"] == row["original_location"]["line_end"] == 6
    assert row["unit_headers"][0]["line_start"] == 5
    assert not row["unit_headers"][0]["within_fragment"]
    assert all(finding["kind"] == "heuristic_pending_review" for finding in row["risks"])
    assert row["content_review_status"] == "pending"
    assert row["sidecar_role"] == "read_only_navigation_not_agent_memory"


def test_audit_reads_no_evaluation_labels_and_does_not_modify_sources(quality_root, monkeypatch):
    from pathlib import Path
    previous_read = Path.read_text
    old_bytes = {path: path.read_bytes() for path in (quality_root / "data").rglob("*") if path.is_file()}

    def guarded(path, *args, **kwargs):
        if "evaluation" in path.parts:
            raise AssertionError("Quality audit must never load evaluation labels")
        return previous_read(path, *args, **kwargs)
    monkeypatch.setattr(Path, "read_text", guarded)
    report, traces = auditor(quality_root).audit(sample_locations=[("fictional", 1)])
    assert report["source_hash_verified_count"] == 1
    assert report["fragment_span_equal_count"] == report["metadata_equal_count"] == 2
    assert report["source_page_checks"][0]["binding"]["normalized_text_equal"]
    assert not report["corpus_modified"] and not report["index_modified"]
    assert len(traces) == 2
    assert all(path.read_bytes() == content for path, content in old_bytes.items())


def test_fragment_actual_errors_are_observed_not_heuristic(quality_root):
    instance = auditor(quality_root)
    chunk = {**instance.index.chunks[0], "raw_text": "wrong text", "source_version": "wrong version"}
    result = instance.trace_chunk(chunk)
    observed = {item["code"] for item in result["risks"] if item["kind"] == "observed"}
    assert {"fragment_text_or_bounds_mismatch", "fragment_source_metadata_mismatch",
            "fragment_body_hash_mismatch"} <= observed


def test_original_source_hash_path_and_page_constraints(quality_root):
    catalog = DataCatalog(quality_root)
    page = read_registered_source_page(quality_root, "fictional", 1, catalog)
    assert page["source_hash_verified"] and page["layout_not_verified"] and page["is_synthetic"]
    with pytest.raises(ValueError):
        read_registered_source_page(quality_root, "fictional", 2, catalog)
    catalog._documents["fictional"]["raw_path"] = "../escape.txt"
    with pytest.raises(ValueError):
        read_registered_source_page(quality_root, "fictional", 1, catalog)
    catalog._documents["fictional"]["raw_path"] = "data/raw/fictional.txt"
    (quality_root / "data" / "raw" / "fictional.txt").write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError):
        read_registered_source_page(quality_root, "fictional", 1, catalog)


def test_strict_normalization_does_not_join_number_tokens():
    assert normalized_lines("X    1500\nY  2") == normalized_lines("X 1500\nY 2")
    assert normalized_lines("X 1 500") != normalized_lines("X 1500")
    assert normalized_lines("X\n1500") != normalized_lines("X 1500")


def test_source_read_difference_is_not_declared_financial_error(quality_root):
    path = quality_root / "data" / "corpus" / "fictional.json"
    pages = json.loads(path.read_text(encoding="utf-8"))
    pages[0]["text"] = pages[0]["text"].replace("250", "2 50")
    path.write_text(json.dumps(pages, ensure_ascii=False), encoding="utf-8")
    result = auditor(quality_root).compare_evidence("whole")
    assert not result["binding"]["normalized_text_equal"]
    assert result["binding"]["nonwhitespace_characters_equal"]
    assert any(item["code"] == "source_token_spacing_difference" for item in result["risks"])
    assert result["content_review_status"] == "pending"


def test_quality_artifacts_are_new_and_bounded(quality_root):
    target = quality_root / "artifacts" / "rag_quality" / "old"
    target.mkdir(parents=True)
    (target / "corpus_audit.json").write_text("old", encoding="utf-8")
    with pytest.raises(FileExistsError):
        save_quality_audit(quality_root, target)
    with pytest.raises(ValueError):
        save_quality_audit(quality_root, quality_root / "data" / "indexes" / "current")
