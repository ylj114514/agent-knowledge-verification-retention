"""Read approved history on a disposable copy and verify the two classroom eligibility examples."""
import json
import shutil
import tempfile
from pathlib import Path

from enterprise_agent.knowledge_store import KnowledgeStore
from enterprise_agent.paper_reproduction_model import file_hash, write_new
from enterprise_agent.workflow_knowledge_sources import WorkflowKnowledgeSources
from prepare_workflow_method_review import ROOT, RUNTIME, OUT


def main():
    approval = json.loads((OUT/"approval.public.json").read_text(encoding="utf-8"))
    db = RUNTIME/"knowledge.sqlite3"
    if file_hash(db)!=approval["snapshot_sha256"]:
        raise ValueError("Approved snapshot changed")
    with tempfile.TemporaryDirectory() as scratch:
        copy = Path(scratch)/db.name
        shutil.copyfile(db, copy)
        store = KnowledgeStore(ROOT,db_path=copy,workflow_sources=WorkflowKnowledgeSources.from_project(ROOT,["t000024","t000062"]))
        history = store.history(approval["id"],"local_student")
        card = store.get_card(approval["id"],"local_student")
        eligible = {}
        for task_type in ["workflow_draft_revision","fact_query"]:
            eligible[task_type] = store.eligibility(card,{"doc_ids":["workflow:t000062"],"task_types":[task_type]},"local_student")
        assert eligible["workflow_draft_revision"]["applicable"] and not eligible["fact_query"]["applicable"]
        versions = [{"version":r["version"],"status":r["status"],"effective_status":r["effective_status"]} for r in history["revisions"]]
        assert [r["version"] for r in versions]==[1,2]
        evidence = [store.validator.evidence(e) for e in card["supporting_evidence"]]
        write_new(OUT/"classroom-history.public.json",{"card":approval["id"],"snapshot_sha256":file_hash(db),
            "versions":versions,"example_eligibility":eligible,"matched_evidence":len(evidence),
            "method_steps":card["steps"],"conditions":card["conditions"],"exceptions":card["exceptions"]})


if __name__=="__main__":
    main()

