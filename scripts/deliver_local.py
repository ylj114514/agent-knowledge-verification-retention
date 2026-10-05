"""Copy verified first-stage deliverables into the user-authorized D directory."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path

EXCLUDED = {".venv", ".tmp", ".cache", ".pytest_cache", ".ruff_cache", "__pycache__", "pytest_data"}


def ignored(folder, names):
    return [name for name in names if name in EXCLUDED or name.endswith(".egg-info")
            or name.startswith("pytest-cache-files-") or name.endswith(".pyc")]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    source = Path(__file__).resolve().parents[1]
    target = args.destination.resolve()
    if target != Path("D:/大四上实验课").resolve() or source == target:
        raise ValueError("Destination must be exactly the user-authorized project directory")
    target.mkdir(parents=True, exist_ok=True)
    if any(target.iterdir()):
        raise ValueError("Destination contains files; preserve and reconcile them before copying")
    shutil.copytree(source, target, dirs_exist_ok=True, ignore=ignored)
    records = []
    for path in target.rglob("*"):
        if not path.is_file() or ".git" in path.parts:
            continue
        relative = path.relative_to(target)
        original = source / relative
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != hashlib.sha256(original.read_bytes()).hexdigest():
            raise ValueError(f"Delivery hash mismatch: {relative}")
        records.append({"path": relative.as_posix(), "sha256": digest, "bytes": path.stat().st_size})
    (target / "artifacts/delivery_manifest.json").write_text(json.dumps({
        "destination": str(target), "files": records, "verification": "all copied bytes matched",
        "environment": "venv recreated separately at the destination; not copied",
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Verified delivery: {len(records)} files at {target}")


if __name__ == "__main__":
    main()
