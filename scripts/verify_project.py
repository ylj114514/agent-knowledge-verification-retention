"""Run local acceptance checks and record their observable results."""

import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def run_check(name, arguments):
    command = [sys.executable, *arguments]
    result = subprocess.run(command, cwd=ROOT, text=True, encoding="utf-8",
                            errors="replace", capture_output=True, check=False)
    log_path = ROOT / "artifacts" / f"{name}.txt"
    log_path.write_text(result.stdout + result.stderr, encoding="utf-8")
    print(f"{name}: exit {result.returncode}")
    return {"command": command, "exit_code": result.returncode,
            "log": log_path.relative_to(ROOT).as_posix()}, result.stdout


def main():
    (ROOT / "artifacts").mkdir(exist_ok=True)
    temporary = ROOT / ".tmp"
    temporary.mkdir(exist_ok=True)
    os.environ.update({"TEMP": str(temporary), "TMP": str(temporary),
                       "PYTHONIOENCODING": "utf-8"})
    tests, output = run_check("test_results", ["-m", "pytest", "-q", "-p", "no:cacheprovider"])
    match = re.search(r"(\d+) passed", output)
    tests["passed"] = int(match[1]) if match else None
    lint, _ = run_check("lint_results", ["-m", "ruff", "check", "src", "tests", "app.py", "scripts"])
    dependencies, _ = run_check("dependency_results", ["-m", "pip", "check"])
    manifest = json.loads((ROOT / "data/manifest.json").read_text(encoding="utf-8"))
    mismatches = []
    for entry in manifest["files"]:
        path = ROOT / entry["path"]
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
            mismatches.append(entry["path"])
    demos = json.loads((ROOT / "artifacts/tool_demo_runs.json").read_text(encoding="utf-8"))
    live = json.loads((ROOT / "artifacts/live_agent_status.json").read_text(encoding="utf-8"))
    with sqlite3.connect(ROOT / "runtime/audit.sqlite3") as connection:
        audit_counts = [{"mode": mode, "status": status, "count": count}
                        for mode, status, count in connection.execute(
                            "SELECT mode, status, COUNT(*) FROM runs GROUP BY mode, status")]
    screenshots = []
    for path in sorted((ROOT / "artifacts/screenshots").glob("*.jpg")):
        screenshots.append({"path": path.relative_to(ROOT).as_posix(),
                            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    verified = all(check["exit_code"] == 0 for check in [tests, lint, dependencies]) and not mismatches
    record = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "project_root": str(ROOT), "local_acceptance_passed": verified,
        "python": sys.version.split()[0], "python_executable": sys.executable,
        "package_versions": {package: version(package) for package in
                             ["langgraph", "langchain-openai", "streamlit", "pydantic", "pypdf"]},
        "checks": {"tests": tests, "static_checks": lint, "dependencies": dependencies,
                   "source_manifest": {"checked_files": len(manifest["files"]),
                                       "hash_mismatches": mismatches}},
        "data": {key: manifest[key] for key in ["real_documents", "real_pdf_pages",
                 "synthetic_documents", "annotated_questions", "independent_groups",
                 "split_counts", "human_review_status", "source_check_status"]},
        "tool_demonstrations": {"mode": demos["mode"], "model_calls": demos["model_calls"],
                                "task_ids": [item["run"]["task_id"] for item in demos["runs"]]},
        "audit_counts": audit_counts, "screenshots": screenshots,
        "real_agent_verified": False,
        "real_agent_status_file": "artifacts/live_agent_status.json",
        "real_agent_status": live.get("evaluation_status"),
        "limitations": [
            "No configured model endpoint was run; real Agent accuracy is not established.",
            "Contract tests use an injected model and demonstrate control flow only.",
            "Tool demonstrations run real tools and do not demonstrate model reasoning.",
            "Selected source tables were checked by the assistant; human label review is pending.",
            "Enterprise holdout tasks and missing-year abstention tasks are separate; missing-year tasks are not unseen-year extraction tests.",
        ],
    }
    (ROOT / "artifacts/verification.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Acceptance passed: {verified}; real Agent verified: False")
    return 0 if verified else 1


if __name__ == "__main__":
    raise SystemExit(main())
