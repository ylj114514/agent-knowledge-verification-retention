"""Record actual B acceptance without overwriting first-stage records."""

import hashlib
import json
import os
import re
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from enterprise_agent.retrieval import EvidenceIndex

ROOT = Path(__file__).resolve().parents[1]


def load(relative):
    return json.loads((ROOT / relative).read_text(encoding="utf-8"))


def check(name, arguments):
    completed = subprocess.run([sys.executable, *arguments], cwd=ROOT, capture_output=True,
                               text=True, encoding="utf-8", errors="replace", check=False)
    path = ROOT / "artifacts" / f"{name}_stage2.txt"
    path.write_text(completed.stdout + completed.stderr, encoding="utf-8")
    print(name, "exit", completed.returncode)
    match = re.search(r"(\d+) passed", completed.stdout)
    return {"exit_code": completed.returncode, "log": path.relative_to(ROOT).as_posix(),
            "passed": int(match[1]) if match else None}


def main():
    temporary = ROOT / ".tmp"
    temporary.mkdir(exist_ok=True)
    os.environ.update({"TEMP": str(temporary), "TMP": str(temporary), "PYTHONIOENCODING": "utf-8"})
    checks = {
        "tests": check("test_results", ["-m", "pytest", "-q", "-p", "no:cacheprovider"]),
        "static": check("lint_results", ["-m", "ruff", "check", "src", "tests", "app.py", "scripts"]),
        "dependencies": check("dependency_results", ["-m", "pip", "check"]),
    }
    data = load("data/manifest.json")
    mismatches = [item["path"] for item in data["files"]
                  if hashlib.sha256((ROOT / item["path"]).read_bytes()).hexdigest() != item["sha256"]]
    original = subprocess.run(["git", "show", "A-stage1:prompts/system.txt"], cwd=ROOT,
                              capture_output=True, check=False)
    prompt_preserved = original.returncode == 0 and original.stdout == (ROOT / "prompts/system.txt").read_bytes()
    tracked = subprocess.run(["git", "ls-files", "config/model.json"], cwd=ROOT,
                             capture_output=True, check=False)
    config_untracked = not tracked.stdout.strip()
    index = EvidenceIndex(ROOT)
    frozen = load("config/retrieval_frozen.json")
    comparison = load("artifacts/retrieval_test_summary.json")
    frozen_consistent = (index.index_version == frozen["index_version"] == comparison["index_version"]
                         and index.config == frozen["frozen_configuration"] == comparison["configuration"])
    live = load("artifacts/live_B_demos.json")
    actual = [item["run"] for item in live.get("runs", []) if item["run"]["mode"] == "live_agent"]
    successful_responses = sum(
        event["event_type"] == "model_response"
        and event["name"] in {"tool_selection", "final_report", "rejected_report"}
        for item in live.get("runs", []) if item["run"]["mode"] == "live_agent"
        for event in item.get("events", [])
    )
    statuses = Counter(item["status"] for item in actual)
    valid = all(item["exit_code"] == 0 for item in checks.values()) and not mismatches
    valid = valid and prompt_preserved and config_untracked and frozen_consistent
    record = {
        "created_at": datetime.now(timezone.utc).isoformat(), "release": "B: RAG Agent, no long-term memory",
        "package_version": "0.2.0", "project_root": str(ROOT), "local_acceptance_passed": valid,
        "checks": checks, "baseline": {"tag": "A-stage1", "prompt_byte_preserved": prompt_preserved,
                                        "data_hash_mismatches": mismatches,
                                        "first_stage_records": "artifacts/verification.json"},
        "local_model_config_excluded_from_git": config_untracked,
        "index": {"version": index.index_version, "chunks": index.manifest["chunk_count"],
                  "embedding_shape": index.manifest["embedding_shape"],
                  "embedding_truncated_chunks": index.manifest["embedding_truncated_chunks"],
                  "model": index.config["model"], "chunking": index.config["chunking"],
                  "manifest": "artifacts/index_build_manifest.json"},
        "dev_freeze_consistent": frozen_consistent, "selected_query_parameters": frozen["selected"],
        "default_mode": frozen["default_mode"],
        "retrieval_test_metrics": [item for item in comparison["metrics"] if item["k"] == frozen["selected"]["top_k"]],
        "denominator_explanation": comparison["denominator_explanation"],
        "actual_B_runs": {"attempts": len(actual), "statuses": dict(statuses),
                          "model_calls": sum(item["model_calls"] for item in actual),
                          "tool_calls": sum(item["tool_calls"] for item in actual),
                          "successful_model_response_events": successful_responses,
                          "real_model_execution_observed": successful_responses > 0,
                          "completed_live_reports": statuses.get("completed", 0),
                          "full_test_set_agent_accuracy": None,
                          "record": "artifacts/live_B_demos.json"},
        "limitations": ["Source/answer labels still require independent human review.",
                        "BGE truncates some long input chunks; actual evidence reads preserve complete text.",
                        "Retrieval recall does not measure Agent reading/calculation accuracy.",
                        "Ad hoc model demonstrations do not establish independent test-set Agent accuracy.",
                        "No cross-session long-term memory or remote upload."],
    }
    (ROOT / "artifacts/verification_stage2.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    print("B local acceptance:", valid, "actual model run statuses:", dict(statuses))
    return 0 if valid else 1


if __name__ == "__main__":
    raise SystemExit(main())
