"""Offline fixture contracts, not model or benchmark ability results."""
import json

import pytest

from enterprise_agent import experience_data as experience


def test_caption_normalization_handles_unicode_case_and_space():
    assert experience.normalize_caption(" Ｔａｂｌｅ\n  NAME ") == "table name"


def test_statement_identity_is_chosen_independently_of_label():
    path = "collected_data/r1_training_all.json"
    first = {path: {"t.csv": [["one", "two"], [0, 1], "caption"]}}
    second = {path: {"t.csv": [["one", "two"], [1, 0], "caption"]}}
    left = experience.original_statement(first, "t.csv")
    right = experience.original_statement(second, "t.csv")
    assert left["sample_id"] == right["sample_id"]
    assert left["statement"] == right["statement"]
    assert left["label"] != right["label"]


def test_candidate_order_is_independent_of_input_order():
    assert experience.table_order(["b.csv", "a.csv"], "test") == experience.table_order(
        ["a.csv", "b.csv"], "test")


def test_new_json_refuses_overwrite(tmp_path):
    path = tmp_path / "record.json"
    experience.write_new_json(path, {"one": 1})
    with pytest.raises(FileExistsError):
        experience.write_new_json(path, {"two": 2})
    assert json.loads(path.read_text()) == {"one": 1}


@pytest.mark.parametrize("value", [[["a"], [], "caption"], [["a"], [True], "caption"]])
def test_invalid_original_annotation_is_rejected(value):
    with pytest.raises(ValueError):
        experience.original_statement({"r1.json": {"t.csv": value}}, "t.csv")


def legacy_fixture(tmp_path):
    from enterprise_agent import public_benchmark_data as public
    for version in ("pb-v1", "pb-v2"):
        base = public.dataset_directory(tmp_path, version)
        for split in experience.SPLITS:
            path = base / "tasks" / f"{split}.jsonl"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("", encoding="utf-8")
        for number in range(21):
            path = base / "raw/data/all_csv" / f"legacy-{number}.csv"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"name#count\nold#1\n")
    return tmp_path


def test_legacy_exclusion_includes_inspected_csv_and_refuses_count_drift(tmp_path):
    root = legacy_fixture(tmp_path)
    tables, records = experience.legacy_exclusions(root)
    assert len(tables) == 21 and len(records) == 48
    assert "legacy-20.csv" in tables
    extra = root / "data/public_benchmark/pb-v2/raw/data/all_csv/extra.csv"
    extra.write_bytes(b"a\nb\n")
    with pytest.raises(ValueError, match="exactly 21"):
        experience.legacy_exclusions(root)


def original_fixture(tmp_path):
    from enterprise_agent import public_benchmark_data as public
    legacy_fixture(tmp_path)
    base = public.dataset_directory(tmp_path, "pb-v2")
    annotations, raw, ids = {}, {}, {}
    for split in ("train", "val", "test"):
        ids[split] = []
        for number in range(12):
            identifier = f"{split}-{number}.csv"
            ids[split].append(identifier)
            annotations[identifier] = [[f"claim {identifier}"], [number % 2], f"caption {identifier}"]
            raw[f"data/all_csv/{identifier}"] = f"name#count\n{identifier}#{number}\n".encode()
    sources = {
        public.ANNOTATION_PATHS[0]: json.dumps(annotations).encode(),
        public.ANNOTATION_PATHS[1]: b"{}",
        "README.md": b"Offline engineering fixture",
        "LICENSE": b"Fixture"}
    sources.update({f"data/{split}_id.json": json.dumps(values).encode()
                    for split, values in ids.items()})
    records = []
    for relative, data in sources.items():
        path = base / "raw" / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        records.append({"path": f"raw/{relative}", "sha256": experience.digest(data),
                        "source_url": f"{public.RAW_BASE}/{experience.COMMIT}/{relative}",
                        "downloaded_at": "2026-10-05T00:00:00+00:00"})
    (base / "manifest.json").write_text(json.dumps({
        "upstream_commit": experience.COMMIT, "files": records}), encoding="utf-8")
    protocol = tmp_path / "docs/experience-ev1/data-protocol.md"
    protocol.parent.mkdir(parents=True)
    protocol.write_text("Offline fixture protocol, not an official data selection\n" +
                        "\n".join(f"legacy-{i}.csv" for i in range(21)), encoding="utf-8")
    return raw


def test_preserved_source_hash_is_verified_before_copy(tmp_path):
    from enterprise_agent import public_benchmark_data as public
    original_fixture(tmp_path)
    source = public.dataset_directory(tmp_path, "pb-v2") / "raw" / public.ANNOTATION_PATHS[0]
    source.write_bytes(b"changed")
    with pytest.raises(ValueError, match="hash or URL mismatch"):
        experience.copy_registered_sources(tmp_path, tmp_path / "destination")
    assert not (tmp_path / "destination").exists()


def select_fixture(tmp_path, monkeypatch, mutation=None):
    from enterprise_agent import public_benchmark_data as public
    raw = original_fixture(tmp_path)
    monkeypatch.setattr(experience, "COUNTS", {"train": 2, "dev": 2, "test": 2})
    base = tmp_path / "selected-v1"
    sources, files = experience.copy_registered_sources(tmp_path, base)
    annotations = {p: json.loads(sources[p]) for p in public.ANNOTATION_PATHS}
    ordered = {split: experience.table_order(json.loads(sources[f"data/{official}_id.json"]), official)
               for split, official in experience.SPLITS.items()}
    if mutation:
        mutation(raw, annotations, ordered)
    events, log = [], []
    selected = experience.select_candidates(
        base, annotations, ordered, set(), files, events, log,
        lambda url: raw[url.split(f"/{experience.COMMIT}/", 1)[1]], None)
    return base, selected, events, log


def test_fixed_quota_full_table_selection_is_label_isolated(tmp_path, monkeypatch):
    from enterprise_agent import public_benchmark_data as public
    base, selected, events, log = select_fixture(tmp_path, monkeypatch)
    assert {split: len(rows) for split, rows in selected.items()} == {"train": 2, "dev": 2, "test": 2}
    assert all(not public._leaks(task) for rows in selected.values() for task in rows)
    for split in experience.SPLITS:
        labels = [json.loads(line) for line in (base / "evaluator" / f"{split}.jsonl").read_text().splitlines()]
        assert sorted(row["label"] for row in labels) == [0, 1]
    assert all(row["status"] == "downloaded" for row in events)
    assert len({task["table_id"] for rows in selected.values() for task in rows}) == 6
    assert all(row["candidate_ordinal"] >= 0 for row in log)


def test_cross_split_content_and_normalized_caption_duplicates_are_skipped(tmp_path, monkeypatch):
    def mutate(raw, annotations, ordered):
        first = ordered["train"][0]
        dev0, dev1 = ordered["dev"][:2]
        raw[f"data/all_csv/{dev0}"] = raw[f"data/all_csv/{first}"]
        annotations[experience.public.ANNOTATION_PATHS[0]][dev1][2] = (
            "  " + annotations[experience.public.ANNOTATION_PATHS[0]][first][2].upper() + "\n")
    _, _, _, log = select_fixture(tmp_path, monkeypatch, mutate)
    duplicates = [row["duplicate_kind"] for row in log if row["selection_status"] == "cross_split_duplicate"]
    assert "csv_sha256" in duplicates and "normalized_caption" in duplicates


def test_ineligible_shapes_preserve_candidate_ordinals(tmp_path, monkeypatch):
    def mutate(raw, annotations, ordered):
        first, second, third = ordered["train"][:3]
        raw[f"data/all_csv/{first}"] = b"a#b\n" + b"1#2\n" * 31
        raw[f"data/all_csv/{second}"] = ("#".join(["h"] * 16) + "\n" +
                                         "#".join(["x"] * 16) + "\n").encode()
        raw[f"data/all_csv/{third}"] = b"a#b\none\n"
    _, _, _, log = select_fixture(tmp_path, monkeypatch, mutate)
    train = [row for row in log if row["split"] == "train"]
    assert [row["candidate_ordinal"] for row in train] == list(range(len(train)))
    assert [row["selection_status"] for row in train[:3]] == [
        "ineligible_row_or_column_count", "ineligible_row_or_column_count", "ineligible_shape"]


def test_download_failure_is_retried_then_raises_not_skipped(monkeypatch):
    import time
    monkeypatch.setattr(time, "sleep", lambda seconds: None)
    calls, events = [], []
    def fail(url):
        calls.append(url)
        raise OSError("fixture network unavailable")
    with pytest.raises(OSError, match="selection aborted"):
        experience.download_table("https://official.example/fixed.csv", events, fail)
    assert len(calls) == 4 and len(events) == 4
    assert all(row["status"] == "failed" for row in events)


def test_complete_adapter_uses_existing_catalog_and_both_audits(tmp_path, monkeypatch):
    from enterprise_agent import public_benchmark_data as public
    raw = original_fixture(tmp_path)
    monkeypatch.setattr(experience, "COUNTS", {"train": 2, "dev": 2, "test": 2})
    old = tmp_path / "data/public_benchmark/pb-v2"
    preserved = {path: path.read_bytes() for path in old.rglob("*") if path.is_file()}
    def download(url):
        assert (tmp_path / "artifacts/public_benchmark/ev-v1/sampling-order.public.json").exists()
        return raw[url.split(f"/{experience.COMMIT}/", 1)[1]]
    result = experience.collect_experience_data(tmp_path, fetch=download)
    assert result["audits_passed"] and result["model_calls"] == 0
    assert result["selected_counts"] == {"train": 2, "dev": 2, "test": 2}
    assert all(path.read_bytes() == data for path, data in preserved.items())
    assert public.audit_public_dataset(tmp_path, "ev-v1")["passed"]
    assert public.audit_evaluator_mapping(tmp_path, "ev-v1")["checked_samples"] == 6
    assert experience.audit_experience_data(tmp_path)["passed"]
    catalog = public.PublicBenchmarkCatalog(tmp_path, "ev-v1")
    task = catalog.tasks("train")[0]
    assert catalog.table(task["table_id"])["row_count"] == 1
    manifest = json.loads((tmp_path / "data/public_benchmark/ev-v1/manifest.json").read_text())
    assert manifest["sampling"]["labels_used_for_selection"] is True
    assert all(not public._leaks(task) for task in catalog.tasks("test"))
    with pytest.raises(FileExistsError):
        experience.collect_experience_data(tmp_path, fetch=download)


def test_failed_collection_saves_failure_and_does_not_substitute_candidates(tmp_path, monkeypatch):
    import time
    raw = original_fixture(tmp_path)
    monkeypatch.setattr(experience, "COUNTS", {"train": 2, "dev": 2, "test": 2})
    monkeypatch.setattr(time, "sleep", lambda seconds: None)
    urls = []
    def fail(url):
        urls.append(url)
        raise OSError("fixture unavailable")
    with pytest.raises(OSError, match="selection aborted"):
        experience.collect_experience_data(tmp_path, fetch=fail)
    assert len(set(urls)) == 1 and len(urls) == 4
    artifact = tmp_path / "artifacts/public_benchmark/ev-v1"
    failure = json.loads((artifact / "data-selection.public.json").read_text())
    assert failure["status"] == "failed" and failure["model_calls"] == 0
    assert failure["processed_candidates"][0]["selection_status"] == "download_failed_abort"
    assert not (tmp_path / "data/public_benchmark/ev-v1/manifest.json").exists()
    with pytest.raises(FileExistsError):
        experience.collect_experience_data(tmp_path, fetch=lambda url: raw[url])


def test_missing_or_changed_protocol_exclusion_set_stops_before_creation(tmp_path):
    raw = original_fixture(tmp_path)
    protocol = tmp_path / "docs/experience-ev1/data-protocol.md"
    protocol.write_text("Wrong registered exclusions", encoding="utf-8")
    with pytest.raises(ValueError, match="exclusion identities"):
        experience.collect_experience_data(tmp_path, fetch=lambda url: raw[url])
    assert not (tmp_path / "data/public_benchmark/ev-v1").exists()
