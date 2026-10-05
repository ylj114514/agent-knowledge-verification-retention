"""Append-only candidate verification records; never loaded as Agent memory."""

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from enterprise_agent.audit import _json


class VerificationStore:
    def __init__(self, db_path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path, timeout=10) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS verification_candidates (
                    record_id TEXT PRIMARY KEY, task_id TEXT NOT NULL,
                    session_id TEXT NOT NULL, claim_id TEXT NOT NULL,
                    created_at TEXT NOT NULL, payload TEXT NOT NULL,
                    payload_sha256 TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS verification_task
                    ON verification_candidates(task_id, created_at);
                CREATE TRIGGER IF NOT EXISTS verification_no_update
                    BEFORE UPDATE ON verification_candidates
                    BEGIN SELECT RAISE(ABORT, 'Candidate records are immutable'); END;
                CREATE TRIGGER IF NOT EXISTS verification_no_delete
                    BEFORE DELETE ON verification_candidates
                    BEGIN SELECT RAISE(ABORT, 'Candidate records are immutable'); END;
            """)

    def append(self, record):
        if not isinstance(record, dict):
            raise ValueError("Candidate record must be an object")
        if any(not record.get(key) for key in ("task_id", "session_id", "claim_id", "statement")):
            raise ValueError("Candidate record requires task/session/claim/statement")
        if record.get("publication_status") != "candidate_only":
            raise ValueError("Only unpublished candidates can be appended")
        if record.get("status") not in {
            "supported", "contradicted", "insufficient_evidence", "needs_human_review",
        }:
            raise ValueError("Unknown verification status")
        saved = {**record, "record_id": "verification_" + uuid4().hex,
                 "created_at": datetime.now(timezone.utc).isoformat(),
                 "review_status": "pending", "publication_status": "candidate_only"}
        payload = _json(saved)
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        with sqlite3.connect(self.db_path, timeout=10) as db:
            db.execute("""INSERT INTO verification_candidates
                (record_id,task_id,session_id,claim_id,created_at,payload,payload_sha256)
                VALUES (?,?,?,?,?,?,?)""", (
                saved["record_id"], saved["task_id"], saved["session_id"], saved["claim_id"],
                saved["created_at"], payload, digest,
            ))
        return json.loads(payload)

    @staticmethod
    def _decode(row):
        if row is None:
            return None
        if hashlib.sha256(row[0].encode("utf-8")).hexdigest() != row[1]:
            raise ValueError("Candidate payload integrity check failed")
        return json.loads(row[0])

    def get_record(self, record_id):
        with sqlite3.connect(self.db_path, timeout=10) as db:
            return self._decode(db.execute(
                "SELECT payload,payload_sha256 FROM verification_candidates WHERE record_id=?",
                (record_id,),
            ).fetchone())

    def list_records(self, limit=50, task_id=None):
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError("limit must be 1..200")
        with sqlite3.connect(self.db_path, timeout=10) as db:
            if task_id is None:
                rows = db.execute("""SELECT payload,payload_sha256 FROM verification_candidates
                    ORDER BY created_at DESC, record_id LIMIT ?""", (limit,))
            else:
                rows = db.execute("""SELECT payload,payload_sha256 FROM verification_candidates
                    WHERE task_id=? ORDER BY created_at DESC, record_id LIMIT ?""", (task_id, limit))
            return [self._decode(row) for row in rows]
