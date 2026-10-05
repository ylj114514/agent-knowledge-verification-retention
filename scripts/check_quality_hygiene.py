"""Keep secret-byte checks in a new artifact; do not overwrite prior audits."""

import json
import os
import re
import subprocess
from pathlib import Path

from enterprise_agent.config import load_config

ROOT = Path(__file__).resolve().parents[1]


def main():
    output = ROOT / "artifacts/rag_quality/qa-v1/credential_hygiene.json"
    if output.exists():
        raise FileExistsError("Keep the existing check; use a new experiment version")
    config = load_config(root=ROOT)
    secret = os.environ.get(config.api_key_env, "").encode()
    paths = subprocess.check_output(
        ["git", "ls-files", "-c", "-o", "--exclude-standard", "-z"], cwd=ROOT,
    ).decode("utf-8").split("\0")
    paths = [name for name in paths if name and (ROOT / name).is_file()]
    paths += [str(path.relative_to(ROOT)) for path in (ROOT / "runtime").glob("*.sqlite3")]
    leaked, shaped = [], []
    for name in paths:
        content = (ROOT / name).read_bytes()
        if secret and len(secret) >= 8 and secret in content:
            leaked.append(name)
        if re.search(rb"\bsk-[A-Za-z0-9_-]{16,}\b", content):
            shaped.append(name)
    result = {"process_secret_available_for_exact_check": bool(secret),
              "files_checked": len(paths), "exact_secret_match_files": leaked,
              "credential_shaped_match_files": shaped,
              "local_model_config_tracked": "config/model.json" in paths,
              "passed": bool(secret) and not leaked and not shaped and "config/model.json" not in paths,
              "boundary": "Only booleans, counts and project paths are emitted. No key is written or printed."}
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=True))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
