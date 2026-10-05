"""Independent candidate content versions; never overwrite the frozen corpus."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from enterprise_agent.audit import _json


def _hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class ContentVersionStore:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.path = self.root / "data" / "content_versions"
        self.path.mkdir(parents=True, exist_ok=True)

    def create_revision(self, content_id, before_text, after_text, reason, evidence,
                        validation, scenario_kind="simulated_error", parent_version=None):
        if scenario_kind not in {"observed", "simulated_error"}:
            raise ValueError("Revision must distinguish observed findings and simulated errors")
        if (not isinstance(content_id, str) or not 1 <= len(content_id) <= 500
                or not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 3000):
            raise ValueError("Content id and reason are required")
        if any(not isinstance(text, str) or not 1 <= len(text) <= 100000
               for text in (before_text, after_text)):
            raise ValueError("Before/after must be bounded nonempty content")
        if before_text == after_text:
            raise ValueError("Revision has no content change")
        if (not isinstance(evidence, list) or not evidence
                or any(not isinstance(item, dict) or not item.get("source_version") for item in evidence)):
            raise ValueError("Versioned original evidence is required")
        if not isinstance(validation, dict) or not validation.get("executed"):
            raise ValueError("Executed validation records are required, not claimed improvements")
        revision_id = "revision_" + uuid4().hex
        directory = self.path / revision_id
        directory.mkdir()
        # These are independent proposed content files, not corpus pages or chunks.
        before_path, after_path = directory / "before.txt", directory / "after.txt"
        before_path.write_text(before_text, encoding="utf-8", newline="\n")
        after_path.write_text(after_text, encoding="utf-8", newline="\n")
        record = {"schema_version": 1, "revision_id": revision_id, "content_id": content_id,
                  "created_at": datetime.now(timezone.utc).isoformat(),
                  "scenario_kind": scenario_kind, "parent_version": parent_version,
                  "before_sha256": _hash(before_text), "after_sha256": _hash(after_text),
                  "before_file": str(before_path.relative_to(self.root)),
                  "after_file": str(after_path.relative_to(self.root)),
                  "reason": reason, "evidence": evidence, "actual_validation": validation,
                  "review_status": "pending", "publication_status": "candidate_only",
                  "corpus_modified": False, "index_modified": False,
                  "formal_memory_published": False, "active_content_version_changed": False}
        payload = _json(record)
        manifest_path = directory / "manifest.json"
        manifest_path.write_text(payload, encoding="utf-8", newline="\n")
        (directory / "manifest.sha256").write_text(_hash(payload), encoding="ascii", newline="\n")
        return json.loads(payload)

    def get_revision(self, revision_id, include_text=True):
        if (not isinstance(revision_id, str) or not revision_id.startswith("revision_")
                or len(revision_id) != 41 or any(char not in "0123456789abcdef" for char in revision_id[9:])):
            raise ValueError("Invalid revision identifier")
        directory = self.path / revision_id
        payload = (directory / "manifest.json").read_text(encoding="utf-8")
        if _hash(payload) != (directory / "manifest.sha256").read_text(encoding="ascii"):
            raise ValueError("Revision manifest integrity check failed")
        record = json.loads(payload)
        for name in ("before", "after"):
            path = (self.root / record[f"{name}_file"]).resolve()
            if not path.is_relative_to(directory.resolve()):
                raise ValueError("Version content must remain in its immutable directory")
            text = path.read_text(encoding="utf-8")
            if _hash(text) != record[f"{name}_sha256"]:
                raise ValueError("Revision content integrity check failed")
            if include_text:
                record[f"{name}_text"] = text
        return record

    def list_revisions(self, limit=50):
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError("limit must be 1..200")
        directories = sorted(self.path.glob("revision_*"), key=lambda path: path.stat().st_mtime, reverse=True)
        return [self.get_revision(path.name, include_text=False) for path in directories[:limit]]
