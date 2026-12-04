"""Managed, append-only knowledge revisions; no transcript-as-memory shortcut.

The caller supplies trusted local identity. Agent schemas expose draft/search/
issue actions, never review identities or publication actions.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import contextmanager
from copy import deepcopy
from datetime import date, datetime, timezone
from pathlib import Path
from uuid import uuid4

from enterprise_agent.audit import _json
from enterprise_agent.knowledge_validation import KnowledgeValidator, read_saved_candidate, readonly_db

KINDS = {"fact", "method", "correction"}
STATUSES = {"draft", "published", "pending_review", "superseded", "revoked"}
PAYLOAD_FIELDS = {"kind", "title", "body", "why_save", "conditions", "exceptions", "steps",
                  "verification_plan", "origin_tasks", "origin_records", "supporting_evidence",
                  "dependencies", "reader_ids", "is_synthetic", "metric_scope", "fact"}
CONDITION_FIELDS = {"companies", "report_periods", "task_types", "metrics", "valid_from", "valid_to"}
CONTEXT_FIELDS = {"companies", "report_periods", "task_types", "metrics", "available_on", "doc_ids"}
DEFAULT_POLICY = {"schema_version": 1, "identity_boundary": "Local course identity, not enterprise authentication",
                  "actors": {"local_student": {"roles": ["reader", "submitter"]},
                             "local_reviewer": {"roles": ["reader", "submitter", "reviewer"]},
                             "local_demo": {"roles": ["reader", "submitter", "reviewer"]}},
                  "default_reader_ids": ["local_student", "local_reviewer", "local_demo"]}


def _now():
    return datetime.now(timezone.utc).isoformat()


def _strings(value, name, maximum=100):
    if not isinstance(value, list) or len(value) > maximum or any(not isinstance(item, str) or not item.strip() or len(item) > 3000 for item in value):
        raise ValueError(f"{name} must be a bounded list of nonempty strings")
    return list(dict.fromkeys(value))


def _text(value, name, required=True, maximum=6000):
    if not isinstance(value, str) or len(value) > maximum or (required and not value.strip()):
        raise ValueError(f"{name} must be bounded concrete text")
    return value


def _date(value):
    if value is not None and (not isinstance(value, str) or date.fromisoformat(value).isoformat() != value):
        raise ValueError("Date must be YYYY-MM-DD")
    return value


class KnowledgeStore:
    def __init__(self, root, db_path=None, policy=None, audit_db_path=None, origin_runtime_dir=None, *, workflow_sources=None):
        self.root = Path(root).resolve()
        self.db_path = Path(db_path) if db_path else self.root / "runtime/knowledge.sqlite3"
        self.audit_db_path = Path(audit_db_path) if audit_db_path else self.root / "runtime/audit.sqlite3"
        policy_path = self.root / "config/knowledge_policy.json"
        self.policy = deepcopy(policy if policy is not None else
                               json.loads(policy_path.read_text(encoding="utf-8")) if policy_path.exists() else DEFAULT_POLICY)
        if not isinstance(self.policy.get("actors"), dict) or not self.policy["actors"]:
            raise ValueError("Trusted knowledge policy must define local actors")
        self.origin_runtime_dir = (Path(origin_runtime_dir).resolve() if origin_runtime_dir is not None
                                   else self.root / "runtime")
        self.validator = KnowledgeValidator(self.root, origin_runtime_dir=self.origin_runtime_dir,
                                            workflow_sources=workflow_sources)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS knowledge_cards (
                    knowledge_id TEXT PRIMARY KEY, current_version INTEGER NOT NULL,
                    current_status TEXT NOT NULL, owner_id TEXT NOT NULL, created_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS knowledge_revisions (
                    knowledge_id TEXT NOT NULL REFERENCES knowledge_cards(knowledge_id),
                    version INTEGER NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL,
                    payload TEXT NOT NULL, payload_sha256 TEXT NOT NULL,
                    PRIMARY KEY(knowledge_id,version));
                CREATE TABLE IF NOT EXISTS knowledge_events (
                    event_id TEXT PRIMARY KEY, knowledge_id TEXT NOT NULL,
                    version INTEGER NOT NULL, actor_id TEXT NOT NULL, action TEXT NOT NULL,
                    created_at TEXT NOT NULL, payload TEXT NOT NULL, payload_sha256 TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS knowledge_dependencies (
                    knowledge_id TEXT NOT NULL, version INTEGER NOT NULL,
                    doc_id TEXT NOT NULL, source_version TEXT NOT NULL, payload TEXT NOT NULL,
                    PRIMARY KEY(knowledge_id,version,doc_id,source_version));
                CREATE TABLE IF NOT EXISTS source_change_events (
                    change_id TEXT PRIMARY KEY, created_at TEXT NOT NULL,
                    payload TEXT NOT NULL, payload_sha256 TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS knowledge_reads (
                    read_id TEXT PRIMARY KEY, knowledge_id TEXT NOT NULL, version INTEGER NOT NULL,
                    task_id TEXT NOT NULL, session_id TEXT NOT NULL, created_at TEXT NOT NULL,
                    payload TEXT NOT NULL, payload_sha256 TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS knowledge_usage (
                    usage_id TEXT PRIMARY KEY, read_id TEXT NOT NULL REFERENCES knowledge_reads(read_id),
                    created_at TEXT NOT NULL, payload TEXT NOT NULL, payload_sha256 TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS knowledge_dep_source ON knowledge_dependencies(doc_id,source_version);
            """)
            for table in ("knowledge_revisions", "knowledge_events", "knowledge_dependencies", "source_change_events", "knowledge_reads", "knowledge_usage"):
                for action in ("UPDATE", "DELETE"):
                    db.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_no_{action.lower()} BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'Knowledge history is immutable'); END")

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.db_path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def roles(self, actor_id):
        actor = self.policy["actors"].get(actor_id)
        if actor is None:
            raise PermissionError("Unknown trusted local principal")
        return set(actor.get("roles", []))

    def _require(self, actor_id, role):
        if role not in self.roles(actor_id):
            raise PermissionError(f"Principal lacks {role} role")

    def _can_read(self, card, actor_id):
        allowed_sources = self.policy["actors"][actor_id].get("doc_ids")
        if "reader" not in self.roles(actor_id) or actor_id not in card["reader_ids"]:
            return False
        if allowed_sources is None:
            return True
        # The entire returned card can contain original quotes, not just its
        # dependency list: inspect evidence, validation and origin snapshots too.
        # These are actual source permissions, never the current task's doc_ids;
        # illustrative dependencies may transfer across tasks but remain private.
        references, pending = set(), [card]
        while pending:
            value = pending.pop()
            if isinstance(value, list):
                pending.extend(value)
            elif isinstance(value, dict):
                for field in ("doc_id", "table_id"):
                    if isinstance(value.get(field), str):
                        references.add(value[field])
                for field in ("doc_ids", "allowed_doc_ids", "task_doc_ids"):
                    if isinstance(value.get(field), list):
                        references.update(item for item in value[field] if isinstance(item, str))
                pending.extend(value.values())
        return references.issubset(allowed_sources)

    @staticmethod
    def _decode(row):
        if row is None:
            raise ValueError("Knowledge record not found")
        payload = row["payload"]
        if "payload_sha256" in row.keys() and hashlib.sha256(payload.encode()).hexdigest() != row["payload_sha256"]:
            raise ValueError("Knowledge record integrity check failed")
        return json.loads(payload)

    def _normalize(self, payload, actor_id):
        if not isinstance(payload, dict) or set(payload) - PAYLOAD_FIELDS:
            raise ValueError("Only candidate content fields are accepted; identity/status/version are program managed")
        if payload.get("kind") not in KINDS:
            raise ValueError("Knowledge kind must be fact, method or correction")
        card = {"kind": payload["kind"], "title": _text(payload.get("title"), "title", maximum=300),
                "body": _text(payload.get("body"), "body"), "why_save": _text(payload.get("why_save"), "why_save"),
                "verification_plan": _text(payload.get("verification_plan"), "verification_plan"),
                "metric_scope": _text(payload.get("metric_scope", ""), "metric_scope", required=False),
                "is_synthetic": payload.get("is_synthetic", False)}
        if type(card["is_synthetic"]) is not bool:
            raise ValueError("is_synthetic must be a boolean")
        for name in ("exceptions", "steps", "origin_tasks", "origin_records"):
            card[name] = _strings(payload.get(name, []), name, maximum=30)
        readers = _strings(payload.get("reader_ids", self.policy.get("default_reader_ids", list(self.policy["actors"]))), "reader_ids")
        if not readers or any(identifier not in self.policy["actors"] for identifier in readers):
            raise ValueError("Reader identities must come from trusted policy")
        if actor_id not in readers:
            readers.append(actor_id)
        card["reader_ids"] = readers
        conditions = payload.get("conditions", {})
        if not isinstance(conditions, dict) or set(conditions) - CONDITION_FIELDS:
            raise ValueError("Unknown machine applicability condition")
        card["conditions"] = {name: _strings(conditions.get(name, []), name) for name in ("companies", "report_periods", "task_types", "metrics")}
        card["conditions"].update({name: _date(conditions.get(name)) for name in ("valid_from", "valid_to")})
        if card["conditions"]["valid_from"] and card["conditions"]["valid_to"] and card["conditions"]["valid_from"] > card["conditions"]["valid_to"]:
            raise ValueError("Applicability start must not follow end")
        for name, allowed in (("supporting_evidence", {"evidence_id", "doc_id", "source_version", "quote"}), ("dependencies", {"doc_id", "source_version", "evidence_ids", "dependency_kind"})):
            items = payload.get(name, [])
            if not isinstance(items, list) or len(items) > 30:
                raise ValueError(f"{name} must have at most 30 records")
            for item in items:
                required = {"doc_id", "source_version"} | ({"evidence_id"} if name == "supporting_evidence" else set())
                if not isinstance(item, dict) or set(item) - allowed or any(not isinstance(item.get(key), str) or not item[key] for key in required):
                    raise ValueError(f"Invalid {name} record")
                if "evidence_ids" in item:
                    _strings(item["evidence_ids"], "dependency evidence_ids")
                if item.get("dependency_kind", "required") not in {"factual", "required", "illustrative"}:
                    raise ValueError("Unknown source dependency kind")
            card[name] = deepcopy(items)
        if len({(item["doc_id"], item["source_version"]) for item in card["dependencies"]}) != len(card["dependencies"]):
            raise ValueError("Duplicate source dependency")
        fact = payload.get("fact", {})
        if not isinstance(fact, dict) or set(fact) - {"company", "report_period", "metric", "value", "unit"} or any(not isinstance(value, str) for value in fact.values()):
            raise ValueError("Invalid structured fact")
        card["fact"] = deepcopy(fact)
        return card

    @staticmethod
    def _insert_event(db, card, actor_id, action, reason, validation=None, before=None, extra=None):
        event = {"event_id": "kevent_" + uuid4().hex, "knowledge_id": card["knowledge_id"], "version": card["version"],
                 "actor_id": actor_id, "action": action, "reason": reason, "created_at": _now(),
                 "before": before, "after": card, "validation": validation, **(extra or {})}
        payload = _json(event)
        db.execute("INSERT INTO knowledge_events VALUES(?,?,?,?,?,?,?,?)", (event["event_id"], card["knowledge_id"], card["version"], actor_id, action, event["created_at"], payload, hashlib.sha256(payload.encode()).hexdigest()))
        return event

    @staticmethod
    def _insert_revision(db, card):
        payload = _json(card)
        db.execute("INSERT INTO knowledge_revisions VALUES(?,?,?,?,?,?)", (card["knowledge_id"], card["version"], card["status"], card["updated_at"], payload, hashlib.sha256(payload.encode()).hexdigest()))
        db.execute("UPDATE knowledge_cards SET current_version=?,current_status=? WHERE knowledge_id=?", (card["version"], card["status"], card["knowledge_id"]))
        for dep in card["dependencies"]:
            db.execute("INSERT INTO knowledge_dependencies VALUES(?,?,?,?,?)", (card["knowledge_id"], card["version"], dep["doc_id"], dep["source_version"], _json(dep)))

    def submit_draft(self, payload, actor_id, origin=None):
        self._require(actor_id, "submitter")
        card = self._normalize(payload, actor_id)
        timestamp = _now()
        card.update({"knowledge_id": "knowledge_" + uuid4().hex, "owner_id": actor_id, "status": "draft", "version": 1,
                     "created_at": timestamp, "updated_at": timestamp, "reviewer": None, "review_reason": None,
                     "reviewed_at": None, "origin": deepcopy(origin), "validation": None})
        with self._db() as db:
            db.execute("INSERT INTO knowledge_cards VALUES(?,?,?,?,?)", (card["knowledge_id"], 1, "draft", actor_id, timestamp))
            self._insert_revision(db, card)
            self._insert_event(db, card, actor_id, "submit_draft", card["why_save"])
        return {**card, "suggestions": self._suggestions(card, actor_id)}

    def get_card(self, knowledge_id, actor_id, version=None):
        self._require(actor_id, "reader")
        if version is not None and (type(version) is not int or version < 1):
            raise ValueError("Version must be a positive integer")
        with self._db() as db:
            current = db.execute("SELECT current_version FROM knowledge_cards WHERE knowledge_id=?", (knowledge_id,)).fetchone()
            if current is None:
                raise ValueError("Unknown knowledge ID")
            row = db.execute("SELECT payload,payload_sha256 FROM knowledge_revisions WHERE knowledge_id=? AND version=?", (knowledge_id, version or current[0])).fetchone()
            card = self._decode(row)
        if not self._can_read(card, actor_id):
            raise PermissionError("Knowledge is outside principal's reader ACL")
        card["effective_status"] = "superseded" if card["version"] < current[0] else card["status"]
        return card

    def list_cards(self, actor_id, statuses=None, limit=50):
        self._require(actor_id, "reader")
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError("limit must be 1..200")
        if statuses is not None and (not isinstance(statuses, list) or set(statuses) - STATUSES):
            raise ValueError("Invalid statuses")
        with self._db() as db:
            rows = db.execute("SELECT r.payload,r.payload_sha256 FROM knowledge_cards c JOIN knowledge_revisions r ON c.knowledge_id=r.knowledge_id AND c.current_version=r.version ORDER BY c.created_at DESC").fetchall()
        cards = [self._decode(row) for row in rows]
        return [card for card in cards if self._can_read(card, actor_id) and (statuses is None or card["status"] in statuses)][:limit]

    def review(self, knowledge_id, action, actor_id, reason, expected_version, changes=None, validation=None):
        self._require(actor_id, "reviewer")
        _text(reason, "review reason")
        if action not in {"approve", "modify", "reject", "maintain", "revoke"}:
            raise ValueError("Unknown review action")
        if type(expected_version) is not int or expected_version < 1:
            raise ValueError("expected_version must be a positive integer")
        before = self.get_card(knowledge_id, actor_id)
        if before["version"] != expected_version:
            raise ValueError("Concurrent revision: refresh before reviewing")
        if before["status"] == "revoked" and action not in {"reject", "revoke"}:
            raise ValueError("Revoked knowledge requires a fresh draft")
        if action == "maintain" and before["status"] not in {"published", "pending_review"}:
            raise ValueError("Maintain applies only to existing published/pending knowledge")
        if action == "modify" and not changes:
            raise ValueError("Modification needs concrete content changes")
        if changes and action not in {"modify", "approve"}:
            raise ValueError("Only modify/approve accepts content changes")
        content = {name: deepcopy(before[name]) for name in PAYLOAD_FIELDS}
        if changes:
            if not isinstance(changes, dict) or set(changes) - PAYLOAD_FIELDS:
                raise ValueError("Changes may only contain candidate content fields")
            content.update(changes)
        normalized = self._normalize(content, before["owner_id"])
        after = {**before, **normalized}
        after.pop("effective_status", None)
        if action in {"approve", "maintain"}:
            if any(dep["doc_id"].startswith("workflow:") for dep in before["dependencies"] + after["dependencies"]):
                if before["owner_id"] == actor_id:
                    raise PermissionError("Workflow authors cannot approve their own card")
                if not self._can_read(after, actor_id):
                    raise PermissionError("Workflow review exceeds the reviewer's source permissions")
            if before["status"] == "revoked":
                raise ValueError("Revoked knowledge requires a fresh draft")
            if not after["conditions"]["task_types"]:
                raise ValueError("Publication requires explicit applicable task types")
            verified = self.validator.validate_publication(after, validation)
            status = "published"
        else:
            verified = None
            status = "revoked" if action in {"reject", "revoke"} else ("pending_review" if before["status"] in {"published", "pending_review"} else "draft")
        after.update({"version": expected_version + 1, "status": status, "updated_at": _now(), "reviewer": actor_id,
                      "review_reason": reason, "reviewed_at": _now(), "validation": verified})
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT current_version FROM knowledge_cards WHERE knowledge_id=?", (knowledge_id,)).fetchone()
            if current[0] != expected_version:
                raise ValueError("Concurrent revision: refresh before reviewing")
            self._insert_revision(db, after)
            self._insert_event(db, after, actor_id, action, reason, verified, before)
        return after

    def _context(self, context):
        if not isinstance(context, dict) or set(context) - CONTEXT_FIELDS:
            raise ValueError("Unknown trusted task context field")
        result = {name: _strings(context.get(name, []), name) for name in ("companies", "report_periods", "task_types", "metrics", "doc_ids")}
        result["available_on"] = _date(context.get("available_on"))
        return result

    def _applicability(self, card, context):
        reasons = []
        if card["status"] != "published":
            reasons.append("status_" + card["status"])
        for name in ("companies", "report_periods", "task_types", "metrics"):
            constraints = card["conditions"][name]
            if constraints and (not context[name] or not set(constraints).intersection(context[name])):
                reasons.append(name + "_mismatch_or_missing")
        cutoff = context["available_on"] or datetime.now(timezone.utc).date().isoformat()
        if card["conditions"]["valid_from"] and cutoff < card["conditions"]["valid_from"]:
            reasons.append("before_valid_from")
        if card["conditions"]["valid_to"] and cutoff > card["conditions"]["valid_to"]:
            reasons.append("after_valid_to")
        for dep in card["dependencies"]:
            if not context["doc_ids"] or (dep.get("dependency_kind", "required") != "illustrative" and dep["doc_id"] not in context["doc_ids"]):
                reasons.append("source_outside_task_documents")
            try:
                source = self.validator.source(dep["doc_id"], dep["source_version"])
                published = _date(source.get("publication_date"))
                if context["available_on"] and (not published or published > cutoff):
                    reasons.append("source_unavailable_at_cutoff")
            except (ValueError, OSError):
                reasons.append("source_integrity_or_version_invalid")
        return {"applicable": not reasons, "reasons": list(dict.fromkeys(reasons)), "context": context}

    def eligibility(self, card, context, actor_id):
        """One trusted eligibility rule shared by storage and Agent tools.

        Reader ACLs are not the task's selected evidence scope. Illustrative
        examples can be outside that scope, but remain subject to source ACLs,
        integrity, time and reviewed applicability conditions.
        """
        self._require(actor_id, "reader")
        if not self._can_read(card, actor_id):
            return {"applicable": False, "reasons": ["reader_or_source_permission_denied"],
                    "disclose_card": False}
        return {**self._applicability(card, self._context(context)), "disclose_card": True}

    def search(self, query, context, actor_id, limit=5, kinds=None):
        self._require(actor_id, "reader")
        _text(query, "query", maximum=500)
        context = self._context(context)
        if type(limit) is not int or not 1 <= limit <= 20 or (kinds is not None and (not isinstance(kinds, list) or set(kinds) - KINDS)):
            raise ValueError("Invalid knowledge search limit/kinds")
        results, excluded = [], []
        # Eligibility precedes any ranking. No gold labels or conversation text.
        for card in self.list_cards(actor_id, limit=200):
            if kinds is not None and card["kind"] not in kinds:
                continue
            applicable = self.eligibility(card, context, actor_id)
            if not applicable["applicable"]:
                excluded.append({"knowledge_id": card["knowledge_id"], "version": card["version"], "reasons": applicable["reasons"]})
                continue
            text = (card["title"] + " " + card["body"] + " " + " ".join(card["steps"])).lower()
            terms = re.findall(r"[a-z0-9_]+|[\u4e00-\u9fff]", query.lower())
            score = sum(term in text for term in set(terms)) / max(1, len(set(terms)))
            if score:
                results.append({**card, "applicability": applicable, "score": score})
        results.sort(key=lambda card: (-card["score"], card["knowledge_id"]))
        return {"ok": True, "results": results[:limit], "excluded": excluded, "context": context,
                "notice": "Published knowledge is a scoped aid. Re-read current original evidence before factual conclusions; retrieval is not proof of correct reuse."}

    def _suggestions(self, card, actor_id):
        suggestions = []
        for other in self.list_cards(actor_id, limit=200):
            if other["knowledge_id"] == card["knowledge_id"] or other["status"] == "revoked":
                continue
            if other["kind"] == card["kind"] and other["conditions"] == card["conditions"]:
                same = re.sub(r"\s+", "", other["body"]) == re.sub(r"\s+", "", card["body"])
                if same or (card["kind"] == "fact" and other["fact"].get("metric") == card["fact"].get("metric")):
                    suggestions.append({"kind": "merge_candidate" if same else "conflict_candidate", "other_knowledge_id": other["knowledge_id"], "other_version": other["version"], "basis": {"candidate_evidence": card["supporting_evidence"], "other_evidence": other["supporting_evidence"]}, "automatic_resolution": False})
        return suggestions

    def report_issue(self, knowledge_id, actor_id, reason, task_id=None, expected_version=None):
        self._require(actor_id, "submitter")
        _text(reason, "issue reason")
        before = self.get_card(knowledge_id, actor_id)
        if expected_version is not None and expected_version != before["version"]:
            raise ValueError("Concurrent revision: refresh before reporting issue")
        after = {key: value for key, value in before.items() if key != "effective_status"}
        after.update({"version": before["version"] + 1, "updated_at": _now(), "status": "pending_review" if before["status"] in {"published", "pending_review"} else before["status"]})
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT current_version FROM knowledge_cards WHERE knowledge_id=?", (knowledge_id,)).fetchone()[0] != before["version"]:
                raise ValueError("Concurrent revision: refresh before reporting issue")
            self._insert_revision(db, after)
            event = self._insert_event(db, after, actor_id, "report_issue", reason, before=before, extra={"task_id": task_id})
        return {"ok": True, "card": after, "event": event}

    def notify_source_change(self, doc_id, old_version, new_doc_id, actor_id, reason, change_kind="fact_correction", *, workflow_new_version=None):
        self._require(actor_id, "reviewer")
        _text(reason, "source change reason")
        if change_kind not in {"fact_correction", "parse_correction", "method_update", "new_annual_report"}:
            raise ValueError("Unknown source change kind")
        permitted_sources = self.policy["actors"][actor_id].get("doc_ids")
        if permitted_sources is not None and (doc_id not in permitted_sources or new_doc_id not in permitted_sources):
            raise PermissionError("Source change is outside principal's source permissions")
        if doc_id.startswith("workflow:") or new_doc_id.startswith("workflow:"):
            registry = self.validator.workflow_sources
            if (registry is None or doc_id != new_doc_id or not workflow_new_version
                    or workflow_new_version == old_version or change_kind == "new_annual_report"):
                raise ValueError("A workflow update requires two registered versions of the same guide")
            old = registry.source(doc_id, old_version, historical=True)
            new = registry.source(new_doc_id, workflow_new_version)
            new_version = new["source_version"]
        else:
            old = self.validator.source(doc_id, old_version)
            new = self.validator.catalog.list_documents([new_doc_id])[0]
            self.validator.source(new_doc_id, new["sha256"])
            if change_kind == "fact_correction" and (old["company"] != new["company"] or str(old["report_period"]) != str(new["report_period"])):
                raise ValueError("A new year is not a correction to an old-year fact")
            new_version = new["sha256"]
        affected, unaffected = [], []
        change = {"change_id": "source_change_" + uuid4().hex, "created_at": _now(), "doc_id": doc_id,
                  "old_version": old_version, "new_doc_id": new_doc_id, "new_version": new_version,
                  "actor_id": actor_id, "reason": reason, "change_kind": change_kind,
                  "is_synthetic": bool(old.get("is_synthetic") or new.get("is_synthetic")), "affected": affected,
                  "unaffected": unaffected}
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if change_kind != "new_annual_report":
                rows = db.execute("SELECT DISTINCT r.payload,r.payload_sha256 FROM knowledge_dependencies d JOIN knowledge_cards c ON d.knowledge_id=c.knowledge_id AND d.version=c.current_version JOIN knowledge_revisions r ON c.knowledge_id=r.knowledge_id AND c.current_version=r.version WHERE d.doc_id=? AND d.source_version=?", (doc_id, old_version)).fetchall()
                for row in rows:
                    before = self._decode(row)
                    if before["status"] != "published":
                        continue
                    if change_kind == "fact_correction" and all(dep.get("dependency_kind", "required") == "illustrative" for dep in before["dependencies"] if dep["doc_id"] == doc_id and dep["source_version"] == old_version):
                        unaffected.append({"knowledge_id": before["knowledge_id"], "version": before["version"],
                                           "reason": "illustrative_dependency_does_not_bind_corrected_fact"})
                        continue
                    after = {**before, "version": before["version"] + 1, "status": "pending_review", "updated_at": _now()}
                    self._insert_revision(db, after)
                    self._insert_event(db, after, actor_id, "source_dependency_changed", reason, before=before, extra={"change_id": change["change_id"], "change_kind": change_kind, "new_doc_id": new_doc_id})
                    affected.append({"knowledge_id": after["knowledge_id"], "before_version": before["version"], "after_version": after["version"]})
            payload = _json(change)
            db.execute("INSERT INTO source_change_events VALUES(?,?,?,?)", (change["change_id"], change["created_at"], payload, hashlib.sha256(payload.encode()).hexdigest()))
        return {"ok": True, **change}

    def history(self, knowledge_id, actor_id):
        latest = self.get_card(knowledge_id, actor_id)
        with self._db() as db:
            revisions = [self._decode(row) for row in db.execute("SELECT payload,payload_sha256 FROM knowledge_revisions WHERE knowledge_id=? ORDER BY version", (knowledge_id,))]
            events = [self._decode(row) for row in db.execute("SELECT payload,payload_sha256 FROM knowledge_events WHERE knowledge_id=? ORDER BY created_at,event_id", (knowledge_id,))]
            dependencies = [{"version": row["version"], **self._decode(row)} for row in db.execute("SELECT version,payload FROM knowledge_dependencies WHERE knowledge_id=? ORDER BY version", (knowledge_id,))]
            reads = [self._decode(row) for row in db.execute("SELECT payload,payload_sha256 FROM knowledge_reads WHERE knowledge_id=? ORDER BY created_at", (knowledge_id,))]
            usage = [self._decode(row) for row in db.execute("SELECT u.payload,u.payload_sha256 FROM knowledge_usage u JOIN knowledge_reads r ON u.read_id=r.read_id WHERE r.knowledge_id=? ORDER BY u.created_at", (knowledge_id,))]
        # Previous revisions can have different ACLs; never expose restricted old content.
        revisions = [card for card in revisions if self._can_read(card, actor_id)]
        for card in revisions:
            card["effective_status"] = "superseded" if card["version"] < latest["version"] else card["status"]
        events = [event for event in events if self._can_read(event["after"], actor_id) and (event.get("before") is None or self._can_read(event["before"], actor_id))]
        visible_versions = {card["version"] for card in revisions}
        reads = [item for item in reads if item["version"] in visible_versions]
        visible_read_ids = {item["read_id"] for item in reads}
        return {"knowledge_id": knowledge_id, "current": latest, "revisions": revisions, "events": events,
                "dependencies": [item for item in dependencies if item["version"] in visible_versions], "reads": reads, "usage": [item for item in usage if item["read_id"] in visible_read_ids],
                "suggestions": self._suggestions(latest, actor_id)}

    def record_read(self, knowledge_id, version, actor_id, task_id, session_id, context, event_id=None):
        card = self.get_card(knowledge_id, actor_id)
        context = self._context(context)
        applicable = self._applicability(card, context)
        if card["version"] != version or not applicable["applicable"]:
            raise ValueError("Only current, published, applicable knowledge may be recorded as formal read")
        row = {"read_id": "kread_" + uuid4().hex, "knowledge_id": knowledge_id, "version": version,
               "actor_id": actor_id, "task_id": _text(task_id, "task_id"), "session_id": _text(session_id, "session_id"),
               "context": context, "applicability": applicable, "event_id": event_id, "created_at": _now(), "reuse_confirmed": False}
        payload = _json(row)
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            latest = db.execute("SELECT current_version,current_status FROM knowledge_cards WHERE knowledge_id=?", (knowledge_id,)).fetchone()
            if latest[0] != version or latest[1] != "published":
                raise ValueError("Knowledge changed before formal read could be recorded")
            db.execute("INSERT INTO knowledge_reads VALUES(?,?,?,?,?,?,?,?)", (row["read_id"], knowledge_id, version, task_id, session_id, row["created_at"], payload, hashlib.sha256(payload.encode()).hexdigest()))
        return row

    def record_usage(self, read_id, actor_id, outcome, checks, tool_event_ids=None, reason=None):
        self._require(actor_id, "reader")
        if outcome not in {"used_verified", "rejected_inapplicable", "needs_review", "not_used"}:
            raise ValueError("Unknown reuse assessment outcome")
        if not isinstance(checks, (dict, list)):
            raise ValueError("Reuse checks must be concrete program observations")
        with self._db() as db:
            read = self._decode(db.execute("SELECT payload,payload_sha256 FROM knowledge_reads WHERE read_id=?", (read_id,)).fetchone())
        if read["actor_id"] != actor_id:
            raise PermissionError("Reuse can only be recorded by original trusted task principal")
        self.get_card(read["knowledge_id"], actor_id, version=read["version"])
        event_ids = list(dict.fromkeys(tool_event_ids or []))
        if any(type(identifier) is not int or identifier < 1 for identifier in event_ids):
            raise ValueError("Tool event IDs must be positive audit integers")
        observations = []
        path = self.audit_db_path
        if event_ids:
            if not path.exists():
                raise ValueError("Actual task audit database missing")
            with readonly_db(path) as db:
                db.row_factory = sqlite3.Row
                for identifier in event_ids:
                    event = db.execute("SELECT * FROM events WHERE event_id=?", (identifier,)).fetchone()
                    if event is None or event["task_id"] != read["task_id"] or event["session_id"] != read["session_id"] or event["created_at"] < read["created_at"]:
                        raise ValueError("Reuse requires subsequent actual tool events from same task/session")
                    result = json.loads(event["result"]) if event["result"] else None
                    observations.append({"event_id": identifier, "name": event["name"], "result": result, "created_at": event["created_at"]})
        read_names = {"read_evidence", "read_document_fragment", "read_original_document", "read_evidence_context", "read_source_page"}
        evidence_rechecked = any(event["name"] in read_names and isinstance(event["result"], dict) and event["result"].get("ok") for event in observations)
        if outcome == "used_verified" and not evidence_rechecked:
            raise ValueError("Retrieval or model claims alone cannot prove reuse; actual subsequent original evidence read required")
        recomputed = None
        if outcome == "used_verified":
            from enterprise_agent.knowledge_usage import classify_knowledge_use
            with readonly_db(path) as db:
                run = db.execute("SELECT mode FROM runs WHERE task_id=? AND session_id=?", (read["task_id"], read["session_id"])).fetchone()
            if run is None:
                raise ValueError("Reuse requires saved actual task/session")
            card = self.get_card(read["knowledge_id"], actor_id, version=read["version"])
            observed = [{**item, "result": item["result"] if isinstance(item["result"], dict) else {}} for item in observations]
            recomputed = classify_knowledge_use(card, observed, read.get("event_id") or 0, run[0])
            if recomputed["outcome"] != "used_verified":
                raise ValueError("Actual subsequent checks do not confirm scoped fact reuse")
        row = {"usage_id": "kusage_" + uuid4().hex, "read_id": read_id, "knowledge_id": read["knowledge_id"], "version": read["version"],
               "actor_id": actor_id, "task_id": read["task_id"], "session_id": read["session_id"], "created_at": _now(), "outcome": outcome,
               "checks": checks, "tool_event_ids": event_ids, "actual_tool_observations": observations, "evidence_rechecked": evidence_rechecked,
               "reuse_confirmed": outcome == "used_verified", "reason": reason,
               "independent_usage_recheck": recomputed,
               "boundary": "Program-observed check alignment, not model self-description; unconstrained semantic method use remains needs_review."}
        payload = _json(row)
        with self._db() as db:
            db.execute("INSERT INTO knowledge_usage VALUES(?,?,?,?,?)", (row["usage_id"], read_id, row["created_at"], payload, hashlib.sha256(payload.encode()).hexdigest()))
        return row

    def import_verification(self, record_id, actor_id, overrides=None):
        record = read_saved_candidate(self.root, record_id, runtime_dir=self.origin_runtime_dir)
        if not record_id.startswith("verification_"):
            raise ValueError("Expected verification candidate")
        evidence = [{key: item[key] for key in ("evidence_id", "doc_id", "source_version") if key in item} for item in record.get("evidence", [])]
        for item, original in zip(evidence, record.get("evidence", [])):
            if "source_version" not in item:
                item["source_version"] = original.get("sha256")
        deps = list({(item["doc_id"], item["source_version"]): {"doc_id": item["doc_id"], "source_version": item["source_version"]} for item in evidence}.values())
        kind = "fact" if record.get("status") == "supported" else "correction"
        claim = record.get("claim", {})
        company = claim.get("company") or record.get("company")
        period = claim.get("report_period") or record.get("value_period") or record.get("report_period")
        metric = claim.get("row_label")
        payload = {"kind": kind, "title": record.get("statement", "核验候选")[:300], "body": record.get("statement", "待确认核验说法"),
                   "why_save": record.get("suggestion") or "保留实际核验依据，审核后用于类似任务。",
                   "conditions": {"companies": [company] if company else [], "report_periods": [str(period)] if period else [], "task_types": ["knowledge_verification"], "metrics": [metric] if metric else []},
                   "exceptions": record.get("pending_questions") or ["原文未覆盖的口径与解释不作为已确认事实。"],
                   "steps": ["读取支持证据原文并核对公司、报告期、指标口径及单位。"], "verification_plan": record.get("judgment_boundary") or "再次核对来源与具体证据；需人工确认口径。",
                   "origin_tasks": [record["task_id"]], "origin_records": [record_id], "supporting_evidence": evidence,
                   "dependencies": deps, "is_synthetic": any(item.get("is_synthetic") for item in record.get("evidence", []))}
        if kind == "fact" and claim:
            payload["fact"] = {key: str(value) for key, value in {"company": company, "report_period": period, "metric": metric, "value": claim.get("value"), "unit": claim.get("unit")}.items() if value is not None}
            payload["metric_scope"] = "；".join(claim.get("required_context", []))
        if overrides:
            payload.update(overrides)
        return self.submit_draft(payload, actor_id, origin={"kind": "verification_candidate", "record_id": record_id, "old_status": record.get("status"), "import_is_not_approval": True})

    def import_feedback(self, candidate_id, actor_id, overrides=None):
        record = read_saved_candidate(self.root, candidate_id, runtime_dir=self.origin_runtime_dir)
        if not candidate_id.startswith("feedback_"):
            raise ValueError("Expected quality feedback candidate")
        evidence = []
        for basis in record["basis"]:
            if all(basis.get(key) for key in ("evidence_id", "doc_id", "source_version")):
                evidence.append({key: basis[key] for key in ("evidence_id", "doc_id", "source_version")})
        dependencies = list({(item["doc_id"], item["source_version"]): {"doc_id": item["doc_id"], "source_version": item["source_version"]} for item in evidence}.values())
        payload = {"kind": "method" if record["kind"] == "reusable_method" else "correction", "title": record["method"][:300], "body": record["method"],
                   "why_save": "复用质量核验得到的检查方法；发布仍需重新核对依据及适用条件。", "conditions": {"task_types": ["knowledge_verification"]},
                   "exceptions": record.get("limitations") or ["不能据此替代当前任务的原文核验。"], "steps": record["conditions"],
                   "verification_plan": "重新读取原文核对方法可执行性，人工确认适用范围。", "origin_records": [candidate_id],
                   "supporting_evidence": evidence, "dependencies": dependencies,
                   "is_synthetic": any(self.validator.catalog._documents.get(item["doc_id"], {}).get("is_synthetic") for item in evidence)}
        if overrides:
            payload.update(overrides)
        return self.submit_draft(payload, actor_id, origin={"kind": "quality_feedback_candidate", "record_id": candidate_id, "import_is_not_approval": True})
