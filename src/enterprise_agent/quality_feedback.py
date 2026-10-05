"""Append-only, unapproved correction/method candidates, excluded from memory."""

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from enterprise_agent.audit import _json


class CandidateFeedbackStore:
    def __init__(self, db_path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path, timeout=10) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS quality_feedback_candidates (
                    candidate_id TEXT PRIMARY KEY, created_at TEXT NOT NULL,
                    kind TEXT NOT NULL, payload TEXT NOT NULL, payload_sha256 TEXT NOT NULL
                );
                CREATE TRIGGER IF NOT EXISTS quality_feedback_no_update
                    BEFORE UPDATE ON quality_feedback_candidates
                    BEGIN SELECT RAISE(ABORT, 'Feedback candidates are immutable'); END;
                CREATE TRIGGER IF NOT EXISTS quality_feedback_no_delete
                    BEFORE DELETE ON quality_feedback_candidates
                    BEGIN SELECT RAISE(ABORT, 'Feedback candidates are immutable'); END;
            """)

    def append(self, kind, method, basis, conditions, limitations=None, origin_revision_id=None):
        if kind not in {"correction_suggestion", "reusable_method"}:
            raise ValueError("Only method/correction candidates are allowed")
        if not isinstance(method, str) or not 1 <= len(method.strip()) <= 3000:
            raise ValueError("A bounded concrete method is required")
        if (not isinstance(basis, list) or not 1 <= len(basis) <= 20
                or any(not isinstance(item, dict) or not item.get("source_version") for item in basis)):
            raise ValueError("Candidates require 1..20 versioned evidence basis records")
        if (not isinstance(conditions, list) or not 1 <= len(conditions) <= 20
                or any(not isinstance(item, str) or not 1 <= len(item.strip()) <= 1000 for item in conditions)):
            raise ValueError("Candidates require explicit bounded applicability conditions")
        limitations = limitations or []
        if not isinstance(limitations, list) or any(not isinstance(item, str) or len(item) > 1000 for item in limitations):
            raise ValueError("Invalid limitations")
        record = {"candidate_id": "feedback_" + uuid4().hex,
                  "created_at": datetime.now(timezone.utc).isoformat(), "kind": kind,
                  "method": method, "basis": basis, "conditions": conditions,
                  "limitations": limitations, "origin_revision_id": origin_revision_id,
                  "review_status": "pending", "publication_status": "candidate_only",
                  "eligible_for_agent_memory": False, "indexed": False}
        payload = _json(record)
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        with sqlite3.connect(self.db_path, timeout=10) as db:
            db.execute("INSERT INTO quality_feedback_candidates VALUES(?,?,?,?,?)",
                       (record["candidate_id"], record["created_at"], kind, payload, digest))
        return json.loads(payload)

    @staticmethod
    def _decode(row):
        if row is None:
            return None
        if hashlib.sha256(row[0].encode("utf-8")).hexdigest() != row[1]:
            raise ValueError("Candidate feedback integrity check failed")
        return json.loads(row[0])

    def get_candidate(self, candidate_id):
        with sqlite3.connect(self.db_path, timeout=10) as db:
            return self._decode(db.execute("SELECT payload,payload_sha256 FROM quality_feedback_candidates WHERE candidate_id=?",
                                           (candidate_id,)).fetchone())

    def list_candidates(self, limit=50):
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError("limit must be 1..200")
        with sqlite3.connect(self.db_path, timeout=10) as db:
            return [self._decode(row) for row in db.execute(
                "SELECT payload,payload_sha256 FROM quality_feedback_candidates ORDER BY created_at DESC LIMIT ?", (limit,))]
