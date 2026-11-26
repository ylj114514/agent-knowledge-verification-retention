"""Prepare the bounded MR11 2026-11-26 public delivery after all outputs exist.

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
VERSION = "20261126-evidence-refs-v1"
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
        "test_workflow_reference_experiment.py")]
    files += [ROOT / "scripts/run_memory_research_v11_evidence_refs.py",
              ROOT / "docs/research-latest.md"]
    files += [ROOT / "docs/memory-research-mr11" / name for name in (
        "evidence-refs-protocol-20261126.md", "papers-20261126.md", "results-20261126.md")]
    files += [OUT / name for name in (
        "freeze.public.json", "preflight.public.json", "formation.public.json",
        "formation-reviewed.public.json", "formation.public.cost.json",
        "source-audit.public.json", "ledger.final.public.json", "binding-diagnosis.public.json",
        "semantic-review.public.json", "source-selection.json", "comparison.public.json",
        "comparison.png", "comparison.svg", "acceptance.public.json", "live.log",
        "focused.junit.xml", "previous-report-readability.public.json")]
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
    for folder in ('ui-capture-initial', 'ui-capture-selector-failure'):
        files += sorted(p for p in (OUT / folder).glob('*') if p.is_file() and p.suffix.lower() in {'.png','.json','.md'})
    # Yesterday remains an explicit historical, readable comparison, not today's scores.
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


def readme(formation, comparison, acceptance, diagnosis):
    groups = comparison.get("groups", {})
    table = []
    for group in ("QUOTE", "REF"):
        rows = [r for r in formation["records"] if r["group"] == group]
        bound = sum(r.get("draft") is not None and r.get("binding_status") == "source_bound_semantics_pending"
                    for r in rows)
        stats = groups.get(group, {})
        states = stats.get("semantic_statuses", {})
        denominator = stats.get("semantic_items")
        semantic = (f"{states.get('supported', 0)}/{denominator}" if type(denominator) is int
                    and isinstance(states, dict) else "见最终逐项记录")
        local = diagnosis["by_group"][group]["local_reference_statuses"]
        matched = local.get("source_matched_locally", 0)
        total = sum(local.values())
        table.append(f"| {group} | {bound}/{len(rows)} | {matched}/{total}（事后局部） | {semantic} |")
    tests = acceptance.get("pytest", {})
    test_sentence = (f"最终验收记录：pytest通过{tests.get('passed', '未记录')}，"
                     f"跳过{tests.get('skipped', '未记录')}；Ruff状态{acceptance.get('ruff_passed', '未记录')}，"
                     f"原数据库未变状态{acceptance.get('root_databases_unchanged', '未记录')}。")
    return f'''# MR11：用固定证据编号替代逐字抄写的真实对照

2026-11-26完成{formation['actual_model_requests']}次真实形成请求、{formation['known_tokens']} token。
同一批5份公开指南，两组各两次重复；全部属于开发回归。QUOTE/REF整份草稿绑定均0/10，**本轮形成不成功**。
没有任务正确率或实际采用成绩，没有发布新知识；不把局部定位成功冒充机制收益。

| 组别 | 整份绑定通过 | 局部引用定位 | 助手清单支持项 |
|---|---:|---:|---:|
{chr(10).join(table)}

共同失败是20份回复都把顶层object写成字符串，而冻结schema要求text/evidence对象。
REF另有一份输出9条规则，超过8条上限。局部135/138与185/185是在整份失败后逐规则检查所得，
不是整份可用草稿通过率，也不证明所引用文本支持结论。语义计数仅从最终comparison文件读取，
属于开发助手原文检查，不是独立人工审核或官方基准得分；pending不计通过。

[本轮结果](docs/memory-research-mr11/results-20261126.md) · [固定协议](docs/memory-research-mr11/evidence-refs-protocol-20261126.md) · [论文采用边界](docs/memory-research-mr11/papers-20261126.md)

![实际对照](artifacts/memory_research/mr-v11/{VERSION}/comparison.png)

[实际页面截图及检查](artifacts/memory_research/mr-v11/{VERSION}/ui-capture/)是已保存结果回放，截图时不调用模型。
{test_sentence} 工程检查通过不能改变本轮形成失败结论。
昨日结果单独保留：[11月25日报告](docs/memory-research-mr11/results-20261125.md)。

## 复现与回放

完整应用代码见code-snapshot.zip及逐文件哈希清单。本机原项目虚拟环境运行
`streamlit run app.py`，知识库工作区进入“引用抄写与固定编号”。已保存结果回放不会消费模型API。

本轮冻结版本不能删除输出重跑。新的形成实验必须使用独立新版本、固定源清单与量表；
先prepare、preflight，再经授权run。summarize只能读取已有归档并保留历史输出。
运行入口为`scripts/run_memory_research_v11_evidence_refs.py`。reproduction-tools保存实际审计、
汇总、离线检查、预览和截图辅助脚本；它们需要原项目环境与已有本机资料，不是缺数据自动补造工具。

公开包不含密钥、私有config/model.json、环境变量值、数据库、索引、完整runtime轨迹或原始数据。
论文仅包含自行整理的notes与固定版本manifest，不上传PDF、作者实现全文或官方数据/答案。
原始请求继续保存在本机runtime；该包不是带全部数据的一键部署包。
所有费用来自实际usage按单价估算，并非账户扣款账单；未知费用不计零。
'''


def main():
    if DEST.exists():
        raise FileExistsError("Existing delivery is preserved; choose a new version instead")
    project = required_project_files()
    source_code = code_files()
    helper_names = ("audit_outputs.py", "finalize.py", "run_full_checks.py", "preview.py", "capture_ui.py", "capture_ui_v1.py", "capture_ui_v2.py", "package_delivery.py")
    helpers = [WORK / name for name in helper_names]
    diagnosis_path = WORK / "diagnose-binding-v1.json"
    missing = [str(p) for p in project + source_code + helpers + [diagnosis_path] if not p.is_file()]
    if missing:
        raise FileNotFoundError("Required delivery inputs are unfinished:\n" + "\n".join(missing))
    # Read/scan everything before creating the destination. Copied bytes and hashes agree.
    project_bytes = [(p, safe_bytes(p, ROOT)) for p in project]
    code_bytes = [(p, safe_bytes(p, ROOT)) for p in source_code]
    helper_bytes = [(p, safe_bytes(p, WORK)) for p in helpers]
    diagnostic_bytes = safe_bytes(diagnosis_path, WORK)
    formation = read_json(OUT / "formation.public.json")
    comparison = read_json(OUT / "comparison.public.json")
    acceptance = read_json(OUT / "acceptance.public.json")
    diagnosis = read_json(diagnosis_path)
    if (formation["actual_model_requests"] != 20 or formation["known_tokens"] != 106374
            or formation["published_cards"] != 0 or formation["official_task_accuracy"] is not None
            or any(row["draft"] is not None for row in formation["records"])):
        raise ValueError("Final formation differs from the inspected frozen round; review before packaging")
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
