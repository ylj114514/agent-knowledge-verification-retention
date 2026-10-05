"""Append-only human feedback; never changes evaluator labels or memory status."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


class ResearchReviewStore:
    def __init__(self, root, version='rn-v1'):
        if version != 'rn-v1':
            raise ValueError('Unknown research version')
        self.path = Path(root) / 'artifacts/research_next' / version / 'review/human_reviews.sqlite3'
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path) as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS human_reviews (
                    review_id TEXT PRIMARY KEY, case_id TEXT NOT NULL,
                    created_at TEXT NOT NULL, payload TEXT NOT NULL,
                    payload_sha256 TEXT NOT NULL);
                CREATE TRIGGER IF NOT EXISTS human_reviews_no_update
                    BEFORE UPDATE ON human_reviews BEGIN
                    SELECT RAISE(ABORT,'Human review history is immutable'); END;
                CREATE TRIGGER IF NOT EXISTS human_reviews_no_delete
                    BEFORE DELETE ON human_reviews BEGIN
                    SELECT RAISE(ABORT,'Human review history is immutable'); END;
            ''')

    def append(self, case_id, decision, reviewer_name, reason, evidence_record,
               independence_attested=False, original_checked=False):
        if decision not in {'supports', 'disputes', 'uncertain'}:
            raise ValueError('Unknown human feedback decision')
        for name, value, bound in [('case_id', case_id, 200), ('reviewer_name', reviewer_name, 100),
                                   ('reason', reason, 4000)]:
            if not isinstance(value, str) or not value.strip() or len(value) > bound:
                raise ValueError(name + ' requires bounded actual input')
        if not isinstance(evidence_record, dict) or not evidence_record.get('doc_id'):
            raise ValueError('Source-bound evidence record required')
        if decision == 'supports' and not original_checked:
            raise ValueError('Confirmation requires checking original evidence')
        record = {'review_id': 'human_review_' + uuid4().hex, 'case_id': case_id,
                  'created_at': datetime.now(timezone.utc).isoformat(),
                  'decision': decision, 'reviewer_name': reviewer_name.strip(),
                  'reason': reason.strip(), 'original_checked': bool(original_checked),
                  'independence_attested': bool(independence_attested),
                  'identity_boundary': 'Local user-entered identity; no authenticated signature.',
                  'evidence_record': evidence_record,
                  'evidence_record_sha256': hashlib.sha256(json.dumps(evidence_record,
                      ensure_ascii=False, sort_keys=True).encode()).hexdigest(),
                  'label_changed': False, 'knowledge_published': False,
                  'boundary': 'Human feedback only. A new reviewed dataset or knowledge version requires a separate explicit freeze/review operation.'}
        payload = json.dumps(record, ensure_ascii=False, sort_keys=True)
        with sqlite3.connect(self.path) as db:
            db.execute('INSERT INTO human_reviews VALUES(?,?,?,?,?)',
                       (record['review_id'], case_id, record['created_at'], payload,
                        hashlib.sha256(payload.encode()).hexdigest()))
        return record

    def list_reviews(self, case_id=None):
        with sqlite3.connect(self.path) as db:
            query = 'SELECT payload,payload_sha256 FROM human_reviews'
            values = ()
            if case_id is not None:
                query += ' WHERE case_id=?'
                values = (case_id,)
            rows = db.execute(query + ' ORDER BY created_at,review_id', values).fetchall()
        records = []
        for payload, checksum in rows:
            if hashlib.sha256(payload.encode()).hexdigest() != checksum:
                raise ValueError('Human feedback integrity check failed')
            records.append(json.loads(payload))
        return records
