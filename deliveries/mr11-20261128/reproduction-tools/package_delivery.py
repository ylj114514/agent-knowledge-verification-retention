"""Select and scan today's reproducible public delivery; import has no side effects."""
import hashlib
import json
import re
import zipfile
from pathlib import Path

ROOT = Path("D:/大四上实验课")
WORK = Path(__file__).resolve().parent
VERSION = "20261128-source-revision-v1"
OUT = ROOT / "artifacts/memory_research/mr-v11" / VERSION
DEST = WORK / "delivery"
DESKTOP = Path("C:/Users/52697/Desktop/大四上/近期成果展示_2026-11-28")
TEXT_SUFFIXES = {".py", ".ps1", ".json", ".md", ".txt", ".xml", ".log", ".toml", ".svg"}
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


def required_project_files():
    files = [ROOT / "src/enterprise_agent" / name for name in (
        "workflow_revision_ui.py", "integration_ui.py")]
    files += [ROOT / "tests" / name for name in (
        "test_workflow_source_revision_experiment.py", "test_workflow_revision_ui.py")]
    files += [ROOT / "scripts/run_memory_research_v11_source_revision.py",
              ROOT / "docs/research-latest.md"]
    files += [ROOT / "docs/memory-research-mr11" / name for name in (
        "source-revision-protocol-20261128.md", "papers-20261128.md", "results-20261128.md",
        "failure-analysis-20261128.md", "results-20261127.md", "papers-20261127.md",
        "explicit-schema-protocol-20261127.md")]
    files += [OUT / name for name in (
        "baseline.public.json", "freeze.public.json", "preflight.public.json",
        "formation.public.json", "formation-reviewed.public.json", "formation.public.cost.json",
        "formation.public.stage1.json", "ledger.final.public.json", "source-audit.public.json",
        "validation-diagnostics.public.json", "shared-seed-cost.public.json",
        "semantic-review.public.json", "source-selection.json", "comparison.public.json",
        "comparison-v2.png", "comparison-v2.svg", "chart-v2-provenance.public.json",
        "acceptance.public.json", "visual-check.public.json", "live.log")]
    files += [OUT / "checks-full" / name for name in (
        "result.public.json", "pytest.junit.xml", "ruff.log",
        "root-databases.before.json", "root-databases.after.json")]
    files += [OUT / "papers" / name for name in ("paper-notes.md", "manifest.json")]
    files += sorted((OUT / "evaluator").glob("*.json"))
    files += [OUT / "ui-capture" / name for name in (
        "DIRECT-summary.png", "DIRECT-draft.png", "CRITIQUE-summary.png", "CRITIQUE-draft.png", "acceptance.json")]
    # Prior shared seed quality/cost is explicit historical provenance, not today's bill.
    old = OUT.parent / "20261127-explicit-schema-v1"
    files += [old / name for name in (
        "comparison.public.json", "formation.public.json", "formation.public.cost.json",
        "semantic-review.public.json", "acceptance.public.json")]
    return sorted(set(files))


def scan_pptx(path):
    with zipfile.ZipFile(path) as archive:
        for name in archive.namelist():
            pure = Path(name)
            if pure.is_absolute() or ".." in pure.parts:
                raise ValueError("Unsafe PPTX member")
            if name.endswith((".xml", ".rels")):
                text = archive.read(name).decode("utf-8-sig")
                if SECRET_PATTERN.search(text):
                    raise ValueError("Potential credential in PPTX XML")


def presentation_files():
    names = ["近期成果汇报_知识库构建与知识沉淀机制.pptx", "逐页讲解_近期成果汇报.md", "逐页讲解_近期成果汇报.docx",
             "22页总览.png", "今日实验结果.png", "项目总体架构.png", "阅读与来源说明.md"]
    return [DESKTOP / name for name in names]


def main():
    if DEST.exists():
        raise FileExistsError("Existing delivery is preserved; do not delete to rerun")
    project, code, presentation = required_project_files(), code_files(), presentation_files()
    helpers = [WORK / name for name in (
        "audit_outputs.py", "finalize.py", "run_full_checks.py", "preview.py", "capture_ui.py",
        "diagnose_validation.py", "make_chart.py", "write_review_18_24.py",
        "assemble-review-61-62-91.py", "read_18_24_slot.py", "package_delivery.py", "sync_delivery.py",
        "final_checkpoint.py", "delivery-additions.json")]
    # Root supplies exact additional chart/PPT QA paths after their final visual inspection.
    config = read_json(WORK / "delivery-additions.json")
    additions = []
    for row in config["files"]:
        origin = Path(row["source"])
        allowed = Path(row["allowed_root"])
        relative = Path(row["destination"])
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Invalid delivery destination")
        if sha_bytes(origin.read_bytes()) != row["sha256"]:
            raise ValueError("Reviewed additional file changed")
        additions.append((origin, allowed, relative))
    missing = [str(p) for p in project + code + presentation + helpers + [x[0] for x in additions] if not p.is_file()]
    if missing:
        raise FileNotFoundError("Required deliverables unfinished:\n" + "\n".join(missing))
    project_bytes = [(p, safe_bytes(p, ROOT)) for p in project]
    code_bytes = [(p, safe_bytes(p, ROOT)) for p in code]
    helper_bytes = [(p, safe_bytes(p, WORK)) for p in helpers]
    presentation_bytes = [(p, safe_bytes(p, DESKTOP)) for p in presentation]
    extra_bytes = [(dest, safe_bytes(origin, allowed)) for origin, allowed, dest in additions]
    for path in presentation:
        if path.suffix in {".pptx", ".docx"}:
            scan_pptx(path)
        if path.suffix == ".pptx" and sha_bytes(path.read_bytes()) != config["approved_pptx_sha256"]:
            raise ValueError("Presentation differs from visually inspected final export")
        if path.suffix == ".docx" and sha_bytes(path.read_bytes()) != config["approved_docx_sha256"]:
            raise ValueError("Word notes differ from visually inspected final export")
    formation, comparison = read_json(OUT / "formation.public.json"), read_json(OUT / "comparison.public.json")
    checks = read_json(OUT / "checks-full/result.public.json")
    if (formation["actual_model_requests"] != 39 or formation["slots_planned"] != 20
            or formation["published_cards"] != 0 or formation["official_task_accuracy"] is not None
            or len(formation["records"]) != 20):
        raise ValueError("Round differs from inspected actual results")
    if checks["pytest_returncode"] or checks["ruff_returncode"] or not checks["root_databases_unchanged"]:
        raise ValueError("Required checks not passed")
    for group in ("DIRECT", "CRITIQUE"):
        assert sum(r["draft"] is not None for r in formation["records"] if r["group"] == group) == comparison["groups"][group]["final_bound"]
    assert read_json(OUT / "ui-capture/acceptance.json")["passed"]
    DEST.mkdir()
    for path, data in project_bytes:
        target = DEST / path.relative_to(ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    manifest = []
    with zipfile.ZipFile(DEST / "code-snapshot.zip", "x", zipfile.ZIP_DEFLATED) as archive:
        for path, data in code_bytes:
            name = path.relative_to(ROOT).as_posix()
            archive.writestr(name, data)
            manifest.append({"path": name, "sha256": sha_bytes(data), "bytes": len(data)})
    (DEST / "code-snapshot.manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    for path, data in helper_bytes:
        target = DEST / "reproduction-tools" / path.name
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(data)
    for path, data in presentation_bytes:
        target = DEST / "presentation" / path.name
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(data)
    for relative, data in extra_bytes:
        target = DEST / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            raise FileExistsError("Additional file collides with explicit package selection")
        target.write_bytes(data)
    links = "\n".join(f"- [{p.name}]({p.name})" for p in presentation)
    (DEST / "presentation/README.md").write_text(
        "# 近期成果汇报 · 2026-11-28\n\n真实归档数据与界面截图，非新增Agent任务成绩；PPT中的原文检查为助手核查。"
        "PDF仅在本机桌面交付，本仓库未上传。可编辑SVG、讲稿和图片位于source，配合ppt-master重新导出；"
        "reproduction-tools保留制作脚本，validation保留最终内容与视觉检查。\n\n" + links + "\n", encoding="utf-8")
    groups = comparison["groups"]
    table = "| 指标 | DIRECT | CRITIQUE |\n|---|---:|---:|\n"
    for label, key, suffix in (("最终绑定", "final_bound", "/10"), ("实际请求", "actual_requests", ""),
                               ("已知token", "known_tokens", ""), ("用量未知请求", "unknown_usage_requests", ""),
                               ("已知部分费用估算/元", "estimated_known_cost_cny", "")):
        table += f"| {label} | {groups['DIRECT'][key]}{suffix} | {groups['CRITIQUE'][key]}{suffix} |\n"
    table += f"| 原文清单支持 | {groups['DIRECT']['semantic_statuses'].get('supported',0)}/54 | {groups['CRITIQUE']['semantic_statuses'].get('supported',0)}/54 |\n"
    (DEST / "README.md").write_text(
        "# 来源约束的候选经验修订 · 2026-11-28\n\n"
        "5份公开开发回归指南、20个固定最终槽、39次真实请求。两组共享昨日种子，今日比较连续修订和批评后修订。"
        "这属于经验形成实验；没有跨会话Agent任务正确率或发布授权。\n\n"
        "[完整报告](docs/memory-research-mr11/results-20261128.md) · [失败分析](docs/memory-research-mr11/failure-analysis-20261128.md) · [PPT与讲解](presentation/README.md)\n\n"
        + table + "\n结构与引用绑定不等于语义正确，清单支持不等于整份候选可靠。失败、未评分保留固定分母；费用为usage估算，不是账户账单。"
        "旧种子历史成本单列，不重复计入今日。完整源代码见code-snapshot.zip；原资料、数据库、模型、索引、密钥未上传。\n",
        encoding="utf-8")
    entries = [{"path": p.relative_to(DEST).as_posix(), "sha256": sha_bytes(p.read_bytes()), "bytes": p.stat().st_size}
               for p in sorted(DEST.rglob("*")) if p.is_file()]
    (DEST / "manifest.json").write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
    with (WORK / "local-checkpoint-files.json").open("x", encoding="utf-8") as stream:
        json.dump([p.relative_to(ROOT).as_posix() for p in project], stream, ensure_ascii=False, indent=2)
    print(json.dumps({"files": len(entries), "code_files": len(manifest), "remote_upload_performed": False}, ensure_ascii=False))


if __name__ == "__main__":
    main()
