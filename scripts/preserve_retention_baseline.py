"""Append-only stage-3 preservation manifest, never including secret values."""

import argparse
import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "artifacts/knowledge_retention/baseline.json"
TABLES = {"audit.sqlite3": ("runs", "events"),
          "verification.sqlite3": ("verification_candidates",),
          "quality_feedback.sqlite3": ("quality_feedback_candidates",)}


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rows():
    result = {}
    for name, tables in TABLES.items():
        path = ROOT / "runtime" / name
        if not path.exists():
            continue
        with sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True) as db:
            db.row_factory = sqlite3.Row
            for table in tables:
                result[name + ":" + table] = sorted(hashlib.sha256(json.dumps(
                    dict(row), ensure_ascii=False, sort_keys=True).encode()).hexdigest()
                    for row in db.execute(f"SELECT * FROM {table}"))
    return result


def capture():
    if TARGET.exists():
        raise ValueError("Existing baseline cannot be replaced")
    paths = [p for folder in ("data", "models", "artifacts")
             for p in (ROOT / folder).rglob("*") if p.is_file()
             and p.suffix not in {".log", ".pyc"}]
    paths.extend(ROOT / p for p in ("prompts/system.txt", "prompts/system_rag.txt",
                 "prompts/system_verification.txt", "config/retrieval.json",
                 "config/retrieval_frozen.json"))
    value = {"created_at": datetime.now(timezone.utc).isoformat(),
             "baseline_commit": "753fd03", "files": {
                 p.relative_to(ROOT).as_posix(): file_hash(p) for p in paths},
             "historical_rows": rows(), "boundary": "Mutable service logs excluded; source files and old rows immutable."}
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"files": len(value["files"]), "rows": {
        k: len(v) for k, v in value["historical_rows"].items()}}, ensure_ascii=False))


def check():
    value = json.loads(TARGET.read_text(encoding="utf-8"))
    changed = [name for name, digest in value["files"].items()
               if not (ROOT / name).exists() or file_hash(ROOT / name) != digest]
    current = rows()
    missing_rows = {table: [digest for digest in old if digest not in current.get(table, [])]
                    for table, old in value["historical_rows"].items()}
    result = {"checked_at": datetime.now(timezone.utc).isoformat(),
              "passed": not changed and not any(missing_rows.values()),
              "changed_files": changed, "missing_old_rows": missing_rows}
    output = TARGET.parent / "preservation-check.json"
    if output.exists():
        output = TARGET.parent / ("preservation-check-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + ".json")
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--capture", action="store_true")
    args = parser.parse_args()
    raise SystemExit(capture() if args.capture else check())
