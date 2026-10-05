"""Preserve the current RAG quality baseline without exposing credentials."""

import argparse
import hashlib
import json
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from enterprise_agent.config import load_config
from enterprise_agent.retrieval import EvidenceIndex

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "artifacts/rag_quality/qa-v1"
BASELINE = OUTPUT / "baseline.json"


def digest(path):
    return hashlib.file_digest(Path(path).open("rb"), "sha256").hexdigest()


def database_rows():
    snapshots = {}
    for name in ("audit.sqlite3", "verification.sqlite3"):
        path = ROOT / "runtime" / name
        if not path.exists():
            continue
        with sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True) as db:
            db.row_factory = sqlite3.Row
            tables = ([("runs", "task_id"), ("events", "event_id")]
                      if name == "audit.sqlite3" else [("verification_candidates", "record_id")])
            for table, key in tables:
                snapshots[f"{name}:{table}"] = {str(row[key]): hashlib.sha256(
                    json.dumps(dict(row), ensure_ascii=False, sort_keys=True).encode()
                ).hexdigest() for row in db.execute(f"SELECT * FROM {table}")}
    return snapshots


def capture():
    if BASELINE.exists():
        raise ValueError("This experiment already has a baseline; never overwrite it")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    files = [path for folder in ("data", "models", "artifacts", "prompts", "config")
             for path in (ROOT / folder).rglob("*") if path.is_file()
             and not path.is_relative_to(OUTPUT) and path.suffix not in {".log", ".pyc"}
             and path.name != "model.json"]
    files += [ROOT / "app.py", ROOT / "requirements.lock.txt"]
    files += [path for path in (ROOT / "src/enterprise_agent").glob("*.py")
              if not path.name.startswith("quality_")]
    index = EvidenceIndex(ROOT)
    index.assert_current()
    settings = load_config(root=ROOT)
    value = {"created_at": datetime.now(timezone.utc).isoformat(),
             "baseline_git_commit": subprocess.check_output(
                 ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
             "files": {path.relative_to(ROOT).as_posix(): digest(path) for path in files},
             "historical_rows": database_rows(), "index_version": index.index_version,
             "retrieval_configuration": index.config,
             "model_configuration_public": settings.public_dict(),
             "local_model_config_sha256": digest(ROOT / "config/model.json"),
             "boundary": "Hashes identify preserved original data/results. The main UI is expected to change. Secrets and mutable service logs are not copied."}
    BASELINE.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"baseline_git_commit": value["baseline_git_commit"],
                      "index_version": value["index_version"], "files": len(files),
                      "old_database_rows": {key: len(rows) for key, rows in value["historical_rows"].items()}},
                     ensure_ascii=False))


def check():
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    mutable = {"app.py"}
    changed = [name for name, expected in baseline["files"].items()
               if name not in mutable and (not (ROOT / name).is_file() or digest(ROOT / name) != expected)]
    rows = database_rows()
    lost = {table: [key for key, expected in old.items() if rows.get(table, {}).get(key) != expected]
            for table, old in baseline["historical_rows"].items()}
    current = EvidenceIndex(ROOT)
    current.assert_current()
    result = {"checked_at": datetime.now(timezone.utc).isoformat(),
              "preserved": not changed and not any(lost.values()),
              "changed_original_files": changed, "changed_old_rows": lost,
              "baseline_index_version": baseline["index_version"],
              "current_index_version": current.index_version,
              "expected_incremental_change": ["app.py"]}
    (OUTPUT / "preservation.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["preserved"] else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    raise SystemExit(check() if args.check else capture())
