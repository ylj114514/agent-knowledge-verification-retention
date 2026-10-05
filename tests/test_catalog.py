import json

import pytest

from enterprise_agent.catalog import DataCatalog


@pytest.fixture
def corpus(tmp_path):
    folder = tmp_path / "data/corpus/pages"
    folder.mkdir(parents=True)
    doc = {"doc_id": "a", "company": "虚构甲", "report_period": "2024",
           "is_synthetic": True, "pages_path": "data/corpus/pages/a.json",
           "standard_answer": "NEVER_EXPOSE", "url": "synthetic://a", "sha256": "a" * 64}
    (folder.parent / "catalog.json").write_text(json.dumps([doc]), encoding="utf-8")
    (folder / "a.json").write_text(json.dumps([
        {"pdf_page": 1, "printed_page": "I", "text": "表头 单位：万元\n研发投入 120\n营业收入 1000",
         "parse_status": "text_extracted"}]), encoding="utf-8")
    return DataCatalog(tmp_path)


def test_fragment_retains_headers_units_and_location(corpus):
    fragment = corpus.read_fragment("a", 1)
    assert "万元" in fragment["text"]
    assert fragment["evidence_id"] == "a:p1:L1-3"
    assert fragment["printed_page"] == "I"
    assert corpus.find_pages("a", "研发")["matches"][0]["line"] == 2
    assert "NEVER_EXPOSE" not in json.dumps(corpus.list_documents())


def test_unknown_document_and_bounds_are_rejected(corpus):
    for args in [("a", 0), ("a", 2), ("a", 1, 1, 81), ("a", 1, True), ("../evaluation", 1)]:
        with pytest.raises(ValueError):
            corpus.read_fragment(*args)
