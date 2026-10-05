"""Report only counts/paths, never expose the configured process secret."""

import json
import os
import re
import subprocess
from pathlib import Path

from enterprise_agent.config import load_config

ROOT = Path(__file__).resolve().parents[1]


def main():
    config = load_config(root=ROOT)
    secret = os.environ.get(config.api_key_env, "").encode()
    paths = subprocess.check_output(
        ["git", "ls-files", "-c", "-o", "--exclude-standard", "-z"], cwd=ROOT,
    ).decode("utf-8").split("\0")
    paths = [name for name in paths if name and (ROOT / name).is_file()]
    # Runtime stores are intentionally ignored by Git but still checked for leaks.
    paths += [str(path.relative_to(ROOT)) for path in (ROOT / "runtime").glob("*.sqlite3")]
    leaked = []
    credential_patterns = []
    for name in paths:
        content = (ROOT / name).read_bytes()
        if secret and len(secret) >= 8 and secret in content:
            leaked.append(name)
        if re.search(rb"\bsk-[A-Za-z0-9_-]{16,}\b", content):
            credential_patterns.append(name)
    result = {"process_secret_available_for_exact_check": bool(secret),
              "files_checked": len(paths), "exact_secret_match_files": leaked,
              "credential_shaped_match_files": credential_patterns,
              "local_model_config_tracked": "config/model.json" in paths,
              "passed": bool(secret) and not leaked and not credential_patterns
                        and "config/model.json" not in paths,
              "boundary": "No secret value is printed or stored. This is a project-file check, not a general security assessment."}
    (ROOT / "artifacts/credential_hygiene_verification.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
