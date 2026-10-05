"""Exact secret check, emitting only booleans, counts and paths."""

import json
import os
import re
import subprocess
from pathlib import Path

from enterprise_agent.config import load_config

ROOT = Path(__file__).resolve().parents[1]


def main():
    target = ROOT / "artifacts/knowledge_retention/credential-hygiene.json"
    if target.exists():
        raise ValueError("Existing check must be retained")
    config = load_config(root=ROOT)
    secret = os.environ.get(config.api_key_env, "").encode()
    names = subprocess.check_output(["git", "ls-files", "-c", "-o", "--exclude-standard", "-z"],cwd=ROOT).decode().split("\0")
    paths = [ROOT / name for name in names if name and (ROOT / name).is_file()]
    paths += list((ROOT / "runtime").glob("*.sqlite3"))
    paths += list((ROOT / "artifacts/knowledge_retention").glob("*.sqlite3"))
    exact, shaped = [], []
    for path in paths:
        content = path.read_bytes()
        if secret and len(secret) >= 8 and secret in content:
            exact.append(path.relative_to(ROOT).as_posix())
        if re.search(rb"\bsk-[A-Za-z0-9_-]{16,}\b", content):
            shaped.append(path.relative_to(ROOT).as_posix())
    result = {"process_secret_available_for_exact_check": bool(secret), "files_checked": len(paths),
              "exact_secret_match_files": exact, "credential_shaped_match_files": shaped,
              "local_model_config_tracked": "config/model.json" in names,
              "passed": bool(secret) and not exact and not shaped and "config/model.json" not in names,
              "boundary": "No key is printed or persisted in this check."}
    target.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(result,ensure_ascii=True))
    return result


if __name__ == "__main__":
    main()
