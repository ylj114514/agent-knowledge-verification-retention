"""Trusted, versioned guide sources for the existing KnowledgeStore review path."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from enterprise_agent.workflow_source_adapter import RegisteredWorkflowSource


class WorkflowKnowledgeSources:
    def __init__(self, releases, current):
        # Trusted application snapshots only, never model or candidate payloads.
        self.releases = dict(releases)
        self.current = dict(current)
        if any((doc, version) not in self.releases for doc, version in self.current.items()):
            raise ValueError("Missing registered workflow release")
        if any(not doc.startswith("workflow:") or not isinstance(reader, RegisteredWorkflowSource)
               for (doc, _), reader in self.releases.items()):
            raise ValueError("Expected a registered workflow reader")

    @classmethod
    def from_project(cls, root, readable_ids):
        from enterprise_agent.workflow_factored_ui import SOURCE_VERSION, _catalog
        allowed = tuple(readable_ids)
        reader = _catalog(Path(root), allowed)
        versions = {"workflow:" + tid: SOURCE_VERSION for tid in allowed}
        return cls({(doc, ver): reader for doc, ver in versions.items()}, versions)

    def source(self, doc, version, *, historical=False):
        if (doc, version) not in self.releases or (not historical and self.current.get(doc) != version):
            raise ValueError("Workflow source version unavailable")
        tid = doc.removeprefix("workflow:")
        info = self.releases[doc, version].metadata(tid)
        if info["source_version"] != version:
            raise ValueError("Workflow source registration mismatch")
        return {"doc_id": doc, "source_version": version, "sha256": info["source_hash"],
                "source_kind": "workflow_guide", "publication_date": None, "is_synthetic": False}

    def evidence(self, item):
        doc, version = item["doc_id"], item["source_version"]
        document = self.source(doc, version)
        reader = self.releases[doc, version]
        tid, quote = doc.removeprefix("workflow:"), item.get("quote")
        if not isinstance(quote, str) or not quote.strip():
            raise ValueError("Missing original workflow quote")
        # Imported IDs bind the exact position as well as the quote. Restrict
        # lookup to the registered guide state; other trajectory states may
        # contain unrelated tasks and are never publication evidence.
        guide = reader.read_trajectory(tid)["states"][3]["accessibility_tree"]
        start = guide.find(quote)
        while start >= 0:
            locator = reader.make_quote(tid, 3, "accessibility_tree", start, start + len(quote))
            raw = json.dumps(locator, ensure_ascii=False, sort_keys=True, allow_nan=False,
                             separators=(",", ":")).encode()
            if "workflow-evidence:" + hashlib.sha256(raw).hexdigest() == item["evidence_id"]:
                if reader.verify_quote(locator)["status"] != "matched":
                    raise ValueError("Workflow quote verification failed")
                return {**item, "ok": True, "raw_text": quote, "text": quote, "document": document,
                        "is_synthetic": False, "pdf_page": None, "line_start": None, "line_end": None,
                        "original_position": {k: v for k, v in locator.items() if k != "quote"}}
            start = guide.find(quote, start + 1)
        raise ValueError("Workflow evidence identity differs from registered guide")
