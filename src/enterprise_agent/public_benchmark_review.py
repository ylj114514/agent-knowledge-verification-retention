"""Explicit local human action for a public-source candidate, never an Agent tool."""
from __future__ import annotations

import copy
import json
from pathlib import Path

from enterprise_agent.knowledge_store import KnowledgeStore
from enterprise_agent.knowledge_validation import KnowledgeValidator
from enterprise_agent.public_benchmark_data import PublicBenchmarkCatalog
from enterprise_agent.research_experiment import snapshot_database, write_new


def approve_public_method(root, *, reviewer_display, reason, human_confirmed, authorization_basis):
    if human_confirmed is not True or len(reason.strip()) < 10 or not reviewer_display.strip():
        raise ValueError("Actual reviewer confirmation, name/role and concrete reason required")
    if not authorization_basis.strip():
        raise ValueError("Actual user action provenance required")
    root = Path(root)
    directory = root / "artifacts/public_benchmark/pb-v1/training"
    if (directory / "review.public.json").exists():
        raise FileExistsError("Prior review must be preserved; use a new experiment version")
    prepared = json.loads((directory / "draft.public.json").read_text(encoding="utf-8"))
    runtime = root / "runtime/public_benchmark/pb-v1/training"
    store = KnowledgeStore(root, db_path=runtime / "knowledge.sqlite3", origin_runtime_dir=runtime)
    store.validator = KnowledgeValidator(root, origin_runtime_dir=runtime,
                                        public_catalog=PublicBenchmarkCatalog(root, "pb-v1"))
    card = store.get_card(prepared["draft"]["knowledge_id"], "local_reviewer")
    validation = copy.deepcopy(prepared["prepared_validation"])
    validation["semantic_review"]["rationale"] = reason
    validation["note"] = "Actual local human approval; independent semantic adoption assessment is separate."
    approved = store.review(card["knowledge_id"], "approve", "local_reviewer", reason,
                            card["version"], validation=validation)
    contracts = json.loads((directory / "contracts.json").read_text(encoding="utf-8"))
    template = next(iter(contracts.values()))
    template["knowledge_version"] = approved["version"]
    # Approval of a method is not independent review of each subsequent adoption.
    write_new(directory / "contracts-reviewed-v1.json",
              {f"{approved['knowledge_id']}:{approved['version']}": template})
    snapshot = directory / "knowledge-freeze.sqlite3"
    copied = snapshot_database(store.db_path, snapshot)
    receipt = {"status": approved["status"], "knowledge_id": approved["knowledge_id"],
        "version": approved["version"], "reviewer_display": reviewer_display,
        "program_actor_id": "local_reviewer", "reason": reason,
        "authorization_basis": authorization_basis, "human_review": "actual_user_action_recorded",
        "independent_semantic_review": "not_completed", "snapshot": copied,
        "history": store.history(approved["knowledge_id"], "local_reviewer"),
        "boundary": "Local course review; no enterprise authentication or independent expert signature claimed"}
    write_new(directory / "review.public.json", receipt)
    return receipt
