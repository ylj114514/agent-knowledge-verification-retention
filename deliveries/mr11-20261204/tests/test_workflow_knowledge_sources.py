import hashlib
import json

import pytest

from enterprise_agent.knowledge_store import KnowledgeStore
from enterprise_agent.workflow_draft_intake import _digest
from enterprise_agent.workflow_knowledge_sources import WorkflowKnowledgeSources
from enterprise_agent.workflow_source_adapter import RegisteredWorkflowSource


def release(root, version, quote, allowed=("t1",)):
    path = root / (version + ".json")
    states = [{"state_index": i, "url": "https://example.invalid", "action": "read" if i else None,
               "accessibility_tree": quote if i == 3 else "other state"} for i in range(4)]
    path.write_text(json.dumps({"trajectory_id":"t1", "states":states}), encoding="utf-8")
    info = {"trajectory_id":"t1","relative_path":path.name,"version":version,
            "sha256":hashlib.sha256(path.read_bytes()).hexdigest()}
    return RegisteredWorkflowSource(root, [info], allowed)


def test_review_update_and_eligibility(tmp_path):
    doc = "workflow:t1"
    quote = "For critical records check the additional condition."
    old = release(tmp_path,"one",quote)
    reg = WorkflowKnowledgeSources({(doc,"one"):old},{doc:"one"})
    store = KnowledgeStore(tmp_path, workflow_sources=reg)
    locator = old.make_quote("t1",3,"accessibility_tree",0,len(quote))
    ref = {"doc_id":doc,"source_version":"one","evidence_id":"workflow-evidence:"+_digest(locator),"quote":quote}
    for bad in ({**ref, "quote":"other state"}, {**ref, "evidence_id":"unregistered"}):
        with pytest.raises(ValueError):
            reg.evidence(bad)
    card = store.submit_draft({"kind":"method","title":"Engineering fixture","body":"Check the stated condition.",
        "steps":["Verify the source first."],"exceptions":["Original unavailable."],"why_save":"Test fixture only.",
        "verification_plan":"Reopen the synthetic source.","conditions":{"task_types":["workflow_draft_revision"]},
        "is_synthetic":True,"supporting_evidence":[ref],"dependencies":[{"doc_id":doc,"source_version":"one",
        "dependency_kind":"illustrative","evidence_ids":[ref["evidence_id"]]}]}, "local_reviewer")
    kid = card["knowledge_id"]
    validation = {"review_mode":"program_demo","human_review_status":"pending",
                  "source_checks":[{"evidence_id":ref["evidence_id"],"quote":quote,"assessment":"Synthetic fixture match."}],
                  "semantic_review":{"decision":"supports","rationale":"Engineering fixture, not a human review."}}
    with pytest.raises(PermissionError):
        store.review(kid,"approve","local_student","test",1,validation=validation)
    with pytest.raises(PermissionError):
        store.review(kid,"approve","local_reviewer","self review",1,validation=validation)
    published = store.review(kid,"approve","local_demo","Synthetic fixture",1,validation=validation)
    ctx = {"doc_ids":["workflow:other"], "task_types":["workflow_draft_revision"]}
    assert published["version"] == 2 and store.eligibility(published,ctx,"local_student")["applicable"]
    assert not store.eligibility(published,{**ctx,"task_types":["other"]},"local_student")["applicable"]
    new = release(tmp_path,"two","A different synthetic instruction.")
    store.validator.workflow_sources = WorkflowKnowledgeSources({(doc,"one"):old,(doc,"two"):new},{doc:"two"})
    assert not store.eligibility(published,ctx,"local_student")["applicable"]
    with pytest.raises(ValueError):
        store.notify_source_change(doc,"one",doc,"local_demo","not registered","method_update",workflow_new_version="bad")
    receipt = store.notify_source_change(doc,"one",doc,"local_demo","Synthetic guide revision","method_update",
                                         workflow_new_version="two")
    assert receipt["affected"] == [{"knowledge_id":kid,"before_version":2,"after_version":3}]
    assert store.get_card(kid,"local_student")["status"] == "pending_review"
    assert store.history(kid,"local_student")["revisions"][0]["version"] == 1


def test_denied_and_modified_source(tmp_path):
    doc = "workflow:t1"
    denied = release(tmp_path,"denied","data",allowed=())
    registry = WorkflowKnowledgeSources({(doc,"denied"):denied},{doc:"denied"})
    with pytest.raises(ValueError):
        registry.source(doc,"denied")
    allowed = release(tmp_path,"ok","data")
    registry = WorkflowKnowledgeSources({(doc,"ok"):allowed},{doc:"ok"})
    (tmp_path/"ok.json").write_text("{}",encoding="utf-8")
    with pytest.raises(ValueError):
        registry.source(doc,"ok")

