"""Pre-registered ev-v1 data adaptation; never executes a model."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from enterprise_agent import public_benchmark_data as public

COMMIT = "2ab782ba42b5808076ac91fec846473aa5315a79"
SEED = 20261006
COUNTS = {"train": 12, "dev": 12, "test": 50}
SPLITS = public.OFFICIAL_SPLITS


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_new_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def normalize_caption(caption: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", caption).casefold().split())


def table_order(table_ids, official_split: str) -> list[str]:
    return sorted(table_ids, key=lambda identifier: (
        digest(f"{SEED}|{official_split}|{identifier}".encode()), identifier))


def original_statement(annotations: dict, table_id: str) -> dict:
    """Choose candidate identity before inspecting its binary label."""
    entries = []
    for path, source in annotations.items():
        value = source.get(table_id)
        if value is None:
            continue
        if (not isinstance(value, list) or len(value) != 3
                or not isinstance(value[0], list) or not isinstance(value[1], list)
                or len(value[0]) != len(value[1]) or not isinstance(value[2], str)):
            raise ValueError("Invalid original annotation schema")
        for offset, statement in enumerate(value[0]):
            if not isinstance(statement, str):
                raise ValueError("Original statement must be text")
            entries.append((path, offset, statement, value[2]))
    if not entries:
        raise ValueError("No original statement")
    path, offset, statement, caption = min(entries, key=lambda item: (
        digest(f"{SEED}|{table_id}|{item[0]}|{item[1]}".encode()), item[0], item[1]))
    label = annotations[path][table_id][1][offset]
    if type(label) is not int or label not in (0, 1):
        raise ValueError("Official binary label required")
    return {"sample_id": f"tabfact:{Path(path).stem}:{table_id}:{offset}",
            "source_annotation_path": path, "statement_index": offset,
            "statement": statement, "caption": caption, "label": label}


def legacy_exclusions(root: Path) -> tuple[list[str], list[dict]]:
    tables, sources = set(), []
    for version in ("pb-v1", "pb-v2"):
        base = public.dataset_directory(root, version)
        for split in SPLITS:
            path = base / "tasks" / f"{split}.jsonl"
            data = path.read_bytes()
            tables.update(row["table_id"] for row in (
                json.loads(line) for line in data.decode("utf-8").splitlines() if line))
            sources.append({"path": path.relative_to(root).as_posix(), "sha256": digest(data)})
        for path in sorted((base / "raw/data/all_csv").glob("*.csv")):
            tables.add(path.name)
            sources.append({"path": path.relative_to(root).as_posix(),
                            "sha256": digest(path.read_bytes())})
    if len(tables) != 21:
        raise ValueError("Expected exactly 21 preserved legacy tables")
    return sorted(tables), sources


def file_record(base: Path, path: Path, role: str, **extra) -> dict:
    data = path.read_bytes()
    return {"path": path.relative_to(base).as_posix(), "sha256": digest(data),
            "bytes": len(data), "role": role, **extra}


def write_new_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(data)


def copy_registered_sources(root: Path, destination: Path) -> tuple[dict, list[dict]]:
    previous = public.dataset_directory(root, "pb-v2")
    manifest = json.loads((previous / "manifest.json").read_text(encoding="utf-8"))
    if manifest["upstream_commit"] != COMMIT:
        raise ValueError("Preserved source commit differs from the registered ev-v1 commit")
    records = {row["path"]: row for row in manifest["files"]}
    sources, files = {}, []
    for relative in [*public.ANNOTATION_PATHS,
                     *(f"data/{value}_id.json" for value in SPLITS.values()),
                     "README.md", "LICENSE"]:
        old = previous / "raw" / relative
        data = old.read_bytes()
        registered = records[f"raw/{relative}"]
        expected_url = f"{public.RAW_BASE}/{COMMIT}/{relative}"
        if digest(data) != registered["sha256"] or registered["source_url"] != expected_url:
            raise ValueError(f"Preserved original hash or URL mismatch: {relative}")
        path = destination / "raw" / relative
        write_new_bytes(path, data)
        sources[relative] = data
        role = "raw_annotation_evaluator_only" if relative in public.ANNOTATION_PATHS else "raw_source"
        files.append(file_record(destination, path, role, source_url=expected_url,
                                 downloaded_at=registered["downloaded_at"], copied_at=utc(),
                                 copied_from=old.relative_to(root).as_posix()))
    return sources, files


def audit_experience_data(root: Path | str, version: str = "ev-v1") -> dict:
    """Evaluator-side quota/disjointness audit, never imported by Agent tools."""
    root = Path(root).resolve()
    selection = json.loads((root / "artifacts/public_benchmark" / version /
                            "data-selection.public.json").read_text(encoding="utf-8"))
    excluded = set(selection["excluded_legacy_table_ids"])
    problems, seen, counts = [], {}, {}
    for split in SPLITS:
        tasks = public.load_tasks(root, version, split)
        labels = public.load_evaluator_labels(root, version, split)
        label_counts = {0: 0, 1: 0}
        for task in tasks:
            label_counts[labels[task["sample_id"]]["label"]] += 1
            table = public.load_table(root, version, task["table_id"])
            if task["table_id"] in excluded:
                problems.append({"type": "legacy_table_reused", "table_id": task["table_id"]})
            if not 1 <= len(table["rows"]) <= 30 or not 1 <= len(table["headers"]) <= 15:
                problems.append({"type": "shape_ineligible", "table_id": task["table_id"]})
            for kind, value in (("table_id", task["table_id"]),
                                ("csv_sha256", table["original_csv_sha256"]),
                                ("caption", normalize_caption(table["caption"]))):
                key = (kind, value)
                previous = seen.get(key)
                if previous and previous != split:
                    problems.append({"type": f"cross_split_{kind}", "splits": [previous, split]})
                seen[key] = split
        if len(tasks) != COUNTS[split] or any(n != COUNTS[split] // 2
                                            for n in label_counts.values()):
            problems.append({"type": "quota_mismatch", "split": split})
        counts[split] = {"tasks": len(tasks), "unique_tables": len({r["table_id"] for r in tasks}),
                         "label_counts": label_counts}
        if counts[split]["unique_tables"] != len(tasks):
            problems.append({"type": "duplicate_table_in_split", "split": split})
    return {"audit_version": "ev-v1-data-protocol-audit", "passed": not problems,
            "problems": problems, "counts": counts, "evaluator_only": True,
            "semantic_fact_independence_guaranteed": False, "model_calls": 0}


def download_table(url: str, events: list[dict], fetch=None) -> bytes:
    """Fixed retries; a remaining network failure aborts the entire selection."""
    import time
    import urllib.request

    for attempt in range(1, 5):
        event = {"source_url": url, "attempt": attempt, "started_utc": utc()}
        events.append(event)
        try:
            if fetch is not None:
                data = fetch(url)
            else:
                request = urllib.request.Request(url, headers={"User-Agent": "ev-v1-coursework/1"})
                with urllib.request.urlopen(request, timeout=60) as response:
                    data = response.read()
            event.update(status="downloaded", finished_utc=utc(), bytes=len(data), sha256=digest(data))
            return data
        except OSError as error:
            event.update(status="failed", finished_utc=utc(),
                         error_type=type(error).__name__, reason=str(error))
            if attempt == 4:
                raise OSError(f"Fixed candidate download failed; selection aborted: {url}") from error
            time.sleep(attempt)
    raise AssertionError("Unreachable retry state")


def select_candidates(base, annotations, ordered, excluded, files, events, log, fetch, progress):
    selected, gold = {}, {}
    hashes, captions = {}, {}
    for split, official_split in SPLITS.items():
        selected[split], gold[split] = [], []
        quota = {0: 0, 1: 0}
        for ordinal, table_id in enumerate(ordered[split]):
            record = {"split": split, "official_split": official_split,
                      "candidate_ordinal": ordinal, "table_id": table_id, "checked_utc": utc()}
            log.append(record)
            if table_id in excluded:
                record["selection_status"] = "excluded_legacy_table"
                continue
            public._safe_table_id(table_id)
            candidate = original_statement(annotations, table_id)
            relative = f"data/all_csv/{table_id}"
            url = f"{public.RAW_BASE}/{COMMIT}/{relative}"
            try:
                raw = download_table(url, events, fetch)
            except OSError:
                record["selection_status"] = "download_failed_abort"
                raise
            path = base / "raw" / relative
            write_new_bytes(path, raw)
            downloaded = utc()
            csv_hash = digest(raw)
            files.append(file_record(base, path, "raw_source", source_url=url,
                                     downloaded_at=downloaded))
            record.update(original_csv_sha256=csv_hash, downloaded_utc=downloaded)
            try:
                headers, rows = public.parse_original_csv(raw)
            except ValueError as error:
                record.update(selection_status="ineligible_shape", reason=str(error))
                continue
            record.update(row_count=len(rows), column_count=len(headers))
            if not 1 <= len(rows) <= 30 or not 1 <= len(headers) <= 15:
                record["selection_status"] = "ineligible_row_or_column_count"
                continue
            normalized = normalize_caption(candidate["caption"])
            duplicate = next((kind for kind, key, seen in (
                ("csv_sha256", csv_hash, hashes), ("normalized_caption", normalized, captions))
                if key in seen and seen[key] != split), None)
            if duplicate:
                record.update(selection_status="cross_split_duplicate", duplicate_kind=duplicate)
                continue
            label = candidate["label"]
            record["sample_id"] = candidate["sample_id"]
            if quota[label] >= COUNTS[split] // 2:
                record["selection_status"] = "class_quota_full"
                continue
            task = {key: candidate[key] for key in (
                "sample_id", "statement", "source_annotation_path", "statement_index")}
            task.update(table_id=table_id, split=split, official_split=official_split,
                        language="en", benchmark="TabFact", data_version=base.name,
                        source_version=COMMIT, is_synthetic=False)
            table = {"table_id": table_id, "caption": candidate["caption"], "headers": headers,
                     "rows": rows, "row_count": len(rows), "source_version": COMMIT,
                     "source_url": url, "source_path": relative, "original_csv_sha256": csv_hash,
                     "raw_csv_path": f"raw/{relative}", "language": "en"}
            converted = base / "corpus/tables" / f"{table_id}.json"
            write_new_json(converted, table)
            files.append(file_record(base, converted, "public_evidence"))
            selected[split].append(task)
            gold[split].append({key: value for key, value in {
                **task, "label": label, "verification_basis": "official original annotation",
                "label_mapping": "1=entailed; 0=refuted"}.items() if key not in {
                    "statement", "language", "benchmark", "data_version", "is_synthetic"}})
            hashes[csv_hash], captions[normalized] = split, split
            quota[label] += 1
            record["selection_status"] = "selected"
            if progress is not None:
                progress(split, len(selected[split]), ordinal + 1)
            if len(selected[split]) == COUNTS[split]:
                break
        if len(selected[split]) != COUNTS[split]:
            raise ValueError(f"Fixed sampling cannot fill {split} quota; no rules changed")
        selected[split].sort(key=lambda task: digest(f"{SEED}|{task['sample_id']}".encode()))
        by_id = {row["sample_id"]: row for row in gold[split]}
        gold[split] = [by_id[row["sample_id"]] for row in selected[split]]
        for folder, values, role in (("tasks", selected[split], "public_task"),
                                    ("evaluator", gold[split], "evaluator_label_only")):
            path = base / folder / f"{split}.jsonl"
            public._write_jsonl(path, values)
            files.append(file_record(base, path, role))
    return selected


def collect_experience_data(root: Path | str, version: str = "ev-v1", *, fetch=None,
                            progress=None) -> dict:
    """Create an immutable, new data version under the registered ev-v1 rules."""
    root = Path(root).resolve()
    base = public.dataset_directory(root, version)
    artifact = root / "artifacts/public_benchmark" / version
    protocol = root / "docs/experience-ev1/data-protocol.md"
    protocol_bytes = protocol.read_bytes()
    excluded, exclusion_sources = legacy_exclusions(root)
    registered_exclusions = {line.strip() for line in protocol_bytes.decode("utf-8").splitlines()
                             if re.fullmatch(r"[a-zA-Z0-9._-]+\.csv", line.strip())}
    if registered_exclusions != set(excluded):
        raise ValueError("Legacy exclusion identities differ from the pre-registered protocol")
    selection_path = artifact / "data-selection.public.json"
    if base.exists() or selection_path.exists() or (artifact / "sampling-order.public.json").exists():
        raise FileExistsError("New experience data version or selection already exists; preserved unchanged")
    if any(type(n) is not int or n < 2 or n % 2 for n in COUNTS.values()):
        raise ValueError("Fixed counts must be positive even numbers")
    base.mkdir(parents=True, exist_ok=False)
    started, events, log, files = utc(), [], [], []
    selection = {"schema_version": "experience-data-selection-v1", "data_version": version,
                 "seed": SEED, "upstream_commit": COMMIT, "started_utc": started,
                 "protocol_path": protocol.relative_to(root).as_posix(),
                 "protocol_sha256": digest(protocol_bytes),
                 "excluded_legacy_table_ids": excluded, "exclusion_sources": exclusion_sources,
                 "requested_counts": COUNTS, "class_quotas_per_split": {
                     split: count // 2 for split, count in COUNTS.items()},
                 "labels_used_for_stratified_selection": True, "labels_in_agent_input": False,
                 "semantic_fact_independence_guaranteed": False, "model_calls": 0}
    try:
        sources, files = copy_registered_sources(root, base)
        annotations = {path: json.loads(sources[path]) for path in public.ANNOTATION_PATHS}
        official = {split: json.loads(sources[f"data/{name}_id.json"])
                    for split, name in SPLITS.items()}
        for split, identifiers in official.items():
            if len(identifiers) != len(set(identifiers)):
                raise ValueError(f"Duplicate original IDs in official {split} split")
        for first, second in (("train", "dev"), ("train", "test"), ("dev", "test")):
            if set(official[first]) & set(official[second]):
                raise ValueError("Official table splits overlap")
        ordered = {split: table_order(identifiers, SPLITS[split])
                   for split, identifiers in official.items()}
        order = {"schema_version": "experience-pre-download-order-v1", "created_utc": utc(),
                 "seed": SEED, "upstream_commit": COMMIT, "protocol_sha256": digest(protocol_bytes),
                 "candidate_order": ordered, "excluded_legacy_table_ids": excluded,
                 "labels_read_for_order": False, "model_calls": 0}
        order_path = artifact / "sampling-order.public.json"
        write_new_json(order_path, order)
        selection["sampling_order_path"] = order_path.relative_to(root).as_posix()
        selection["sampling_order_sha256"] = digest(order_path.read_bytes())
        selected = select_candidates(base, annotations, ordered, set(excluded),
                                     files, events, log, fetch, progress)
        if protocol.read_bytes() != protocol_bytes:
            raise ValueError("Pre-registered protocol changed during selection")
        manifest = {"manifest_version": "tabfact-experience-v1", "data_version": version,
                    "benchmark": "TabFact", "official_repository": public.REPOSITORY,
                    "upstream_commit": COMMIT, "created_at": utc(), "language": "en",
                    "source_annotation_paths": list(public.ANNOTATION_PATHS),
                    "official_label_mapping": "1=entailed; 0=refuted; evaluator-only",
                    "sample_identity": "source annotation path + table ID + zero-based statement offset",
                    "sampling": {"seed": SEED, "requested_counts": COUNTS,
                                 "maximum_data_rows": 30, "maximum_columns": 15,
                                 "one_statement_per_table": True, "labels_used_for_selection": True,
                                 "selection_use": "evaluator-side fixed balanced class quota",
                                 "labels_in_agent_input": False,
                                 "full_candidate_order": selection["sampling_order_path"],
                                 "scope": "new full-small-table official split subset"},
                    "official_split_table_counts": {split: len(rows) for split, rows in official.items()},
                    "selected_counts": {split: len(rows) for split, rows in selected.items()},
                    "selected_sample_ids": {split: [row["sample_id"] for row in rows]
                                            for split, rows in selected.items()},
                    "selection_log": log, "files": files,
                    "protocol_sha256": digest(protocol_bytes),
                    "corpus_does_not_include": ["labels", "annotation JSON", "scoring rules"],
                    "not_claimed": ["complete TabFact benchmark", "semantic fact independence",
                                    "model capability score", "memory improvement"]}
        write_new_json(base / "manifest.json", manifest)
        selection.update(status="selected", selected_sample_ids=manifest["selected_sample_ids"],
                         selected_counts=manifest["selected_counts"],
                         manifest_sha256=digest((base / "manifest.json").read_bytes()))
    except BaseException as error:
        selection.update(status="failed", error_type=type(error).__name__, reason=str(error))
        raise
    finally:
        selection.update(finished_utc=utc(), processed_candidates=log,
                         downloaded_files=sum(row.get("status") == "downloaded" for row in events))
        write_new_json(artifact / "download-events.public.json", events)
        write_new_json(selection_path, selection)
    isolation = public.audit_public_dataset(root, version)
    mapping = public.audit_evaluator_mapping(root, version)
    specific = audit_experience_data(root, version)
    write_new_json(base / "isolation-audit.json", isolation)
    write_new_json(base / "evaluator/mapping-audit.json", mapping)
    write_new_json(artifact / "data-audit.public.json", specific)
    if not all(item["passed"] for item in (isolation, mapping, specific)):
        raise ValueError("New data failed audit; originals and all records preserved")
    return {"data_version": version, "upstream_commit": COMMIT,
            "selected_counts": manifest["selected_counts"], "audits_passed": True,
            "excluded_legacy_tables": len(excluded), "downloaded_csv_files": selection["downloaded_files"],
            "model_calls": 0, "manifest_sha256": selection["manifest_sha256"]}
