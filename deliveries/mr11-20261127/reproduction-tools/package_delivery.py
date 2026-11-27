"""Prepare the bounded MR11 2026-11-27 public delivery after all outputs exist.

Importing this module does not copy, create, delete, upload, or call a model.
The caller must explicitly run it after final review; existing deliveries remain.
"""

import hashlib
import json
import re
import zipfile
from pathlib import Path

ROOT = Path("D:/大四上实验课")
WORK = Path(__file__).resolve().parent
VERSION = "20261127-explicit-schema-v1"
OUT = ROOT / "artifacts/memory_research/mr-v11" / VERSION
OLD = OUT.parent / "20261125-multirule-v2"
DEST = WORK / "delivery"
TEXT_SUFFIXES = {".py", ".json", ".md", ".txt", ".xml", ".log", ".toml", ".svg"}
SECRET_PATTERN = re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b|github_pat_[A-Za-z0-9_]{30,}|ghp_[A-Za-z0-9]{30,}")
FORBIDDEN_PARTS = {"runtime", "models", ".git", ".venv", "__pycache__", "focused-cache", "offline-wire"}
FORBIDDEN_SUFFIXES = {".pdf", ".html", ".sqlite", ".sqlite3", ".db", ".wal", ".shm", ".jsonl"}


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def safe_bytes(path, allowed_root):
    """Check selected paths and bytes before copying; never enumerate raw data."""
    path = path.absolute()
    allowed_root = allowed_root.absolute()
    if not path.is_relative_to(allowed_root):
        raise ValueError(f"Selection outside allowed root: {path.name}")
    if not path.is_file() or path.is_symlink() or getattr(path, "is_junction", lambda: False)():
        raise ValueError(f"Not a regular selected file: {path.name}")
    for parent in path.parents:
        if parent.is_symlink() or getattr(parent, "is_junction", lambda: False)():
            raise ValueError(f"Linked path rejected: {path.name}")
        if parent == allowed_root:
            break
    if not path.resolve().is_relative_to(allowed_root.resolve()):
        raise ValueError(f"Resolved path escapes allowed root: {path.name}")
    rel = path.relative_to(allowed_root)
    if any(part.lower() in FORBIDDEN_PARTS for part in rel.parts):
        raise ValueError(f"Private or transient content rejected: {rel}")
    if path.suffix.lower() in FORBIDDEN_SUFFIXES or path.name.lower() in {"model.json", ".env"}:
        raise ValueError(f"Private or raw file rejected: {rel}")
    if path.name.lower().startswith(".env.") and path.name.lower() != ".env.example":
        raise ValueError(f"Private environment file rejected: {rel}")
    if "data" in (part.lower() for part in rel.parts):
        raise ValueError(f"Raw/model data is not part of this package: {rel}")
    if "papers" in rel.parts and "official" in rel.parts:
        raise ValueError(f"Do not republish full official paper/code/data files: {rel}")
    data = path.read_bytes()
    if path.suffix.lower() in TEXT_SUFFIXES and SECRET_PATTERN.search(data.decode("utf-8-sig")):
        raise ValueError(f"Potential credential rejected: {rel}")
    return data


def required_project_files():
    files = [ROOT / "src/enterprise_agent" / name for name in (
        "workflow_evidence_refs.py", "workflow_reference_ui.py", "integration_ui.py")]
    files += [ROOT / "tests" / name for name in (
        "test_workflow_evidence_refs.py", "test_workflow_reference_ui.py",
        "test_workflow_explicit_schema_experiment.py")]
    files += [ROOT / "scripts/run_memory_research_v11_explicit_schema.py",
              ROOT / "docs/research-latest.md"]
    files += [ROOT / "docs/memory-research-mr11" / name for name in (
        "explicit-schema-protocol-20261127.md", "papers-20261127.md", "results-20261127.md")]
    files += [OUT / name for name in (
        "freeze.public.json", "preflight.public.json", "formation.public.json",
        "formation-reviewed.public.json", "formation.public.cost.json",
        "source-audit.public.json", "source-audit-initial-failure.public.json", "ledger.final.public.json", "format-diagnostics.public.json",
        "semantic-review.public.json", "source-selection.json", "comparison.public.json",
        "comparison.png", "comparison.svg", "comparison-coverage-v2.png", "comparison-coverage-v2.svg", "comparison-coverage-v2.md", "acceptance.public.json", "live.log",
        "focused.junit.xml", "historical-negative-replay.public.json")]
    files += [OUT / "checks-full" / name for name in (
        "result.public.json", "pytest.junit.xml", "ruff.log",
        "root-databases.before.json", "root-databases.after.json")]
    files += [OUT / "papers" / name for name in ("paper-notes.md", "manifest.json")]
    files += [OUT / "evaluator/semantic-checklist.json"]
    files += sorted((OUT / "evaluator").glob("*.json"))
    # Only reviewed screenshot artifacts, never a recursive copy of caches or source logs.
    ui_files = sorted(p for p in (OUT / "ui-capture").glob("*")
                      if p.is_file() and p.suffix.lower() in {".png", ".json", ".md"})
    if not any(p.suffix.lower() == ".png" for p in ui_files):
        raise FileNotFoundError("Final ui-capture screenshots are required before packaging")
    if not any(p.suffix.lower() == ".json" for p in ui_files):
        raise FileNotFoundError("Final ui-capture checks are required before packaging")
    files += ui_files
    files += [ROOT / "tests/test_workflow_schema_replay.py"]
    for folder in ('ui-capture-initial', 'ui-capture-selector-failure'):
        files += sorted(p for p in (OUT / folder).glob('*') if p.is_file() and p.suffix.lower() in {'.png','.json','.md'})
    # Historical results remain explicit and are not today's scores.
    files += [ROOT / 'docs/memory-research-mr11/results-20261126.md']
    yesterday = OUT.parent / '20261126-evidence-refs-v1'
    files += [yesterday / name for name in (
        'comparison.public.json', 'formation.public.json', 'formation.public.cost.json',
        'semantic-review.public.json', 'acceptance.public.json')]
    files += [ROOT / "docs/memory-research-mr11" / name for name in (
        "results-20261125.md", "multirule-protocol-20261125.md", "papers-20261125.md")]
    files += [OLD / name for name in (
        "formation.public.json", "formation-reviewed.public.json", "comparison.public.json",
        "comparison.png", "comparison.svg", "acceptance.public.json", "semantic-review.public.json")]
    files += [OLD / "ui-capture-v2/MULTI-summary.png"]
    return sorted(set(files))


def code_files():
    # Retain yesterday's complete code-snapshot selection; no runtime/data/models/config secrets.
    selected = list((ROOT / "src").rglob("*.py")) + list((ROOT / "scripts").glob("*.py"))
    selected += [ROOT / name for name in ("app.py", "pyproject.toml", "AGENTS.md")]
    selected += list((ROOT / "prompts").rglob("*.md"))
    selected += list((ROOT / "config").glob("*.example.json"))
    selected += [p for p in (ROOT / "requirements.lock.txt", ROOT / "requirements-rag.lock.txt",
                             ROOT / ".streamlit/config.toml") if p.is_file()]
    base = ROOT / "artifacts/memory_research/mr-v9/longmemeval-v2-20261106"
    selected += [base / name for name in (
        "reading/index_windows.py", "reading/deterministic_score.py",
        "reading-content-guard/guard.py", "reading-ui-actions/content_boundary.py")]
    return sorted(set(selected))


def readme(*args):
    formation=read_json(OUT/'formation.public.json'); comparison=read_json(OUT/'comparison.public.json')
    groups=comparison['groups']
    return "# 2026-11-27 近期成果与共同格式修复\n\n"+"20个固定形成槽，21次真实请求（含一次失败后重试），5份公开开发回归指南。并非Agent任务正确率。\n\n"+"[完整报告](docs/memory-research-mr11/results-20261127.md) · [课堂展示](presentation/README.md)\n\n"+f"QUOTE/REF整份绑定：{groups['QUOTE']['bound']}/10、{groups['REF']['bound']}/10；已知token {formation['known_tokens']}，另一次失败请求用量未知。原文语义、经验采用和任务收益分别记录。未经授权未发布知识。\n\n"+"新增入口为原应用知识库流程中的共同格式修复；完整代码见code-snapshot.zip。源资料、数据库、索引、密钥不上传。旧失败和课堂材料保留，跨天修复不是记忆增益因果证明。\n"


def main():
    if DEST.exists():
        raise FileExistsError("Existing delivery is preserved; choose a new version instead")
    project = required_project_files()
    source_code = code_files()
    helper_names = ("audit_outputs.py", "finalize.py", "run_full_checks.py", "preview.py", "capture_ui.py", "capture_ui_v2.py", "diagnose_capture.py", "package_delivery.py")
    helpers = [WORK / name for name in helper_names]
    diagnosis_path = OUT / "format-diagnostics.public.json"
    missing = [str(p) for p in project + source_code + helpers + [diagnosis_path] if not p.is_file()]
    if missing:
        raise FileNotFoundError("Required delivery inputs are unfinished:\n" + "\n".join(missing))
    # Read/scan everything before creating the destination. Copied bytes and hashes agree.
    project_bytes = [(p, safe_bytes(p, ROOT)) for p in project]
    code_bytes = [(p, safe_bytes(p, ROOT)) for p in source_code]
    helper_bytes = [(p, safe_bytes(p, WORK)) for p in helpers]
    diagnostic_bytes = safe_bytes(diagnosis_path, ROOT)
    formation = read_json(OUT / "formation.public.json")
    comparison = read_json(OUT / "comparison.public.json")
    acceptance = read_json(OUT / "acceptance.public.json")
    diagnosis = read_json(diagnosis_path)
    if (formation["actual_model_requests"] != 21
            or formation["published_cards"] != 0 or formation["official_task_accuracy"] is not None
            or len(formation['records']) != 20):
        raise ValueError("Final formation differs from the inspected frozen round; review before packaging")
    for group in ('QUOTE','REF'):
        assert sum(row['draft'] is not None for row in formation['records'] if row['group']==group)==comparison['groups'][group]['bound']
    README = readme(formation, comparison, acceptance, diagnosis)
    DEST.mkdir()
    for path, data in project_bytes:
        target = DEST / path.relative_to(ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    code_manifest = []
    with zipfile.ZipFile(DEST / "code-snapshot.zip", "x", zipfile.ZIP_DEFLATED) as archive:
        for path, data in code_bytes:
            name = path.relative_to(ROOT).as_posix()
            archive.writestr(name, data)
            code_manifest.append({"path": name, "sha256": sha_bytes(data), "bytes": len(data)})
    (DEST / "code-snapshot.manifest.json").write_text(json.dumps(code_manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    tool_folder = DEST / "reproduction-tools"
    tool_folder.mkdir()
    for path, data in helper_bytes:
        (tool_folder / path.name).write_bytes(data)
    diagnostic_folder = DEST / "reproduction-diagnostics"
    diagnostic_folder.mkdir()
    (diagnostic_folder / diagnosis_path.name).write_bytes(diagnostic_bytes)
    (DEST / "README.md").write_text(README, encoding="utf-8")
    entries = [{"path": p.relative_to(DEST).as_posix(), "sha256": sha_bytes(p.read_bytes()), "bytes": p.stat().st_size}
               for p in sorted(DEST.rglob("*")) if p.is_file()]
    (DEST / "manifest.json").write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
    checkpoint = WORK / "local-checkpoint-files.json"
    with checkpoint.open("x", encoding="utf-8") as stream:
        json.dump([p.relative_to(ROOT).as_posix() for p in project], stream, ensure_ascii=False, indent=2)
    print(json.dumps({"files": len(entries), "code_files": len(code_manifest),
                      "bytes": sum(p.stat().st_size for p in DEST.rglob("*") if p.is_file()),
                      "remote_upload_performed": False}, ensure_ascii=False))


if __name__ == "__main__":
    main()
