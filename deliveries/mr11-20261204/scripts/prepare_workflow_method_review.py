"""Prepare one unpublished review candidate. This command has no approval action."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from enterprise_agent.knowledge_store import KnowledgeStore
from enterprise_agent.paper_reproduction_model import file_hash, write_new
from enterprise_agent.workflow_draft_intake import _digest
from enterprise_agent.workflow_factored_ui import SOURCE_VERSION
from enterprise_agent.workflow_knowledge_sources import WorkflowKnowledgeSources

VERSION = "20261204-focused-method-v1"
ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "runtime/memory_research/mr-v11" / VERSION
OUT = ROOT / "artifacts/memory_research/mr-v11" / VERSION
SOURCE = "workflow:t000024"
METHOD = {
    "kind": "method", "title": "核对流程草稿时保留条件并局部修订",
    "body": "核对已保存的流程草稿时，先只看本次完整来源，记下对象、触发条件、操作和例外。再对照草稿，把原文明确支持的内容和确实没有说明的细节分开。只改存在具体问题的部分，保留有依据的内容及合理未知。",
    "conditions": {"task_types": ["workflow_draft_revision"]},
    "steps": ["独立读当前来源并记录对象、条件、动作、例外及位置，再查看旧稿。",
              "逐项对照旧稿，明确是说法冲突、条件遗漏，还是原文未说明。",
              "只修订有来源依据的问题项，检查其余条件和合理未知是否保留。"],
    "exceptions": ["缺原文、字段有歧义或无法定位时，保留不足并说明，暂停相应修改。",
                   "旧稿包含不同来源、需要整份重建、执行实际业务操作或批准知识时，本方法不适用。"],
    "why_save": "同一流程草稿曾把缺失的操作细节扩大成整条规则未知。此卡由开发助手设计，供按条件执行的实验。",
    "verification_plan": "核查盲读发生在旧稿读取之前、修订绑定问题项、其余内容保留，并在分离来源上比较完整任务。",
    "reader_ids": ["local_student", "local_reviewer"], "is_synthetic": False,
}


def prepare():
    registry = WorkflowKnowledgeSources.from_project(ROOT, ["t000024"])
    reader = registry.releases[SOURCE, SOURCE_VERSION]
    doc = reader.read_trajectory("t000024")["states"][3]["accessibility_tree"]
    refs = []
    for phrase in ["Additional Handling for Critical Priority Problems", "Clicking", "Critical priority) problem as a duplicate"]:
        line = next(line for line in doc.splitlines(keepends=True) if phrase in line)
        start = doc.index(line)
        locator = reader.make_quote("t000024", 3, "accessibility_tree", start, start + len(line))
        refs.append({"doc_id": SOURCE, "source_version": SOURCE_VERSION, "quote": line,
                     "evidence_id": "workflow-evidence:" + _digest(locator)})
    payload = {**METHOD, "supporting_evidence": refs, "dependencies": [{"doc_id": SOURCE,
               "dependency_kind": "illustrative", "source_version": SOURCE_VERSION,
               "evidence_ids": [ref["evidence_id"] for ref in refs]}]}
    prior = ROOT / "artifacts/memory_research/mr-v11/20261203-scope-fields-v1"
    origin = {"formation_kind": "assistant_designed", "reason": "历史开发轨迹暴露了核查范围与局部修订问题",
              "evidence_files": {p.name: file_hash(p) for p in [prior / "comparison.public.json",
                                 prior / "evaluator/semantic-review.public.json"]},
              "scope": "形成依据与工程检查；改善尚待新任务验证"}
    path = RUNTIME / "knowledge.sqlite3"
    if path.exists():
        raise FileExistsError("Review snapshot already exists")
    store = KnowledgeStore(ROOT, db_path=path, workflow_sources=registry)
    card = store.submit_draft(payload, "local_student", origin=origin)
    reread = store.get_card(card["knowledge_id"], "local_reviewer")
    checks = [store.validator.evidence(e) for e in refs]
    context = {"task_types": ["workflow_draft_revision"], "doc_ids": [SOURCE]}
    eligibility = store.eligibility(reread, context, "local_student")
    if eligibility["applicable"] or "status_draft" not in eligibility["reasons"]:
        raise AssertionError("Draft must remain excluded")
    receipt = {"knowledge_id": card["knowledge_id"], "version": card["version"], "status": card["status"],
               "method": METHOD, "origin": origin, "source_checks": [
                   {"quote": c["quote"], "evidence_id": c["evidence_id"], "original_position": c["original_position"]}
                   for c in checks], "formal_search_eligibility": eligibility,
               "content_sha256": hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
               "published_by_this_action": False}
    write_new(OUT / "candidate-review.public.json", receipt)
    print(card["knowledge_id"], card["version"])


if __name__ == "__main__":
    prepare()
