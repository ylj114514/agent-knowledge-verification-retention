"""Claim split, label isolation, bounds and honest novelty/review contracts."""

import copy
import json
from pathlib import Path

import pytest

from enterprise_agent import PROJECT_ROOT
from enterprise_agent.catalog import DataCatalog
from enterprise_agent.research_dataset import (
    LABEL_FIELDS,
    audit_splits,
    build_claim_dataset,
    load_public_tasks,
)
from enterprise_agent.verification import normalize_claims


@pytest.fixture
def dataset():
    path = PROJECT_ROOT / "data/research_next/rn-v1"
    return json.loads((path / "tasks.json").read_text(encoding="utf-8"))["tasks"]


def test_main_fact_calculation_paraphrase_groups_are_disjoint(dataset):
    report = audit_splits(dataset)
    assert report["passed"]
    assert report["main_counts"] == {"train": 4, "dev": 7, "test": 10}
    assert report["counts"]["update"] == 2


@pytest.mark.parametrize("field", ["fact_group_ids", "calculation_group_ids", "paraphrase_group_ids"])
def test_same_underlying_group_across_split_is_rejected(dataset, field):
    tasks = copy.deepcopy(dataset)
    train = next(t for t in tasks if t["split"] == "train")
    test = next(t for t in tasks if t["split"] == "test")
    train[field] = test[field] = ["same_underlying_group"]
    assert not audit_splits(tasks)["passed"]


def test_public_inputs_have_no_answers_and_all_claims_validate(dataset):
    for task in dataset:
        assert not LABEL_FIELDS.intersection(task)
        assert "search_knowledge" not in task["question"]
        assert task["mechanism_check_requires_memory_search"] is False
        normalize_claims(task["claims"])


def test_loader_never_reads_gold(monkeypatch, dataset):
    original = Path.read_text
    reads = []

    def audited_read(path, *args, **kwargs):
        reads.append(path.name)
        assert "evaluation-only" not in path.name
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", audited_read)
    assert len(load_public_tasks(PROJECT_ROOT, "test")) == 10
    assert reads == ["tasks.json"]


def test_deliberate_wrong_claim_is_not_gold(dataset):
    path = PROJECT_ROOT / "data/research_next/rn-v1/labels-v2.evaluation-only.json"
    labels = {r["task_id"]: r for r in json.loads(path.read_text(encoding="utf-8"))["labels"]}
    task = next(t for t in dataset if t["task_id"] == "rn_dev_haier23_unit")
    assert task["claims"][0]["unit"] == "万元"
    assert labels[task["task_id"]]["expected_dimensions"]["unit"]["expected"] == "元"
    assert task["error_origin"] == "deliberately_injected_claim"


def test_active_support_labels_stay_within_actual_original_pages():
    catalog = DataCatalog(PROJECT_ROOT)
    path = PROJECT_ROOT / "data/research_next/rn-v1/labels-v2.evaluation-only.json"
    for label in json.loads(path.read_text(encoding="utf-8"))["labels"]:
        for ref in label["supporting_evidence"]:
            page = next(p for p in catalog._pages(ref["doc_id"]) if p["pdf_page"] == ref["pdf_page"])
            assert 1 <= ref["line_start"] <= ref["line_end"] <= len(page["text"].splitlines())
            assert ref["source_version"] == catalog._documents[ref["doc_id"]]["sha256"]
            assert ref["quote"] == "\n".join(page["text"].splitlines()[ref["line_start"] - 1:ref["line_end"]])


def test_independent_human_reviews_are_not_fabricated():
    path = PROJECT_ROOT / "data/research_next/rn-v1/labels-v2.evaluation-only.json"
    for label in json.loads(path.read_text(encoding="utf-8"))["labels"]:
        assert label["independent_human_review"] == {"status": "pending", "reviewer": None}


def test_novel_claims_do_not_claim_absolute_unseen_corpus(dataset):
    assert all(t["novelty"]["absolute_unseen"] is False for t in dataset)
    assert all(t["novelty"]["prior_corpus_exposure"] for t in dataset)


def test_bad_claim_year_does_not_prefilter_its_source(dataset):
    task = next(t for t in dataset if t["task_id"] == "rn_dev_haier24_period")
    assert task["claims"][0]["report_period"] == "2023"
    assert task["context"]["report_periods"] == ["2024"]


def test_build_refuses_to_overwrite_existing_dataset():
    with pytest.raises(FileExistsError):
        build_claim_dataset(PROJECT_ROOT, PROJECT_ROOT / "data/research_next/rn-v1", [])


def test_label_errata_preserves_original_and_is_not_agent_gain():
    folder = PROJECT_ROOT / "data/research_next/rn-v1"
    errata = json.loads((folder / "label-errata.evaluation-only.json").read_text(encoding="utf-8"))
    assert errata["kind"] == "annotation_authoring_correction_not_agent_improvement"
    assert len(errata["changes"]) == 2
    assert all(c["task_id"].startswith("rn_update_") for c in errata["changes"])
    assert (folder / "labels.evaluation-only.json").exists()
