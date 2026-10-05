"""Toy corpus validates mechanics; fake vectors here are not BGE experiment results."""

import json
from pathlib import Path

import numpy as np
import pytest

import enterprise_agent.retrieval as retrieval
from enterprise_agent.retrieval import EvidenceIndex, build_index, load_retrieval_config


@pytest.fixture
def fixture_root(tmp_path):
    config = json.loads((Path(__file__).resolve().parents[1] /
                         "config/retrieval.json").read_text(encoding="utf-8"))
    (tmp_path / "config").mkdir()
    (tmp_path / "config/retrieval.json").write_text(json.dumps(config), encoding="utf-8")
    pages = tmp_path / "data/corpus/pages"
    pages.mkdir(parents=True)
    docs = []
    for i, (company, period, published, text) in enumerate([
        ("虚构甲", "2023", "2024-03-01", "项目 2023年\n研发投入甲 1500 万元\n单位：万元"),
        ("虚构乙", "2024", "2025-03-01", "项目 2024年\n营业收入乙 120000 万元\n单位：万元"),
        ("虚构甲", "2024", "2025-04-01", "项目 2024年\n研发投入甲 1800 万元\n单位：万元"),
    ]):
        doc = {"doc_id": f"toy{i}", "company": company, "report_period": period,
               "publication_date": published, "sha256": str(i) * 64,
               "is_synthetic": True, "pages_path": f"data/corpus/pages/toy{i}.json"}
        docs.append(doc)
        (pages / f"toy{i}.json").write_text(json.dumps([
            {"pdf_page": 1, "printed_page": "1", "text": text,
             "parse_status": "test_fixture"}], ensure_ascii=False), encoding="utf-8")
    (tmp_path / "data/corpus/catalog.json").write_text(json.dumps(docs), encoding="utf-8")
    (tmp_path / "data/evaluation").mkdir()
    (tmp_path / "data/evaluation/secret.json").write_text("LABEL_NOT_FOR_INDEX", encoding="utf-8")
    return tmp_path


def test_bm25_raw_read_and_filters_before_ranking(fixture_root):
    manifest = build_index(fixture_root, include_bge=False)
    index = EvidenceIndex(fixture_root)
    assert manifest["chunk_count"] == 3
    found = index.search("研发投入甲", mode="bm25", companies=["虚构甲"],
                         report_periods=["2023"], available_on="2024-03-01")
    assert found["eligible_chunk_count"] == 1
    assert found["results"][0]["doc_id"] == "toy0"
    assert index.search("研发投入", mode="bm25", available_on="2023-12-31")["results"] == []
    read = index.read(index.chunks[0]["evidence_id"], doc_ids=["toy0"],
                      available_on="2024-03-01")
    assert read["raw_text"] == "项目 2023年\n研发投入甲 1500 万元\n单位：万元"
    assert read["text"].startswith("L1: 项目")
    assert read["source_version"] == "0" * 64
    with pytest.raises(ValueError, match="outside"):
        index.read(index.chunks[0]["evidence_id"], doc_ids=["toy1"])
    with pytest.raises(ValueError, match="outside"):
        index.read(index.chunks[2]["evidence_id"], available_on="2025-03-31")


def test_labels_not_indexed_and_registered_path_guard(fixture_root):
    manifest = build_index(fixture_root, include_bge=False)
    assert all(path.startswith("data/corpus/") for path in manifest["source_inputs"])
    text = (fixture_root / "data/indexes/current/chunks.jsonl").read_text(encoding="utf-8")
    assert "LABEL_NOT_FOR_INDEX" not in text
    docs = json.loads((fixture_root / "data/corpus/catalog.json").read_text())
    docs[0]["pages_path"] = "data/evaluation/secret.json"
    (fixture_root / "data/corpus/catalog.json").write_text(json.dumps(docs))
    with pytest.raises(ValueError, match="corpus"):
        build_index(fixture_root, include_bge=False)


def test_source_and_artifact_drift_force_rebuild(fixture_root):
    build_index(fixture_root, include_bge=False)
    file = fixture_root / "data/corpus/pages/toy0.json"
    file.write_text(file.read_text(encoding="utf-8") + " ", encoding="utf-8")
    with pytest.raises(ValueError, match="Corpus changed"):
        EvidenceIndex(fixture_root)
    build_index(fixture_root, include_bge=False)
    chunks = fixture_root / "data/indexes/current/chunks.jsonl"
    chunks.write_text(chunks.read_text(encoding="utf-8") + " ", encoding="utf-8")
    with pytest.raises(ValueError, match="artifact hash"):
        EvidenceIndex(fixture_root)


def test_query_changes_do_not_change_index_but_chunk_changes_do(fixture_root):
    build_index(fixture_root, include_bge=False)
    config = load_retrieval_config(fixture_root)
    config["retrieval"].update(top_k=3, rrf_k=30, default_mode="bm25")
    assert EvidenceIndex(fixture_root, config).config["retrieval"]["rrf_k"] == 30
    config["chunking"]["target_chars"] += 1
    with pytest.raises(ValueError, match="settings changed"):
        EvidenceIndex(fixture_root, config)
    config["model"]["local_path"] = "../other"
    with pytest.raises(ValueError, match="safe relative"):
        load_retrieval_config(fixture_root, config)


def test_ranking_and_rrf_use_real_rank_formula_for_fixture_vectors(fixture_root, monkeypatch):
    class FixtureEncoder:
        truncated_count = 0

        def __init__(self, *args):
            pass

        def encode(self, texts, is_query=False):
            return (np.array([[1.0, 0.0]], dtype="float32") if is_query else
                    np.array([[0.4, 0.9], [0.9, 0.1], [0.8, 0.2]], dtype="float32"))

    class FixtureBM25:
        def get_scores(self, query):
            return np.array([3.0, 1.0, 2.0])

    monkeypatch.setattr(retrieval, "BGEEncoder", FixtureEncoder)
    build_index(fixture_root, include_bge=True)
    monkeypatch.setattr(retrieval, "_bm25", lambda *args: FixtureBM25())
    index = EvidenceIndex(fixture_root)
    bm = index.search("测试", mode="bm25", top_k=3)
    bg = index.search("测试", mode="bge", top_k=3)
    fused = index.search("测试", mode="rrf", top_k=3, rrf_k=60)
    assert [r["doc_id"] for r in bm["results"]] == ["toy0", "toy2", "toy1"]
    assert [r["doc_id"] for r in bg["results"]] == ["toy1", "toy2", "toy0"]
    expected = {"toy0": 1 / 61 + 1 / 63, "toy1": 1 / 63 + 1 / 61, "toy2": 2 / 62}
    for result in fused["results"]:
        assert result["score"] == pytest.approx(expected[result["doc_id"]])
    filtered = index.search("测试", mode="bge", top_k=1, doc_ids=["toy0"],
                            available_on="2024-03-01")
    assert filtered["eligible_chunk_count"] == 1
    assert filtered["results"][0]["doc_id"] == "toy0"


def test_positive_idf_has_known_single_document_value():
    bm25 = retrieval.BM25([["研发", "收入"]], k1=1.5, b=0.75)
    assert float(bm25.get_scores(["研发"])[0]) == pytest.approx(np.log(1 + 0.5 / 1.5))
    assert float(bm25.get_scores(["不存在"])[0]) == 0.0


def test_no_bge_fallback_invalid_inputs_and_empty_scope(fixture_root):
    build_index(fixture_root, include_bge=False)
    index = EvidenceIndex(fixture_root)
    with pytest.raises(ValueError, match="BGE vectors absent"):
        index.search("研发投入", mode="bge")
    assert index.search("研发投入", doc_ids=[], mode="bm25")["results"] == []
    for kwargs in ({"top_k": 0}, {"candidate_k": 1}, {"rrf_k": 0},
                   {"available_on": "2025-2-1"}, {"companies": "虚构甲"}, {"doc_ids": ["other"]}):
        with pytest.raises(ValueError):
            index.search("研发投入", mode="bm25", **kwargs)


def test_loaded_index_rechecks_sources_and_runtime(fixture_root, monkeypatch):
    build_index(fixture_root, include_bge=False)
    index = EvidenceIndex(fixture_root)
    assert index.assert_current()
    old = retrieval.implementation_hashes()
    monkeypatch.setattr(retrieval, "implementation_hashes", lambda: {**old, "retrieval.py": "changed"})
    with pytest.raises(ValueError, match="implementation changed"):
        index.assert_current()
    monkeypatch.undo()
    versions = retrieval.library_versions()
    monkeypatch.setattr(retrieval, "library_versions", lambda: {**versions, "jieba": "other"})
    with pytest.raises(ValueError, match="runtime libraries changed"):
        index.assert_current()
    monkeypatch.undo()
    page = fixture_root / "data/corpus/pages/toy0.json"
    page.write_text(page.read_text(encoding="utf-8") + " ", encoding="utf-8")
    with pytest.raises(ValueError, match="Corpus changed"):
        index.read(index.chunks[0]["evidence_id"])


def test_identity_includes_actual_payload_and_migration_checks_it(fixture_root, monkeypatch):
    class Encoder:
        truncated_count = 0
        number = 0.0

        def __init__(self, *args):
            pass

        def encode(self, texts, is_query=False):
            return np.full((len(texts), 2), self.number, dtype="float32")

    monkeypatch.setattr(retrieval, "BGEEncoder", Encoder)
    first = build_index(fixture_root, include_bge=True)
    Encoder.number = 0.5
    second = build_index(fixture_root, include_bge=True)
    assert first["source_inputs"] == second["source_inputs"]
    assert first["index_settings"] == second["index_settings"]
    assert first["index_version"] != second["index_version"]
    assert "indexed_artifacts_sha256" in second["version_identity"]
    assert "implementation_sha256" in second["version_identity"]
    assert "library_versions" in second["version_identity"]
    # Explicitly simulate the old pre-dev identity format for migration testing.
    second.pop("version_identity")
    second["index_version"] = "old-identity"
    path = fixture_root / "data/indexes/current/manifest.json"
    path.write_text(json.dumps(second), encoding="utf-8")
    updated = retrieval.refresh_legacy_identity(fixture_root)
    assert updated["indexed_artifacts_sha256"] == second["indexed_artifacts_sha256"]
    assert updated["identity_migration"]["previous_index_version"] == "old-identity"
    assert EvidenceIndex(fixture_root).index_version == updated["index_version"]
    with pytest.raises(ValueError, match="full identity"):
        retrieval.refresh_legacy_identity(fixture_root)
