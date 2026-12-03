"""Trusted, idempotent intake of source-bound workflow proposals as drafts only.

No model, evaluator, publication, or source-registration writes. The currently
unsupported workflow publication validator remains a deliberate blocking gate.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from types import SimpleNamespace
from uuid import uuid4

from enterprise_agent import workflow_factored_ui as archive
from enterprise_agent.knowledge_store import DEFAULT_POLICY, PAYLOAD_FIELDS, KnowledgeStore, _now
from enterprise_agent.knowledge_validation import readonly_db

ARCHIVE_SHA256 = "160ed6dde5a2ac83c2dfc5486650d90dc51854cb913497051dfbc8be92f7c14b"
INTAKE_VERSION = "workflow-draft-intake-v1"
PUBLICATION_BLOCKERS = (
    "workflow_source_not_supported_by_publication_validator",
    "semantic_and_transfer_validation_pending",
)


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                      separators=(",", ":"))


def _digest(value):
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _authorize(root, actor_id, readable_ids, *, submitting):
    if not isinstance(readable_ids, (list, tuple, set, frozenset)) or not readable_ids:
        raise PermissionError("workflow_explicit_source_permission_required")
    if any(not isinstance(item, str) for item in readable_ids):
        raise PermissionError("workflow_invalid_source_permission")
    allowed = frozenset(readable_ids)
    if not allowed.issubset(archive.reference.SOURCES):
        raise PermissionError("workflow_source_permission_expansion_denied")
    policy_path = Path("config/knowledge_policy.json")
    policy = (archive._read_json(root, policy_path) if (Path(root) / policy_path).exists()
              else deepcopy(DEFAULT_POLICY))
    if not isinstance(policy, dict) or not isinstance(policy.get("actors"), dict):
        raise PermissionError("workflow_invalid_trusted_policy")
    actor = policy["actors"].get(actor_id)
    needed = {"reader", "submitter"} if submitting else {"reader"}
    if not isinstance(actor, dict) or not needed.issubset(actor.get("roles", [])):
        raise PermissionError("workflow_actor_permission_denied")
    return policy, allowed


def _source_permission(policy, actor_id, source_id, allowed):
    if source_id not in allowed:
        raise PermissionError("workflow_source_permission_denied")
    doc_ids = policy["actors"][actor_id].get("doc_ids")
    if doc_ids is not None and (not isinstance(doc_ids, list)
                                or "workflow:" + source_id not in doc_ids):
        raise PermissionError("workflow_policy_source_permission_denied")


def _load_candidate(root, slot_id, policy, actor_id, allowed):
    match = re.fullmatch(r"r1-(t\d{6})-(?:CRITIQUE|DIRECT)-s2-r[12]-(?:DRAFT|BLIND)",
                         slot_id) if isinstance(slot_id, str) else None
    if match is None:
        raise ValueError("workflow_invalid_slot")
    source_id = match[1]
    _source_permission(policy, actor_id, source_id, allowed)
    # Fixed path, never the reviewed/evaluator fallback; validate the exact bytes
    # corresponding to the parsed snapshot, not a second unrelated file version.
    value = archive._read_json(root, archive.PUBLIC)
    raw = (Path(root) / archive.PUBLIC).read_bytes()
    if (hashlib.sha256(raw).hexdigest() != ARCHIVE_SHA256
            or value != json.loads(raw.decode("utf-8"))):
        raise ValueError("workflow_archive_integrity_failed")
    archive._validate(value)
    if value["semantic_review"]:
        raise ValueError("workflow_evaluator_content_not_allowed")
    row = next((item for item in value["records"] if item["slot_id"] == slot_id), None)
    if row is None or row["source_id"] != source_id:
        raise ValueError("workflow_unknown_slot")
    if row["draft"] is None:
        raise ValueError("workflow_final_candidate_not_generated")
    try:
        catalog = archive._catalog(root, [source_id])
        archive._verify_visible(row, catalog)
        metadata = catalog.metadata(source_id)
    except (ValueError, KeyError, OSError) as exc:
        raise ValueError("workflow_source_verification_failed") from exc
    return row, metadata


def _prepare(root, slot_id, actor_id, readable_ids, *, submitting=True):
    policy, allowed = _authorize(root, actor_id, readable_ids, submitting=submitting)
    row, source = _load_candidate(root, slot_id, policy, actor_id, allowed)
    draft = row["draft"]
    doc_id = "workflow:" + row["source_id"]
    clauses = [draft["object"]]
    body = ["Unpublished workflow candidate", "Object: " + draft["object"]["text"]]
    exceptions = []
    for number, rule in enumerate(draft["rules"], 1):
        condition = rule["condition"]
        body.extend([f"Rule {number}", "Condition: " + (condition["text"] if condition
                     else "Not specified; unconditional applicability is not established."),
                     "Action: " + rule["action"]["text"]])
        clauses.extend([rule["action"], *rule["exceptions"]])
        if condition is not None:
            clauses.append(condition)
        for item in rule["exceptions"]:
            body.append("Exception: " + item["text"])
            exceptions.append(f"Rule {number}: " + item["text"])
    evidence = {}
    for clause in clauses:
        for quote in clause["evidence"]:
            identifier = "workflow-evidence:" + _digest(quote)
            evidence[identifier] = {"evidence_id": identifier, "doc_id": doc_id,
                "source_version": source["source_version"], "quote": quote["quote"]}
    if not evidence or len(evidence) > 30:
        raise ValueError("workflow_supporting_evidence_limit")
    payload = {"kind": "method", "title": "Workflow proposal " + slot_id,
        "body": "\n".join(body), "why_save": "Preserve a source-bound workflow proposal for later review; no effectiveness or approval claim.",
        "verification_plan": "Recheck source semantics, unresolved statements and task applicability before any trusted publication. This intake cannot publish workflow sources.",
        "conditions": {"task_types": ["workflow_rule_verification"]},
        "exceptions": exceptions, "steps": deepcopy(draft["method_steps"]),
        "origin_tasks": [], "origin_records": [], "reader_ids": [actor_id],
        "supporting_evidence": list(evidence.values()),
        "dependencies": [{"doc_id": doc_id, "source_version": source["source_version"],
                          "dependency_kind": "required", "evidence_ids": list(evidence)}],
        "is_synthetic": False}
    # Normalize before opening/creating the destination; rejection must not
    # leave a database or silently truncate a condition or quoted source.
    normalized = KnowledgeStore._normalize(SimpleNamespace(policy=policy), payload, actor_id)
    candidate_hash = _digest(draft)
    scope_hash = _digest({"conditions": normalized["conditions"], "reader_ids": [actor_id],
                          "dependencies": normalized["dependencies"]})
    import_key = _digest({"intake_version": INTAKE_VERSION, "owner": actor_id,
                          "candidate_sha256": candidate_hash, "scope_sha256": scope_hash})
    origin = {"kind": "source_bound_workflow_intake", "intake_version": INTAKE_VERSION,
        "import_key": import_key, "slot_id": slot_id, "archive_relative_path": archive.PUBLIC.as_posix(),
        "archive_sha256": ARCHIVE_SHA256, "candidate_sha256": candidate_hash,
        "scope_sha256": scope_hash, "workflow_draft": deepcopy(draft),
        "source_bindings": [{"doc_id": doc_id, **source}],
        "formation_task": {"kind": "candidate_formation_not_agent_run", "slot_id": slot_id,
            "request_id": row["final_request_id"], "seed_id": row["seed_id"],
            "group": row["group"], "repeat": row["repeat"]},
        "publication_blockers": list(PUBLICATION_BLOCKERS), "publication_authorized": False,
        "semantic_status": "pending", "applicability": "not_evaluated", "task_effect": "not_evaluated"}
    return policy, normalized, origin


def _database_path(root, db_path):
    path = Path(db_path) if db_path is not None else Path(root) / "runtime/knowledge.sqlite3"
    path = path.absolute()
    if any(p.is_symlink() or getattr(p, "is_junction", lambda: False)()
           for p in (path, *path.parents)):
        raise ValueError("workflow_linked_database_denied")
    return path


def _mapping_table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS workflow_draft_imports (
        import_key TEXT PRIMARY KEY,
        knowledge_id TEXT NOT NULL UNIQUE REFERENCES knowledge_cards(knowledge_id),
        owner_id TEXT NOT NULL, slot_id TEXT NOT NULL,
        candidate_sha256 TEXT NOT NULL, scope_sha256 TEXT NOT NULL,
        archive_sha256 TEXT NOT NULL, created_at TEXT NOT NULL)""")
    for operation in ("UPDATE", "DELETE"):
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS workflow_imports_no_{operation.lower()}
            BEFORE {operation} ON workflow_draft_imports BEGIN
            SELECT RAISE(ABORT,'Workflow import identity is immutable'); END""")


def _stored_card(db, mapping, payload, origin, actor_id):
    row = db.execute("""SELECT r.payload,r.payload_sha256 FROM knowledge_cards c
        JOIN knowledge_revisions r ON r.knowledge_id=c.knowledge_id
        AND r.version=c.current_version WHERE c.knowledge_id=?
        AND c.current_version=1 AND c.current_status='draft'""",
        (mapping["knowledge_id"],)).fetchone()
    if row is None:
        raise ValueError("workflow_import_is_not_original_unpublished_draft")
    card = KnowledgeStore._decode(row)
    expected = {"import_key": origin["import_key"], "owner_id": actor_id,
        "slot_id": origin["slot_id"], "candidate_sha256": origin["candidate_sha256"],
        "scope_sha256": origin["scope_sha256"], "archive_sha256": ARCHIVE_SHA256}
    if (any(mapping[key] != value for key, value in expected.items())
            or card["knowledge_id"] != mapping["knowledge_id"] or card["owner_id"] != actor_id
            or card["status"] != "draft" or card["version"] != 1
            or card["reader_ids"] != [actor_id] or card["origin"] != origin
            or any(card[field] != payload[field] for field in PAYLOAD_FIELDS)
            or any(card[field] is not None for field in ("reviewer", "review_reason", "reviewed_at", "validation"))):
        raise ValueError("workflow_import_content_integrity_failed")
    return card


def _result(card, *, saved):
    return {"status": "draft", "saved": saved, "knowledge_id": card["knowledge_id"],
            "version": card["version"], "card": card,
            "publication_blockers": list(PUBLICATION_BLOCKERS)}


def import_workflow_draft(root, slot_id, *, actor_id, readable_ids, db_path=None):
    """Trusted caller only: atomically save one owner-scoped unpublished draft.

    Repeated imports still recheck current permissions, archive bytes and sources.
    No reviewer action is available and a formation slot is never an Agent run.
    """
    policy, payload, origin = _prepare(root, slot_id, actor_id, readable_ids)
    path = _database_path(root, db_path)
    store = KnowledgeStore(root, db_path=path, policy=policy)
    with store._db() as db:
        db.execute("BEGIN IMMEDIATE")
        _mapping_table(db)
        mapping = db.execute("SELECT * FROM workflow_draft_imports WHERE import_key=?",
                             (origin["import_key"],)).fetchone()
        if mapping is not None:
            return _result(_stored_card(db, mapping, payload, origin, actor_id), saved=False)
        timestamp = _now()
        card = {**payload, "knowledge_id": "knowledge_" + uuid4().hex,
            "owner_id": actor_id, "status": "draft", "version": 1,
            "created_at": timestamp, "updated_at": timestamp, "reviewer": None,
            "review_reason": None, "reviewed_at": None, "origin": origin, "validation": None}
        db.execute("INSERT INTO knowledge_cards VALUES(?,?,?,?,?)",
                   (card["knowledge_id"], 1, "draft", actor_id, timestamp))
        store._insert_revision(db, card)
        store._insert_event(db, card, actor_id, "workflow_draft_import", card["why_save"])
        db.execute("INSERT INTO workflow_draft_imports VALUES(?,?,?,?,?,?,?,?)",
                   (origin["import_key"], card["knowledge_id"], actor_id, slot_id,
                    origin["candidate_sha256"], origin["scope_sha256"], ARCHIVE_SHA256, timestamp))
    return _result(card, saved=True)


def read_import(root, knowledge_id, *, actor_id, readable_ids, db_path=None):
    """Read only after owner/current source access and candidate hashes recheck."""
    _authorize(root, actor_id, readable_ids, submitting=False)
    if not isinstance(knowledge_id, str) or re.fullmatch(r"knowledge_[0-9a-f]{32}", knowledge_id) is None:
        raise ValueError("workflow_invalid_knowledge_id")
    path = _database_path(root, db_path)
    if not path.is_file():
        raise ValueError("workflow_import_unavailable")
    try:
        with readonly_db(path) as db:
            db.row_factory = sqlite3.Row
            mapping = db.execute("SELECT * FROM workflow_draft_imports WHERE knowledge_id=? AND owner_id=?",
                                 (knowledge_id, actor_id)).fetchone()
            if mapping is None:
                raise PermissionError("workflow_import_unavailable")
            _, payload, origin = _prepare(root, mapping["slot_id"], actor_id, readable_ids,
                                          submitting=False)
            card = _stored_card(db, mapping, payload, origin, actor_id)
    except sqlite3.OperationalError as exc:
        raise ValueError("workflow_import_unavailable") from exc
    return _result(card, saved=False)
