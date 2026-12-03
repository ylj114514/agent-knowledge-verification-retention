"""Package only reviewed scope-study code and content-free public results.

No automatic invocation, database access, model request, Git commit or upload.
Raw formation outputs and evaluator records are intentionally excluded.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

ROOT = Path("D:/大四上实验课")
WORK = Path(__file__).resolve().parent
OUT = ROOT / "artifacts/memory_research/mr-v11/20261203-scope-fields-v1"
DEST = WORK / "delivery"
PRIVATE_PARTS = {"runtime", "models", ".git", ".venv", "__pycache__", "offline-wire",
                 "evaluator", "official", "data", "requests"}
PRIVATE_SUFFIXES = {".pdf", ".html", ".sqlite", ".sqlite3", ".db", ".wal", ".shm", ".jsonl"}
TEXT_SUFFIXES = {".py", ".json", ".md", ".xml", ".log", ".svg"}
SECRET = re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b|github_pat_[A-Za-z0-9_]{30,}|ghp_[A-Za-z0-9]{30,}")
RAW_NAMES = {"formation.public.json", "formation-reviewed.public.json", "formation-inputs.json",
             "seed-context.public.json", "model.json", ".env"}


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def safe_bytes(path, allowed_root):
    path, allowed_root = Path(path).absolute(), Path(allowed_root).absolute()
    if not path.is_relative_to(allowed_root) or not path.is_file():
        raise ValueError("Export selection outside the fixed root or missing")
    for check in (path, *path.parents):
        if check.is_symlink() or getattr(check, "is_junction", lambda: False)():
            raise ValueError("Linked export path rejected")
        if check == allowed_root:
            break
    if not path.resolve().is_relative_to(allowed_root.resolve()):
        raise ValueError("Resolved export path escapes its root")
    relative = path.relative_to(allowed_root)
    if ({part.lower() for part in relative.parts} & PRIVATE_PARTS
            or path.suffix.lower() in PRIVATE_SUFFIXES or path.name.lower() in RAW_NAMES
            or path.name.lower().startswith(".env")):
        raise ValueError("Private source, runtime, evaluator or raw generation excluded")
    if path.stat().st_size > 10 * 1024 * 1024:
        raise ValueError("Unexpected export size")
    data = path.read_bytes()
    if path.suffix.lower() in TEXT_SUFFIXES and SECRET.search(data.decode("utf-8-sig")):
        raise ValueError("Potential credential excluded")
    return data


def latest_summary():
    paths = sorted(OUT.glob("ui-summary-checkpoint-*.public.json"))
    if len(paths) > 100 or any(not re.fullmatch(r"ui-summary-checkpoint-\d{8}T\d{12}\.public\.json", p.name) for p in paths):
        raise ValueError("Unexpected checkpoint names")
    return paths[-1] if paths else OUT / "ui-summary.public.json"


def preconditions():
    checks = read(OUT / "checks-full/result.public.json")
    if not (checks["pytest_returncode"] == checks["ruff_returncode"] == 0 and checks["root_databases_unchanged"]):
        raise ValueError("Full offline checks and database preservation required")
    summary = read(latest_summary())
    if (summary["schema_version"] != "workflow-scope-ui-v1"
            or summary["kind"] != "historical_development_replay"
            or summary["published_cards"] != 0 or summary["complete_agent_runs"] != 0
            or summary["official_task_accuracy"] is not None
            or sum(g["actual_requests"] for g in summary["groups"]) <= 0):
        raise ValueError("Actual unpublished development records required")
    comparison = read(OUT / "comparison.public.json")
    if (comparison["status"] != "completed_assistant_review"
            or comparison["metrics"]["source_review"] != "development_assistant"
            or comparison["metrics"]["independent_sources"] != 5
            or comparison["official_task_accuracy"] is not None
            or comparison["published_cards"] != 0 or comparison["complete_agent_runs"] != 0):
        raise ValueError("Actual source-read semantic review required; no official score inferred")
    if not read(OUT / "ui-capture/acceptance.json")["passed"]:
        raise ValueError("Actual UI capture must have passed")
    self_check = read(OUT / "self-check.public.json")
    if not (self_check.get("integrity_passed") is True
            and self_check.get("semantic_findings_complete") is True
            and self_check.get("independent_human_review") is False
            and self_check.get("published_cards") == 0
            and self_check.get("frozen_inputs_unchanged") is True
            and self_check.get("root_databases_unchanged") is True):
        raise ValueError("Complete source-based assistant self-check required; not an effect-success gate")
    freeze = read(OUT / "freeze.public.json")
    for name, expected in freeze["files"].items():
        path = ROOT / name
        if not path.resolve().is_relative_to(ROOT.resolve()) or sha(path) != expected:
            raise ValueError("A frozen input changed; do not package stale results")
    return summary


def selected_project_paths():
    code_docs = [
        "src/enterprise_agent/workflow_scope_check.py", "src/enterprise_agent/workflow_scope_ui.py",
        "src/enterprise_agent/integration_ui.py", "scripts/run_memory_research_v11_scope_check.py",
        "tests/test_workflow_scope_check.py", "tests/test_workflow_scope_experiment.py",
        "tests/test_workflow_scope_ui.py", "docs/memory-research-mr11/scope-check-protocol-20261203.md",
        "docs/memory-research-mr11/papers-20261203.md", "docs/memory-research-mr11/results-20261203.md",
        "docs/memory-research-mr11/failure-analysis-20261203.md", "docs/research-latest.md",
    ]
    public_files = [
        "baseline.public.json", "eligibility.public.json", "freeze.public.json", "preflight.public.json",
        "pricing.public.json", "live-start.public.json", "ui-summary.public.json",
        "formation.public.cost.json", "comparison.public.json", "paired-analysis.public.json",
        "self-check.public.json", "checker-fix.public.json", "root-databases.post-live.public.json",
        "papers/manifest.json", "papers/paper-notes.md",
        "papers/pricing.public.json", "papers/acceptance.public.json",
        "checks-full/result.public.json", "checks-full/pytest.junit.xml", "checks-full/ruff.log",
        "checks-full/root-databases.before.json", "checks-full/root-databases.after.json",
        "ui-capture/acceptance.json", "ui-capture/overall.png", "ui-capture/records.png",
        "ui-capture/mobile.png", "ui-capture/visual-review.json",
        "charts/scope-results-v2.png", "charts/scope-results-v2.svg", "charts/layout-fix.public.json",
    ]
    project = [ROOT / name for name in code_docs] + [OUT / name for name in public_files]
    last = latest_summary()
    if last not in project:
        project.append(last)
    return sorted(set(project))


def main():
    summary = preconditions()
    if DEST.exists() or (WORK / "local-checkpoint-files.json").exists():
        raise FileExistsError("Previous delivery/checkpoint preserved; inspect instead of replacing")
    project = selected_project_paths()
    missing = [str(p.relative_to(ROOT)) for p in project if not p.is_file()]
    if missing:
        raise FileNotFoundError("Required final delivery inputs missing: " + ", ".join(missing))
    helper_names = ["prepare_round.py", "run_full_checks.py", "run_live_checked.py", "merge_reviews.py",
                    "paired_analysis.py", "export_review_inputs.py", "prepare_evaluation.py", "report_results.py",
                    "self_check.py", "finish_delivery.py", "render_chart_v2.py",
                    "sync_delivery.py", "package_delivery.py", "ui-tools/preview.py", "ui-tools/capture.py"]
    blobs = [(path.relative_to(ROOT), safe_bytes(path, ROOT)) for path in project]
    blobs += [(Path("reproduction-tools") / name, safe_bytes(WORK / name, WORK)) for name in helper_names]
    blobs.append((Path("README.md"), safe_bytes(WORK / "delivery-readme.md", WORK)))
    if len({str(name) for name, _ in blobs}) != len(blobs):
        raise ValueError("Duplicate export name")
    if sum(len(data) for _, data in blobs) > 30 * 1024 * 1024:
        raise ValueError("Unexpected delivery growth")
    # All files are read and inspected before any delivery write.
    DEST.mkdir()
    for name, data in blobs:
        target = DEST / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(data)
    entries = [{"path": path.relative_to(DEST).as_posix(), "bytes": path.stat().st_size,
                "sha256": sha(path)} for path in sorted(DEST.rglob("*")) if path.is_file()]
    with (DEST / "manifest.json").open("x", encoding="utf-8") as stream:
        json.dump(entries, stream, ensure_ascii=False, indent=2)
    with (WORK / "local-checkpoint-files.json").open("x", encoding="utf-8") as stream:
        json.dump([p.relative_to(ROOT).as_posix() for p in project], stream, ensure_ascii=False, indent=2)
    print(json.dumps({"files": len(entries) + 1, "bytes": sum(x["bytes"] for x in entries),
                      "actual_model_requests": sum(g["actual_requests"] for g in summary["groups"]),
                      "raw_requests_evaluator_sources_databases_exported": False}, ensure_ascii=False))


if __name__ == "__main__":
    main()
