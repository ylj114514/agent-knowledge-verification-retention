"""One new full offline check run for MR11 source-bound workflow drafts."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path


def _now():
    return datetime.now(timezone.utc).isoformat()


def _hash(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def root_database_hashes(root):
    """Only runtime-root SQLite files and their sidecars; never nested live runs."""
    runtime = root / "runtime"
    paths = set(runtime.glob("*.sqlite3"))
    paths.update(runtime.glob("*.sqlite3-wal"))
    paths.update(runtime.glob("*.sqlite3-shm"))
    paths.update(runtime.glob("*.sqlite3-journal"))
    result = []
    for path in sorted(paths):
        if not path.is_file():
            continue
        if path.resolve().parent != runtime.resolve():
            raise ValueError("Root database path resolves outside the runtime root")
        result.append({"path": path.relative_to(root).as_posix(),
                       "bytes": path.stat().st_size, "sha256": _hash(path)})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(r"D:\大四上实验课"))
    args = parser.parse_args()
    root = args.root.resolve()
    run = root / "artifacts/memory_research/mr-v11/20261202-draft-intake-v1/checks-full-resume-20261203"
    fixture_base = root / ".tmp/offline_test_fixtures/mr11-intake-20261203-check2"
    staging = fixture_base / "staging"
    temporary = fixture_base / "pytest-temp"
    process_temporary = fixture_base / "process-temp"
    if run.exists() or fixture_base.exists():
        raise FileExistsError("Check outputs and fixture directory must be new; old runs are never overwritten")

    # The imported helper also defines a pytest plugin. Do not install an
    # inherited plugin in this supervisor before copying the authorized inputs.
    for name in list(os.environ):
        if name.startswith(("PR2_CHECKS_", "PR3_CHECKS_")):
            os.environ.pop(name)
    sys.path[:0] = [str(root / "scripts"), str(root / "src")]
    from run_integration_checks import _copy_integration_inputs, _junit_counts
    from run_pr3_checks import run_logged, write_new_json
    from enterprise_agent.config import ModelConfig

    model = ModelConfig.from_file(root / "config/model.json")
    environment = os.environ.copy()
    removed = 0
    for name in list(environment):
        if (name == model.api_key_env
                or re.search(r"API[_-]?KEY|API[_-]?TOKEN|SECRET|PASSWORD|(?:^|_)TOKEN$|AUTHORIZATION|CREDENTIAL",
                             name, re.IGNORECASE)):
            environment.pop(name)
            removed += 1
    environment.update(
        PR3_CHECKS_STAGING_ROOT=str(staging), PR3_CHECKS_ORIGINAL_ROOT=str(root),
        PYTHONIOENCODING="utf-8", PYTHONUTF8="1", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
        PYTHONPATH=os.pathsep.join((str(root / "scripts"), str(root / "src"))),
        TEMP=str(process_temporary), TMP=str(process_temporary), TMPDIR=str(process_temporary),
    )

    run.mkdir(parents=True, exist_ok=False)
    before = root_database_hashes(root)
    write_new_json(run / "root-databases.before.json", before)
    junit = run / "pytest.junit.xml"
    report = {
        "schema_version": "mr11-offline-checks-v1", "phase": "full", "started_utc": _now(),
        "result_kind": "offline_engineering_checks_not_live_agent_results",
        "staging_root": str(staging), "runtime_copied": False,
        "hash_scope": "runtime root *.sqlite3 and sidecars only; nested research runs may change concurrently",
        "root_database_count": sum(row["path"].endswith(".sqlite3") for row in before),
        "original_runtime_write_guard": "run_pr3_checks plugin",
        "external_network_disabled": True, "loopback_allowed": True,
        "credential_environment_variables_removed": removed,
        "pytest_returncode": None, "ruff_returncode": None,
        "junit_path": str(junit), "supervisor_error": None,
    }
    try:
        print(json.dumps({"phase": "copying_inputs", "staging": str(staging)}), flush=True)
        report["copied_inputs"] = _copy_integration_inputs(root, staging)
        process_temporary.mkdir(parents=True, exist_ok=False)
        report["process_temp_directory"] = str(process_temporary)
        pytest_command = [sys.executable, "-m", "pytest", "-p", "run_pr3_checks", "tests",
                          "-q", "--tb=short", "--junitxml", str(junit),
                          "--basetemp", str(temporary), "-o", f"cache_dir={run / 'pytest-cache'}"]
        report["pytest_command"] = pytest_command
        print(json.dumps({"phase": "pytest", "started_utc": _now()}), flush=True)
        report["pytest_returncode"] = run_logged(pytest_command, root, environment, run / "pytest.log")
        ruff_command = [sys.executable, "-m", "ruff", "check", "--no-cache", "src", "tests", "app.py", "scripts"]
        report["ruff_command"] = ruff_command
        print(json.dumps({"phase": "ruff", "started_utc": _now()}), flush=True)
        report["ruff_returncode"] = run_logged(ruff_command, root, environment, run / "ruff.log")
    except Exception as error:
        # Keep fixed diagnostics; raw errors can include source paths or inputs.
        report["supervisor_error"] = {"exception_type": type(error).__name__}
        raise
    finally:
        after = root_database_hashes(root)
        write_new_json(run / "root-databases.after.json", after)
        report.update(
            root_databases_unchanged=before == after, finished_utc=_now(),
            junit_counts=_junit_counts(junit),
            staging_database_paths=[str(path.relative_to(staging))
                                    for path in (staging / "runtime").rglob("*.sqlite3")],
        )
        write_new_json(run / "result.public.json", report)
        print(json.dumps({"report": str(run / "result.public.json"),
                          "pytest_returncode": report["pytest_returncode"],
                          "ruff_returncode": report["ruff_returncode"],
                          "root_databases_unchanged": report["root_databases_unchanged"],
                          "junit_counts": report["junit_counts"]}), flush=True)
    return int(not (report["pytest_returncode"] == 0 and report["ruff_returncode"] == 0
                    and report["root_databases_unchanged"]))


if __name__ == "__main__":
    raise SystemExit(main())

