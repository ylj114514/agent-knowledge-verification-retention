"""Final preservation/freeze/credential checks; no scoring or label parsing."""

import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import capture_quality_baseline as baseline
from enterprise_agent.config import load_config
from enterprise_agent.quality_evaluation import assert_freeze
from enterprise_agent.retrieval import EvidenceIndex

ROOT = Path(__file__).resolve().parents[1]


def main():
    directory = ROOT / "artifacts/rag_quality/qa-v1/final"
    if (directory / "acceptance_checks.json").exists():
        raise FileExistsError("Preserve the previous final check")
    directory.mkdir(parents=True, exist_ok=True)
    # Change only the check destination; retain the original immutable baseline.
    baseline.OUTPUT = directory
    preserved = baseline.check() == 0
    frozen = assert_freeze(ROOT, EvidenceIndex(ROOT))
    config = load_config(root=ROOT)
    secret = os.environ.get(config.api_key_env, "").encode()
    names = subprocess.check_output(["git", "ls-files", "-c", "-o", "--exclude-standard", "-z"], cwd=ROOT).decode("utf-8").split("\0")
    names = sorted({name for name in names if name and (ROOT / name).is_file()} |
                   {str(path.relative_to(ROOT)) for path in (ROOT / "runtime").glob("*.sqlite3")})
    leaked, patterns = [], []
    for name in names:
        content = (ROOT / name).read_bytes()
        if secret and len(secret) >= 8 and secret in content:
            leaked.append(name)
        if re.search(rb"\bsk-[A-Za-z0-9_-]{16,}\b", content):
            patterns.append(name)
    credentials = {"exact_check_available": bool(secret), "files_checked": len(names),
                   "exact_matches": leaked, "credential_shaped_matches": patterns,
                   "local_model_config_tracked": "config/model.json" in names}
    credentials["passed"] = bool(secret) and not leaked and not patterns and not credentials["local_model_config_tracked"]
    result = {"created_at": datetime.now(timezone.utc).isoformat(), "preserved": preserved,
              "qa1_freeze_matches": True, "freeze_created_at": frozen["created_at"],
              "index_version": frozen["fingerprint"]["index_version"],
              "credentials": credentials, "passed": preserved and credentials["passed"],
              "boundary": "Only hashes/counts/paths, no key or model hidden reasoning. A frozen runnable index is not proof of all financial content correctness."}
    (directory / "acceptance_checks.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=True))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
