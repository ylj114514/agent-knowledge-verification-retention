"""Prepare a real-source method draft. Never auto-approve or read answer labels."""
import argparse
import json
from pathlib import Path

from enterprise_agent.config import PROJECT_ROOT
from enterprise_agent.knowledge_store import KnowledgeStore
from enterprise_agent.knowledge_validation import KnowledgeValidator
from enterprise_agent.public_benchmark_data import PublicBenchmarkCatalog
from enterprise_agent.research_experiment import write_new


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=PROJECT_ROOT)
    parser.add_argument("--version", default="pb-v1")
    args = parser.parse_args()
    root = args.root
    out = root / "artifacts/public_benchmark" / args.version / "training"
    out.mkdir(parents=True, exist_ok=False)
    runtime = root / "runtime/public_benchmark" / args.version / "training"
    catalog = PublicBenchmarkCatalog(root, args.version)
    task = catalog.tasks("train")[0]
    table = catalog.table(task["table_id"])
    evidence_id = f"tabfact:{table['table_id']}:{table['original_csv_sha256'][:16]}:r0"
    quote = " # ".join(table["headers"])
    evidence = {"evidence_id": evidence_id, "doc_id": table["table_id"],
                "source_version": table["source_version"], "quote": quote}
    payload = {"kind": "method", "title": "Table verification: bind headers and examine all matching rows",
        "body": "Read the current original table with its headers. Map claim conditions to exact columns, "
                "then examine all rows matching those conditions. A highly ranked row is not proof. "
                "For numeric/count claims use a named source-bound table operation. "
                "Verify each conjunct separately; unclear entity/date mapping requires review.",
        "why_save": "The public training table contains repeated dates and multiple set columns; "
                    "row-only snippets can select the wrong date or set. These checking steps transfer "
                    "without transferring a training answer.",
        "verification_plan": "Read the current source, observe source-bound headers and row predicates; "
                             "check official binary outcomes separately. Independent semantic adoption review remains required.",
        "conditions": {"task_types": ["tabfact_verification"]},
        "exceptions": ["Do not infer an alias or time relation that the table does not establish.",
                       "No application to enterprise financial PDFs without a separate reviewed scope.",
                       "Empty results or ambiguous column meaning require more evidence or review."],
        "steps": ["Read the current complete original table and exact column headers.",
                  "Bind the claim's conditions to exact column headers; inspect all matching rows with table_operation filter.",
                  "Use source-bound count/sum/min/max/compare only if the claim requires it.",
                  "Check every conjunct; cite current evidence and retain uncertainty when meaning is ambiguous."],
        "origin_tasks": [], "origin_records": [], "supporting_evidence": [evidence],
        "dependencies": [{"doc_id": table["table_id"], "source_version": table["source_version"],
                          "evidence_ids": [evidence_id], "dependency_kind": "illustrative"}],
        "is_synthetic": False}
    store = KnowledgeStore(root, db_path=runtime / "knowledge.sqlite3", origin_runtime_dir=runtime)
    store.validator = KnowledgeValidator(root, origin_runtime_dir=runtime, public_catalog=catalog)
    card = store.submit_draft(payload, "local_student")
    checked = store.validator.evidence(evidence)
    validation = {"source_checks": [{"evidence_id": evidence_id, "quote": quote,
                                    "assessment": "Exact original column header, checked against original CSV hash."}],
        "semantic_review": {"decision": "supports", "rationale": "REQUIRES ACTUAL REVIEWER DECISION BEFORE PUBLICATION"},
        "review_mode": "human_review", "note": "Prepared review request only, not an approval."}
    contract = {"schema_version": "knowledge-delivery-v3", "contract_id": "table-source-header-filter-pb-v1",
        "knowledge_id": card["knowledge_id"], "knowledge_version": card["version"],
        "review": {"status": "reviewed", "mode": "developer_check",
                   "reason": "Observable source/hash/header/filter contract checked in engineering tests; not independent semantic review."},
        "steps": [{"step_id": "original", "kind": "read_original_table", "requires_full_table": True},
                  {"step_id": "headers", "kind": "bind_headers", "after": ["original"], "require_filter": True},
                  {"step_id": "rows", "kind": "select_rows", "after": ["headers"], "require_filter": True}],
        "semantic_review_required": True}
    write_new(out / "draft.public.json", {"draft": card, "source_public_task": task,
        "actual_source_check": checked, "prepared_validation": validation,
        "review_status": "pending_actual_human", "reviewer": None,
        "generation": {"method": "developer_source_inspection", "model_calls": 0,
                       "labels_read": False}, "knowledge_database": str(store.db_path)})
    write_new(out / "contracts.json", {f"{card['knowledge_id']}:{card['version']}": contract})
    print(json.dumps({"knowledge_id": card["knowledge_id"], "version": card["version"],
                      "status": card["status"], "source_quote_matches": quote in checked["raw_text"]}))


if __name__ == "__main__":
    main()
