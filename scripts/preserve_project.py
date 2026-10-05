"""Capture and verify existing data/index/record preservation for this increment."""

import argparse
import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "artifacts/verification_reposition_baseline.json"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def historical_rows():
    path = ROOT / "runtime/audit.sqlite3"
    if not path.exists():
        return {}
    with sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        return {table: {str(row[key]): hashlib.sha256(json.dumps(
                    dict(row), ensure_ascii=False, sort_keys=True
                ).encode()).hexdigest() for row in db.execute(f"SELECT * FROM {table}")}
                for table, key in (("runs", "task_id"), ("events", "event_id"))}


def capture():
    if BASELINE.exists():
        raise ValueError("Baseline already exists; it must not be replaced")
    paths = [path for directory in ("data", "models") for path in (ROOT / directory).rglob("*")
             if path.is_file()]
    paths += [path for path in (ROOT / "artifacts").rglob("*")
              if path.is_file() and path.suffix not in {".log", ".pyc"}]
    paths += [ROOT / name for name in ("prompts/system.txt", "prompts/system_rag.txt",
                                     "config/retrieval.json", "config/retrieval_frozen.json")]
    value = {"created_at": datetime.now(timezone.utc).isoformat(),
             "files": {p.relative_to(ROOT).as_posix(): digest(p) for p in paths},
             "historical_rows": historical_rows(),
             "boundary": "Mutable service logs excluded; all previous audit rows must remain unchanged."}
    BASELINE.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Preservation baseline:", len(paths), "files; old rows:",
          {k: len(v) for k, v in value["historical_rows"].items()})


def check():
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    changed = [name for name, expected in baseline["files"].items()
               if not (ROOT / name).is_file() or digest(ROOT / name) != expected]
    current = historical_rows()
    changed_rows = {table: [key for key, expected in values.items()
                           if current.get(table, {}).get(key) != expected]
                    for table, values in baseline["historical_rows"].items()}
    value = {"checked_at": datetime.now(timezone.utc).isoformat(),
             "passed": not changed and not any(changed_rows.values()),
             "changed_or_missing_files": changed, "changed_or_missing_old_rows": changed_rows,
             "baseline": BASELINE.relative_to(ROOT).as_posix()}
    (ROOT / "artifacts/verification_preservation_check.json").write_text(
        json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Prior data, index and run records preserved:", value["passed"])
    return 0 if value["passed"] else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--capture", action="store_true")
    parser.add_argument("--check", action="store_true", help="Verify the existing immutable baseline")
    arguments = parser.parse_args()
    raise SystemExit(capture() if arguments.capture else check())
