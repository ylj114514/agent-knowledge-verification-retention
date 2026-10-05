"""Recheck final-code classifications against real audit and export schema."""

import hashlib
import json
import sqlite3
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

from enterprise_agent.audit import AuditStore
from enterprise_agent.knowledge_store import KnowledgeStore
from enterprise_agent.knowledge_usage import classify_knowledge_use

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts/knowledge_retention"


def write_new(name, content):
    path = OUT / name
    if path.exists():
        raise ValueError("Final evidence is versioned; existing output may not be overwritten")
    path.write_text(content, encoding="utf-8")


def main():
    if (OUT / "acceptance-checks.json").exists():
        raise ValueError("Final acceptance already exists")
    store, audit = KnowledgeStore(ROOT), AuditStore(ROOT / "runtime/audit.sqlite3")
    public = json.loads((OUT / "live-agent.public.json").read_text(encoding="utf-8"))
    assessments = []
    for case in public["cases"]:
        events = audit.events(case["task_id"])
        observations = [row for row in events if row["event_type"] == "tool" and isinstance(row.get("result"), dict)]
        for usage in case["knowledge_usage"]:
            history = store.history(usage["knowledge_id"], "local_student")
            read = next(item for item in history["reads"] if item["read_id"] == usage["read_id"])
            card = store.get_card(usage["knowledge_id"], "local_student", usage["version"])
            actual = classify_knowledge_use(card, observations, read["event_id"], case["mode"])
            assessments.append({"task_id": case["task_id"], "read_id": read["read_id"],
                "knowledge_id": card["knowledge_id"], "version": card["version"],
                "stored_outcome": usage["outcome"], "final_code_outcome": actual["outcome"],
                "same_outcome": usage["outcome"] == actual["outcome"],
                "actual_later_event_ids": actual["tool_event_ids"],
                "causal_attribution": actual["checks"]["causal_attribution"]})
    with sqlite3.connect(store.db_path) as db:
        schema = "\n\n".join(row[0] + ";" for row in db.execute(
            "SELECT sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY type,name"))
        tables = [row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        counts = {name: db.execute(f"SELECT count(*) FROM {name}").fetchone()[0] for name in tables}
        backup = OUT / "knowledge_snapshot.sqlite3"
        if backup.exists():
            raise ValueError("Existing snapshot may not be replaced")
        with sqlite3.connect(backup) as target:
            db.backup(target)
    write_new("database-schema.sql", schema)
    preservation = subprocess.run([sys.executable, "scripts/preserve_retention_baseline.py"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True)
    preserved = json.loads(preservation.stdout.strip())
    suites = ET.parse(OUT / "tests-final.junit.xml").getroot()
    tests = {key: sum(int(row.get(key, "0")) for row in suites.iter("testsuite"))
             for key in ("tests", "failures", "errors", "skipped")}
    paths = [*ROOT.glob("src/enterprise_agent/knowledge*.py"), ROOT / "src/enterprise_agent/agent.py",
             ROOT / "app.py", ROOT / "prompts/system_retention.txt", ROOT / "config/knowledge_policy.example.json"]
    code_hashes = {path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}
    demo = json.loads((OUT / "demo.public.json").read_text(encoding="utf-8"))
    result = {"checked_at": datetime.now(timezone.utc).isoformat(),
        "prior_data_and_records_preserved": preserved["passed"], "tests": tests,
        "program_lifecycle_checks": demo["checks"], "actual_live_cases": len(public["cases"]),
        "new_sessions": public["new_sessions"], "all_live_named_checks_passed": public["passed"],
        "final_code_reuse_recheck": assessments, "database_counts": counts,
        "database_snapshot_sha256": hashlib.sha256(backup.read_bytes()).hexdigest(),
        "code_sha256": code_hashes,
        "boundary": "Original source/index/history preserved. Actual live runs were performed during incremental integration; final code independently rechecks their observable records. Program review is synthetic, independent human semantics remain pending. No accuracy improvement assessed."}
    result["passed"] = (preserved["passed"] and demo["passed"] and public["passed"] and
        tests["failures"] == 0 and tests["errors"] == 0 and all(item["same_outcome"] for item in assessments))
    write_new("acceptance-checks.json", json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps({"passed": result["passed"], "tests": tests, "reuse_rechecks": len(assessments),
        "database_counts": counts},ensure_ascii=True))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
