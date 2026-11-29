"""Shared conservative export path/credential guards, preserved from prior delivery."""

import hashlib

import json

import re

import zipfile

from pathlib import Path

ROOT = Path("D:/大四上实验课")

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
