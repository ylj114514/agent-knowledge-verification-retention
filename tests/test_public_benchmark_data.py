"""Controlled engineering fixtures; none of these are benchmark ability scores."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from enterprise_agent import public_benchmark_data as public

COMMIT = "a" * 40


def fixture_sources(*, invert_labels=False):
    ids = {"train": "1-train.html.csv", "val": "1-val.html.csv", "test": "1-test.html.csv"}
    annotations = {table: [[f"original statement for {split}", "second original statement"],
                           [int(invert_labels), int(not invert_labels)], "original caption"]
                   for split, table in ids.items()}
    sources = {
        "collected_data/r1_training_all.json": json.dumps(annotations).encode(),
        "collected_data/r2_training_all.json": b"{}",
        "README.md": b"Engineering fixture, not benchmark evidence",
        "LICENSE": b"Engineering fixture",
    }
    for split, table in ids.items():
        sources[f"data/{split}_id.json"] = json.dumps([table]).encode()
        sources[f"data/all_csv/{table}"] = b"name#count\nalpha#10\nbeta#2\n"
    return sources


def collect_fixture(tmp_path, monkeypatch, version="fixture-v1", *, invert_labels=False):
    sources = fixture_sources(invert_labels=invert_labels)

    def download(url):
        return sources[url.split(f"/{COMMIT}/", 1)[1]]

    monkeypatch.setattr(public, "_download", download)
    return public.collect_tabfact(tmp_path, version, commit=COMMIT,
                                  counts={"train": 1, "dev": 1, "test": 1})


def test_original_mapping_and_label_isolation(tmp_path, monkeypatch):
    manifest = collect_fixture(tmp_path, monkeypatch)
    audit = public.audit_public_dataset(tmp_path, "fixture-v1")
    assert audit["passed"] and audit["labels_read"] is False
    assert manifest["sampling"]["labels_used_for_selection"] is False
    assert manifest["selected_counts"] == {"train": 1, "dev": 1, "test": 1}
    tasks = public.load_tasks(tmp_path, "fixture-v1", "dev")
    task = tasks[0]
    assert task["official_split"] == "val" and task["language"] == "en"
    assert not (public.LABEL_FIELDS & task.keys())
    table = public.load_table(tmp_path, "fixture-v1", task["table_id"])
    assert table["headers"] == ["name", "count"]
    assert table["rows"] == [["alpha", "10"], ["beta", "2"]]
    labels = public.load_evaluator_labels(tmp_path, "fixture-v1", "dev")
    assert labels[task["sample_id"]]["label"] in (0, 1)
    assert labels[task["sample_id"]]["statement_index"] == task["statement_index"]
    mapping = public.audit_evaluator_mapping(tmp_path, "fixture-v1")
    assert mapping["passed"] and mapping["checked_samples"] == 3
    assert mapping["standard_answers_in_output"] is False


def test_selection_is_independent_of_label_values(tmp_path, monkeypatch):
    first = collect_fixture(tmp_path, monkeypatch, "fixture-v1")
    second = collect_fixture(tmp_path, monkeypatch, "fixture-v2", invert_labels=True)
    assert first["selected_sample_ids"] == second["selected_sample_ids"]
    for split in ("train", "dev", "test"):
        first_task = public.load_tasks(tmp_path, "fixture-v1", split)[0]
        second_task = public.load_tasks(tmp_path, "fixture-v2", split)[0]
        assert first_task["statement"] == second_task["statement"]
        original = public.load_evaluator_labels(tmp_path, "fixture-v1", split)
        inverted = public.load_evaluator_labels(tmp_path, "fixture-v2", split)
        assert original[first_task["sample_id"]]["label"] != inverted[second_task["sample_id"]]["label"]


def test_public_catalog_does_not_read_annotation_or_evaluator(tmp_path, monkeypatch):
    collect_fixture(tmp_path, monkeypatch)
    original_read_text = Path.read_text

    def guarded(path, *args, **kwargs):
        if "evaluator" in path.parts or "collected_data" in path.parts:
            raise AssertionError("Public catalog attempted to read official answers")
        return original_read_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", guarded)
    catalog = public.PublicBenchmarkCatalog(tmp_path, "fixture-v1")
    task = catalog.tasks("train")[0]
    assert catalog.table(task["table_id"])["row_count"] == 2
    assert "alpha#10" in catalog.read_raw_csv(task["table_id"])["raw_text"]


def test_hash_and_csv_conversion_drift_rejected(tmp_path, monkeypatch):
    collect_fixture(tmp_path, monkeypatch)
    directory = public.dataset_directory(tmp_path, "fixture-v1")
    task = public.load_tasks(tmp_path, "fixture-v1", "train")[0]
    table_id = task["table_id"]
    raw = directory / "raw" / "data" / "all_csv" / table_id
    original = raw.read_bytes()
    raw.write_bytes(original.replace(b"10", b"100"))
    with pytest.raises(ValueError, match="CSV hash"):
        public.load_table(tmp_path, "fixture-v1", table_id)
    raw.write_bytes(original)
    converted = directory / "corpus" / "tables" / f"{table_id}.json"
    value = json.loads(converted.read_text(encoding="utf-8"))
    value["rows"][0][1] = "100"
    converted.write_text(json.dumps(value), encoding="utf-8")
    with pytest.raises(ValueError, match="differs from original"):
        public.load_table(tmp_path, "fixture-v1", table_id)


def test_audit_detects_task_labels_and_split_collision(tmp_path, monkeypatch):
    collect_fixture(tmp_path, monkeypatch)
    directory = public.dataset_directory(tmp_path, "fixture-v1")
    task = public.load_tasks(tmp_path, "fixture-v1", "train")[0]
    task.update(split="dev", official_split="val", label=1)
    (directory / "tasks" / "dev.jsonl").write_text(json.dumps(task) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Evaluator-only"):
        public.load_tasks(tmp_path, "fixture-v1", "dev")
    audit = public.audit_public_dataset(tmp_path, "fixture-v1")
    assert not audit["passed"]
    assert {issue["type"] for issue in audit["problems"]} >= {
        "duplicate_sample", "task_label_leak", "table_split_leak"}


def test_existing_version_and_traversal_rejected(tmp_path, monkeypatch):
    collect_fixture(tmp_path, monkeypatch)
    with pytest.raises(FileExistsError):
        collect_fixture(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="version"):
        public.load_tasks(tmp_path, "../escape", "train")
    with pytest.raises(ValueError, match="table ID"):
        public.load_table(tmp_path, "fixture-v1", "../../evaluator/train.csv")
    with pytest.raises(ValueError, match="Split"):
        public.load_tasks(tmp_path, "fixture-v1", "test/../../evaluator")


def test_original_csv_preserves_empty_cells_and_checks_shape():
    assert public.parse_original_csv(b"name#unit#value\nalpha##1,000\n") == (
        ["name", "unit", "value"], [["alpha", "", "1,000"]])
    with pytest.raises(ValueError, match="rectangular"):
        public.parse_original_csv(b"a#b\nonlyone\n")


def test_row_limit_eligibility_is_recorded_not_answer_based(tmp_path, monkeypatch):
    sources = fixture_sources()
    candidate = "0-long.html.csv"
    original = "1-train.html.csv"
    ids = [candidate, original]
    sources["data/train_id.json"] = json.dumps(ids).encode()
    annotation = json.loads(sources["collected_data/r1_training_all.json"])
    annotation[candidate] = [["long table original"], [1], "caption"]
    sources["collected_data/r1_training_all.json"] = json.dumps(annotation).encode()
    sources[f"data/all_csv/{candidate}"] = b"name#count\n" + b"alpha#10\n" * 31
    seed = next(seed for seed in range(100) if public._sha(f"{seed}|train|{candidate}".encode())
                < public._sha(f"{seed}|train|{original}".encode()))
    monkeypatch.setattr(public, "_download", lambda url: sources[url.split(f"/{COMMIT}/", 1)[1]])
    manifest = public.collect_tabfact(tmp_path, "fixture-v1", commit=COMMIT, seed=seed,
                                      counts={"train": 1, "dev": 1, "test": 1})
    assert manifest["selection_log"][0]["selection_status"] == "ineligible_row_count"
    assert manifest["selection_log"][0]["row_count"] == 31


def test_evaluator_mapping_detects_changed_original_answer(tmp_path, monkeypatch):
    collect_fixture(tmp_path, monkeypatch)
    directory = public.dataset_directory(tmp_path, "fixture-v1")
    task = public.load_tasks(tmp_path, "fixture-v1", "train")[0]
    labels = public.load_evaluator_labels(tmp_path, "fixture-v1", "train")
    value = labels[task["sample_id"]]
    value["label"] = 1 - value["label"]
    (directory / "evaluator" / "train.jsonl").write_text(json.dumps(value) + "\n", encoding="utf-8")
    audit = public.audit_evaluator_mapping(tmp_path, "fixture-v1")
    assert not audit["passed"]
    assert {problem["type"] for problem in audit["problems"]} >= {
        "label_changed_or_missing", "source_or_label_hash_mismatch"}


def test_restore_missing_originals_does_not_overwrite_or_read_answers(tmp_path, monkeypatch):
    collect_fixture(tmp_path, monkeypatch)
    directory = public.dataset_directory(tmp_path, "fixture-v1")
    task = public.load_tasks(tmp_path, "fixture-v1", "train")[0]
    original = directory / "raw" / "data" / "all_csv" / task["table_id"]
    original.unlink()
    for annotation in public.ANNOTATION_PATHS:
        (directory / "raw" / annotation).unlink()
    restored = public.restore_originals(tmp_path, "fixture-v1")
    assert restored["restored_files"] == [f"raw/data/all_csv/{task['table_id']}"]
    assert restored["existing_files_overwritten"] == 0
    assert not any((directory / "raw" / annotation).exists() for annotation in public.ANNOTATION_PATHS)
    assert public.load_table(tmp_path, "fixture-v1", task["table_id"])["row_count"] == 2
    evaluator_restore = public.restore_originals(tmp_path, "fixture-v1", include_evaluator_raw=True)
    assert set(evaluator_restore["restored_files"]) == {
        f"raw/{annotation}" for annotation in public.ANNOTATION_PATHS}
    assert public.audit_evaluator_mapping(tmp_path, "fixture-v1")["passed"]


def test_restore_existing_wrong_hash_fails_and_preserves_file(tmp_path, monkeypatch):
    collect_fixture(tmp_path, monkeypatch)
    directory = public.dataset_directory(tmp_path, "fixture-v1")
    task = public.load_tasks(tmp_path, "fixture-v1", "train")[0]
    path = directory / "raw" / "data" / "all_csv" / task["table_id"]
    path.write_bytes(b"controlled corruption: preserve for investigation")
    with pytest.raises(ValueError, match="preserved unchanged"):
        public.restore_originals(tmp_path, "fixture-v1")
    assert path.read_bytes() == b"controlled corruption: preserve for investigation"
