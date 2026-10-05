"""Pinned, label-isolated TabFact data, shared by the existing verification Agent.

Raw annotations and evaluator labels are intentionally outside the public catalog.
The catalog never reads either, including while checking integrity.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

REPOSITORY = "https://github.com/wenhuchen/Table-Fact-Checking"
RAW_BASE = "https://raw.githubusercontent.com/wenhuchen/Table-Fact-Checking"
API_BASE = "https://api.github.com/repos/wenhuchen/Table-Fact-Checking"
DEFAULT_SEED = 20261005
DEFAULT_COUNTS = {"train": 2, "dev": 4, "test": 2}
OFFICIAL_SPLITS = {"train": "train", "dev": "val", "test": "test"}
ANNOTATION_PATHS = (
    "collected_data/r1_training_all.json",
    "collected_data/r2_training_all.json",
)
LABEL_FIELDS = {
    "label", "labels", "answer", "answers", "gold_inds", "standard_answer",
    "expected_status", "supporting_evidence", "scoring_rules", "score", "has_answer",
    "answer_session_ids", "gold_program", "standard_program",
}


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_version(version: str) -> str:
    if not isinstance(version, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", version):
        raise ValueError("Invalid public benchmark version")
    return version


def _safe_table_id(table_id: str) -> str:
    if (not isinstance(table_id, str) or not re.fullmatch(r"[a-zA-Z0-9._-]+\.csv", table_id)
            or ".." in table_id):
        raise ValueError("Invalid TabFact table ID")
    return table_id


def dataset_directory(root: Path | str, version: str) -> Path:
    return Path(root).resolve() / "data" / "public_benchmark" / _safe_version(version)


def _write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def _write_jsonl(path: Path, values: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        for value in values:
            stream.write(json.dumps(value, ensure_ascii=False) + "\n")


def parse_original_csv(data: bytes) -> tuple[list[str], list[list[str]]]:
    """TabFact originals use '#'; preserve cell strings instead of guessing numeric types."""
    text = data.decode("utf-8-sig")
    records = list(csv.reader(io.StringIO(text, newline=""), delimiter="#"))
    if len(records) < 2 or not records[0]:
        raise ValueError("Original table has no header or data rows")
    headers, rows = records[0], records[1:]
    if any(len(row) != len(headers) for row in rows):
        raise ValueError("Original table is not rectangular")
    return headers, rows


def _download(url: str) -> bytes:
    last_error = None
    for attempt in range(4):
        try:
            request = urllib.request.Request(
                url, headers={"User-Agent": "enterprise-kb-coursework-public-benchmark/1"})
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read()
        except (OSError, ValueError) as error:
            last_error = error
            if attempt < 3:
                time.sleep(min(attempt + 1, 3))
    raise OSError(f"Official source download failed: {url}") from last_error


def _record_file(base: Path, path: Path, *, role: str, source_url: str | None = None) -> dict:
    data = path.read_bytes()
    result = {"path": path.relative_to(base).as_posix(), "sha256": _sha(data),
              "bytes": len(data), "role": role}
    if source_url:
        result.update(source_url=source_url, downloaded_at=_utc())
    return result


def _leaks(value, position: str = "") -> list[str]:
    problems = []
    if isinstance(value, dict):
        for key, item in value.items():
            location = f"{position}.{key}" if position else str(key)
            if key in LABEL_FIELDS:
                problems.append(location)
            problems.extend(_leaks(item, location))
    elif isinstance(value, list):
        for number, item in enumerate(value):
            problems.extend(_leaks(item, f"{position}[{number}]"))
    return problems


def audit_public_dataset(root: Path | str, version: str) -> dict:
    """Offline audit; never needs or reads evaluator labels."""
    directory = dataset_directory(root, version)
    problems, split_tables, counts = [], {}, {}
    identifiers = set()
    for split in OFFICIAL_SPLITS:
        task_path = directory / "tasks" / f"{split}.jsonl"
        tasks = [json.loads(line) for line in task_path.read_text(encoding="utf-8").splitlines()
                 if line]
        split_tables[split] = {task["table_id"] for task in tasks}
        counts[split] = len(tasks)
        for task in tasks:
            if task["sample_id"] in identifiers:
                problems.append({"type": "duplicate_sample", "sample_id": task["sample_id"]})
            identifiers.add(task["sample_id"])
            leaks = _leaks(task)
            if leaks:
                problems.append({"type": "task_label_leak", "sample_id": task["sample_id"],
                                 "fields": leaks})
            if task["split"] != split or task["official_split"] != OFFICIAL_SPLITS[split]:
                problems.append({"type": "split_mapping", "sample_id": task["sample_id"]})
    for first, second in (("train", "dev"), ("train", "test"), ("dev", "test")):
        overlap = sorted(split_tables[first] & split_tables[second])
        if overlap:
            problems.append({"type": "table_split_leak", "splits": [first, second],
                             "table_ids": overlap})
    for path in sorted((directory / "corpus" / "tables").glob("*.json")):
        table = json.loads(path.read_text(encoding="utf-8"))
        leaks = _leaks(table)
        if leaks:
            problems.append({"type": "table_label_leak", "table_id": table.get("table_id"),
                             "fields": leaks})
        try:
            load_table(root, version, table["table_id"])
        except (ValueError, OSError, KeyError) as error:
            problems.append({"type": "table_integrity", "table_id": table.get("table_id"),
                             "error": str(error)})
    return {"audit_version": "tabfact-isolation-v1", "data_version": version,
            "passed": not problems, "problems": problems, "counts": counts,
            "table_disjoint": not any(p["type"] == "table_split_leak" for p in problems),
            "labels_read": False,
            "scope": "schema, file hashes, CSV mapping and split isolation; not semantic scoring"}


def load_tasks(root: Path | str, version: str, split: str) -> list[dict]:
    if split not in OFFICIAL_SPLITS:
        raise ValueError("Split must be train, dev or test")
    path = dataset_directory(root, version) / "tasks" / f"{split}.jsonl"
    tasks = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    if any(_leaks(task) for task in tasks):
        raise ValueError("Evaluator-only fields in public tasks")
    if any(task.get("split") != split or task.get("official_split") != OFFICIAL_SPLITS[split]
           for task in tasks):
        raise ValueError("Public task split mapping mismatch")
    return tasks


def load_table(root: Path | str, version: str, table_id: str) -> dict:
    """Read only public evidence and verify it maps to the downloaded original CSV."""
    directory = dataset_directory(root, version)
    safe_id = _safe_table_id(table_id)
    path = directory / "corpus" / "tables" / f"{safe_id}.json"
    table = json.loads(path.read_text(encoding="utf-8"))
    if _leaks(table):
        raise ValueError("Evaluator-only fields in public evidence")
    if table.get("table_id") != safe_id:
        raise ValueError("Table identity mismatch")
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    if table.get("source_version") != manifest["upstream_commit"]:
        raise ValueError("Source version mismatch")
    raw_path = directory / "raw" / "data" / "all_csv" / safe_id
    original = raw_path.read_bytes()
    if _sha(original) != table.get("original_csv_sha256"):
        raise ValueError("Original CSV hash mismatch")
    headers, rows = parse_original_csv(original)
    if headers != table.get("headers") or rows != table.get("rows"):
        raise ValueError("Converted table differs from original CSV")
    expected = next((item for item in manifest["files"]
                     if item["path"] == path.relative_to(directory).as_posix()), None)
    if not expected or expected["sha256"] != _sha(path.read_bytes()):
        raise ValueError("Converted table hash mismatch")
    return table


def load_evaluator_labels(root: Path | str, version: str, split: str) -> dict[str, dict]:
    """Evaluator ONLY. Agent code must never call this function."""
    if split not in OFFICIAL_SPLITS:
        raise ValueError("Invalid evaluator split")
    path = dataset_directory(root, version) / "evaluator" / f"{split}.jsonl"
    labels = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    if any(item["label"] not in (0, 1) for item in labels):
        raise ValueError("TabFact labels must be 0 or 1")
    return {item["sample_id"]: item for item in labels}


def audit_evaluator_mapping(root: Path | str, version: str) -> dict:
    """Evaluator-only proof that adaptation retained original statements and labels.

    Unlike the public isolation audit this deliberately reads official annotation
    labels. Its output contains mismatch types, not standard answers.
    """
    directory = dataset_directory(root, version)
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    sources = {path: json.loads((directory / "raw" / path).read_text(encoding="utf-8"))
               for path in ANNOTATION_PATHS}
    problems, checked = [], 0
    for record in manifest["files"]:
        if record["role"] in {"raw_annotation_evaluator_only", "evaluator_label_only"}:
            if _sha((directory / record["path"]).read_bytes()) != record["sha256"]:
                problems.append({"type": "source_or_label_hash_mismatch", "path": record["path"]})
    for split, official_split in OFFICIAL_SPLITS.items():
        official_ids = set(json.loads((directory / "raw" / "data" /
                                       f"{official_split}_id.json").read_text(encoding="utf-8")))
        labels = load_evaluator_labels(root, version, split)
        tasks = load_tasks(root, version, split)
        if set(labels) != {task["sample_id"] for task in tasks}:
            problems.append({"type": "label_identity_set_mismatch", "split": split})
        for task in tasks:
            identifier = task["sample_id"]
            original = sources[task["source_annotation_path"]][task["table_id"]]
            offset = task["statement_index"]
            if original[0][offset] != task["statement"]:
                problems.append({"type": "statement_changed", "sample_id": identifier})
            if identifier not in labels or labels[identifier]["label"] != original[1][offset]:
                problems.append({"type": "label_changed_or_missing", "sample_id": identifier})
            if task["table_id"] not in official_ids:
                problems.append({"type": "official_split_changed", "sample_id": identifier})
            if load_table(root, version, task["table_id"])["caption"] != original[2]:
                problems.append({"type": "caption_changed", "sample_id": identifier})
            checked += 1
    return {"audit_version": "tabfact-original-mapping-v1", "data_version": version,
            "passed": not problems, "checked_samples": checked, "problems": problems,
            "evaluator_only": True, "labels_read": True, "standard_answers_in_output": False,
            "scope": "official annotation mapping and file integrity; not Agent ability"}


class PublicBenchmarkCatalog:
    """A public-only table catalog; no company/report-period placeholders."""

    def __init__(self, root: Path | str, version: str = "pb-v1"):
        self.root, self.version = Path(root).resolve(), _safe_version(version)

    def table(self, table_id: str) -> dict:
        return load_table(self.root, self.version, table_id)

    def tasks(self, split: str) -> list[dict]:
        return load_tasks(self.root, self.version, split)

    def read_raw_csv(self, table_id: str) -> dict:
        table = self.table(table_id)
        path = dataset_directory(self.root, self.version) / "raw" / "data" / "all_csv" / table_id
        return {"table_id": table_id, "source_version": table["source_version"],
                "source_url": table["source_url"], "sha256": table["original_csv_sha256"],
                "raw_text": path.read_bytes().decode("utf-8-sig"),
                "headers": table["headers"], "rows": table["rows"]}


def restore_originals(root: Path | str, version: str, *, include_evaluator_raw: bool = False) -> dict:
    """Restore only missing pinned originals in an existing immutable dataset version.

    Existing files must already match their registered hashes; corruption is an
    error, never a reason to replace a file. Raw labelled annotation restoration
    requires the separate evaluator flag and is unnecessary for Agent tools.
    """
    directory = dataset_directory(root, version)
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    commit = manifest["upstream_commit"]
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("Manifest requires exact official repository commit")
    missing, existing = [], 0
    for record in manifest["files"]:
        relative = record["path"]
        if not relative.startswith("raw/"):
            continue
        if record["role"] == "raw_annotation_evaluator_only" and not include_evaluator_raw:
            continue
        path = (directory / relative).resolve()
        if not path.is_relative_to(directory / "raw"):
            raise ValueError("Original path escapes raw directory")
        expected_url = f"{RAW_BASE}/{commit}/{relative.removeprefix('raw/')}"
        if record.get("source_url") != expected_url:
            raise ValueError("Original source URL does not match pinned official manifest")
        if path.exists():
            if _sha(path.read_bytes()) != record["sha256"]:
                raise ValueError(f"Existing original hash mismatch; preserved unchanged: {relative}")
            existing += 1
        else:
            missing.append((path, record, expected_url))
    restored = []
    for path, record, url in missing:
        data = _download(url)
        if _sha(data) != record["sha256"]:
            raise ValueError(f"Downloaded original hash mismatch: {record['path']}")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(data)
        restored.append(record["path"])
    return {"data_version": version, "upstream_commit": commit, "restored_files": restored,
            "already_verified_files": existing, "include_evaluator_raw": include_evaluator_raw,
            "existing_files_overwritten": 0, "dataset_manifest_modified": False}


def collect_tabfact(root: Path | str, version: str = "pb-v1", *, commit: str | None = None,
                   seed: int = DEFAULT_SEED, counts: dict | None = None,
                   maximum_rows: int = 30) -> dict:
    """Label-independent fixed sample, then exact official labels to evaluator directory.

    Eligibility and ordering never inspect label values: one statement per
    original table, rectangular tables with 1..maximum_rows data rows, hash ordering
    by seed + official split + table ID. No statement/label difficulty criterion.
    """
    directory = dataset_directory(root, version)
    if directory.exists():
        raise FileExistsError("Public data version exists; select a new version, never overwrite")
    if not 1 <= maximum_rows <= 10000:
        raise ValueError("maximum_rows must be between 1 and 10000")
    counts = dict(DEFAULT_COUNTS if counts is None else counts)
    if set(counts) != set(OFFICIAL_SPLITS) or any(
            not isinstance(n, int) or n < 1 for n in counts.values()):
        raise ValueError("Counts must specify positive train/dev/test sizes")
    if commit is None:
        commit = json.loads(_download(API_BASE + "/commits/master"))["sha"]
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("Use an exact 40-character official repository commit")
    directory.mkdir(parents=True, exist_ok=False)
    files = []
    source_paths = [*ANNOTATION_PATHS, *(
        f"data/{split}_id.json" for split in OFFICIAL_SPLITS.values()), "README.md", "LICENSE"]

    def get_original(source_path):
        url = f"{RAW_BASE}/{commit}/{source_path}"
        data = _download(url)
        path = directory / "raw" / source_path
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(data)
        role = "raw_annotation_evaluator_only" if source_path in ANNOTATION_PATHS else "raw_source"
        return source_path, data, _record_file(directory, path, role=role, source_url=url)

    with ThreadPoolExecutor(max_workers=3) as pool:
        downloaded = list(pool.map(get_original, source_paths))
    raw = {path: data for path, data, _ in downloaded}
    files.extend(record for _, _, record in downloaded)
    annotations = {path: json.loads(raw[path]) for path in ANNOTATION_PATHS}
    official_ids = {split: json.loads(raw[f"data/{name}_id.json"])
                    for split, name in OFFICIAL_SPLITS.items()}
    for first, second in (("train", "dev"), ("train", "test"), ("dev", "test")):
        if set(official_ids[first]) & set(official_ids[second]):
            raise ValueError("Upstream official table splits overlap")
    selection_log, selected, all_tasks = [], {}, []
    for split, official_split in OFFICIAL_SPLITS.items():
        selected[split] = []
        candidates = sorted(official_ids[split], key=lambda table_id: _sha(
            f"{seed}|{official_split}|{table_id}".encode("utf-8")))
        labels = []
        for table_id in candidates:
            _safe_table_id(table_id)
            entries = [(path, offset, statement, value[1][offset], value[2])
                       for path, source in annotations.items()
                       if (value := source.get(table_id)) is not None
                       for offset, statement in enumerate(value[0])]
            if not entries:
                selection_log.append({"split": split, "table_id": table_id,
                                      "selection_status": "no_original_statement"})
                continue
            source_path = f"data/all_csv/{table_id}"
            _, data, file_record = get_original(source_path)
            files.append(file_record)
            try:
                headers, rows = parse_original_csv(data)
            except ValueError as error:
                selection_log.append({"split": split, "table_id": table_id,
                                      "selection_status": "ineligible_shape", "reason": str(error)})
                continue
            if len(rows) > maximum_rows:
                selection_log.append({"split": split, "table_id": table_id,
                                      "selection_status": "ineligible_row_count", "row_count": len(rows)})
                continue
            annotation_path, offset, statement, label, caption = min(entries, key=lambda item: _sha(
                f"{seed}|{table_id}|{item[0]}|{item[1]}".encode("utf-8")))
            if not isinstance(statement, str) or label not in (0, 1):
                raise ValueError("Selected original annotation violates TabFact schema")
            sample_id = f"tabfact:{Path(annotation_path).stem}:{table_id}:{offset}"
            task = {"sample_id": sample_id, "statement": statement, "table_id": table_id,
                    "split": split, "official_split": official_split, "language": "en",
                    "source_annotation_path": annotation_path, "statement_index": offset,
                    "benchmark": "TabFact", "data_version": version,
                    "source_version": commit, "is_synthetic": False}
            table = {"table_id": table_id, "caption": caption, "headers": headers, "rows": rows,
                     "row_count": len(rows), "source_version": commit,
                     "source_url": f"{RAW_BASE}/{commit}/{source_path}", "source_path": source_path,
                     "original_csv_sha256": _sha(data),
                     "raw_csv_path": f"raw/{source_path}", "language": "en"}
            table_path = directory / "corpus" / "tables" / f"{table_id}.json"
            _write_json(table_path, table)
            files.append(_record_file(directory, table_path, role="public_evidence"))
            selected[split].append(task)
            all_tasks.append(task)
            labels.append({"sample_id": sample_id, "label": label, "official_split": official_split,
                           "source_annotation_path": annotation_path, "table_id": table_id,
                           "statement_index": offset, "source_version": commit,
                           "verification_basis": "official original human annotation",
                           "label_mapping": "1=entailed; 0=refuted"})
            selection_log.append({"split": split, "table_id": table_id,
                                  "selection_status": "selected", "row_count": len(rows),
                                  "sample_id": sample_id})
            if len(selected[split]) == counts[split]:
                break
        if len(selected[split]) != counts[split]:
            raise ValueError(f"Not enough eligible original tables for {split}")
        for folder, values, role in (("tasks", selected[split], "public_task"),
                                     ("evaluator", labels, "evaluator_label_only")):
            path = directory / folder / f"{split}.jsonl"
            _write_jsonl(path, values)
            files.append(_record_file(directory, path, role=role))
    manifest = {"manifest_version": "tabfact-public-v1", "data_version": version,
                "benchmark": "TabFact", "official_repository": REPOSITORY,
                "upstream_commit": commit, "created_at": _utc(), "language": "en",
                "source_annotation_paths": list(ANNOTATION_PATHS),
                "official_label_mapping": "1=entailed; 0=refuted; labels evaluator-only",
                "sample_identity": "source annotation path + original table ID + zero-based statement offset; upstream raw format has no scalar statement ID",
                "sampling": {"seed": seed, "requested_counts": counts,
                             "maximum_data_rows": maximum_rows,
                             "table_order": "ascending SHA256(seed|official_split|original_table_id)",
                             "statement_order": "minimum SHA256(seed|table_id|annotation_path|statement_offset)",
                             "one_statement_per_table": True, "labels_used_for_selection": False,
                             "eligibility": "original rectangular CSV with 1..maximum_data_rows data rows; full table retained",
                             "scope": "exploratory official split subset of small tables; not the complete TabFact benchmark"},
                "official_split_table_counts": {s: len(v) for s, v in official_ids.items()},
                "selected_counts": {s: len(v) for s, v in selected.items()},
                "selected_sample_ids": {s: [v["sample_id"] for v in values]
                                        for s, values in selected.items()},
                "selection_log": selection_log, "files": files,
                "transformations": ["decode original CSV as UTF-8; # delimiter; preserve all cell strings",
                                    "move official labels into evaluator-only files; keep tasks/evidence label-free"],
                "not_claimed": ["complete benchmark score", "source updates", "review/ACL capability score",
                                "retrieval recall against human support labels: TabFact labels no support spans"],
                "corpus_does_not_include": ["annotation JSON", "official labels", "scoring rules"]}
    _write_json(directory / "manifest.json", manifest)
    audit = audit_public_dataset(root, version)
    _write_json(directory / "isolation-audit.json", audit)
    if not audit["passed"]:
        raise ValueError("New public dataset failed its isolation/integrity audit")
    mapping = audit_evaluator_mapping(root, version)
    _write_json(directory / "evaluator" / "mapping-audit.json", mapping)
    if not mapping["passed"]:
        raise ValueError("New public dataset failed original annotation mapping")
    return manifest
