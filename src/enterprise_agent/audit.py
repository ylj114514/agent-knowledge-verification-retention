"""Observable audit records. These records are never loaded as agent memory."""

import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


def _now():
    return datetime.now(timezone.utc).isoformat()


def redact(value):
    """Redact credential-shaped fields and known environment secrets before storage."""
    if isinstance(value, dict):
        return {
            k: "[REDACTED]" if re.search(r"api.?key|authorization|password|secret|token$", k, re.I)
            else redact(v) for k, v in value.items()
        }
    if isinstance(value, list):
        return [redact(v) for v in value]
    if isinstance(value, str):
        for name, secret in os.environ.items():
            if re.search(r"API_KEY|SECRET|PASSWORD|ACCESS_TOKEN", name, re.I) and len(secret) >= 6:
                value = value.replace(secret, "[REDACTED]")
        value = re.sub(r"\bsk-[A-Za-z0-9_-]{8,}\b", "[REDACTED]", value)
        return value
    return value


def _json(value):
    return json.dumps(redact(value), ensure_ascii=False, default=str)


class AuditStore:
    def __init__(self, db_path):
        self.db_path = Path(db_path)
        self._secrets = set()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS runs (
                    task_id TEXT PRIMARY KEY, session_id TEXT NOT NULL,
                    created_at TEXT NOT NULL, finished_at TEXT, question TEXT NOT NULL,
                    doc_ids TEXT NOT NULL, mode TEXT NOT NULL, model_info TEXT,
                    status TEXT NOT NULL, report TEXT, termination_reason TEXT,
                    model_calls INTEGER DEFAULT 0, tool_calls INTEGER DEFAULT 0, error TEXT
                );
                CREATE TABLE IF NOT EXISTS events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL REFERENCES runs(task_id), session_id TEXT NOT NULL,
                    created_at TEXT NOT NULL, event_type TEXT NOT NULL, name TEXT NOT NULL,
                    arguments TEXT, result TEXT, evidence TEXT, error TEXT
                );
                CREATE INDEX IF NOT EXISTS events_task ON events(task_id, event_id);
            """)

    def add_secret(self, value):
        if value:
            self._secrets.add(value)

    def _json(self, value):
        encoded = _json(value)
        for secret in self._secrets:
            encoded = encoded.replace(json.dumps(secret, ensure_ascii=False)[1:-1], "[REDACTED]")
        return encoded

    @contextmanager
    def _connection(self):
        db = sqlite3.connect(self.db_path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def start_run(self, question, doc_ids, session_id=None, model_info=None, mode="live_agent"):
        task_id = "task_" + uuid4().hex
        session_id = session_id or "session_" + uuid4().hex
        if mode not in {"live_agent", "contract_test", "tool_demo"}:
            raise ValueError("Unknown run mode")
        with self._connection() as db:
            db.execute("""INSERT INTO runs
                (task_id,session_id,created_at,question,doc_ids,mode,model_info,status)
                VALUES (?,?,?,?,?,?,?,?)""",
                (task_id, session_id, _now(), json.loads(self._json(question)), self._json(doc_ids), mode,
                 self._json(model_info or {}), "running"))
        return {"task_id": task_id, "session_id": session_id}

    def record_event(self, task_id, session_id, event_type, name, arguments=None,
                     result=None, evidence=None, error=None):
        with self._connection() as db:
            row = db.execute("SELECT session_id FROM runs WHERE task_id=?", (task_id,)).fetchone()
            if row is None or row[0] != session_id:
                raise ValueError("Task/session mismatch")
            cursor = db.execute("""INSERT INTO events
                (task_id,session_id,created_at,event_type,name,arguments,result,evidence,error)
                VALUES (?,?,?,?,?,?,?,?,?)""",
                (task_id, session_id, _now(), event_type, name, self._json(arguments), self._json(result),
                 self._json(evidence), self._json(error)))
            return cursor.lastrowid

    def finish_run(self, task_id, status, report, termination_reason, model_calls,
                   tool_calls, error=None):
        with self._connection() as db:
            cursor = db.execute("""UPDATE runs SET finished_at=?,status=?,report=?,
                termination_reason=?,model_calls=?,tool_calls=?,error=? WHERE task_id=?""",
                (_now(), status, self._json(report), termination_reason, model_calls, tool_calls,
                 self._json(error), task_id))
            if cursor.rowcount != 1:
                raise ValueError("Unknown task")

    @staticmethod
    def _decode(row):
        if row is None:
            return None
        result = dict(row)
        for key in ("doc_ids", "model_info", "report", "arguments", "result", "evidence", "error"):
            if key in result and result[key] is not None:
                result[key] = json.loads(result[key])
        return result

    def get_run(self, task_id):
        with self._connection() as db:
            return self._decode(db.execute("SELECT * FROM runs WHERE task_id=?", (task_id,)).fetchone())

    def list_runs(self, limit=20):
        if not isinstance(limit, int) or not 1 <= limit <= 200:
            raise ValueError("limit must be 1..200")
        with self._connection() as db:
            return [self._decode(row) for row in db.execute(
                "SELECT * FROM runs ORDER BY created_at DESC LIMIT ?", (limit,))]

    def events(self, task_id):
        with self._connection() as db:
            return [self._decode(row) for row in db.execute(
                "SELECT * FROM events WHERE task_id=? ORDER BY event_id", (task_id,))]

    def export_run(self, task_id):
        run = self.get_run(task_id)
        if run is None:
            raise ValueError("Unknown task")
        return {"run": run, "events": self.events(task_id),
                "record_boundary": "observable tool calls and final report; no private reasoning"}
