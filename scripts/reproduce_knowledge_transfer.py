"""Minimal synthetic A-to-B method transfer; never touches historical databases."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from enterprise_agent.audit import AuditStore
from enterprise_agent.catalog import DataCatalog
from enterprise_agent.knowledge_store import KnowledgeStore
from enterprise_agent.knowledge_tools import KnowledgeToolService


class TransferFixtureIndex:
    """No search implementation is needed to test knowledge eligibility."""

    index_version = "rn-v1-transfer-fixture"
    config = {"retrieval": {"default_mode": "bm25", "top_k": 5}}

    def assert_current(self):
        return None


def build_fixture(root):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=False)
    (root / "data/raw").mkdir(parents=True)
    (root / "data/corpus/pages").mkdir(parents=True)
    documents = []
    for doc_id, company, amount in [("transfer_a", "虚构企业A", "100"),
                                    ("transfer_b", "虚构企业B", "200")]:
        text = f"{company}2024年度\n单位：万元\n研发投入 {amount}\n口径：包括费用化与资本化投入。"
        raw = root / f"data/raw/{doc_id}.txt"
        raw.write_text(text, encoding="utf-8")
        pages = root / f"data/corpus/pages/{doc_id}.json"
        pages.write_text(json.dumps([{"pdf_page": 1, "text": text,
                                      "parse_status": "synthetic_contract"}], ensure_ascii=False),
                         encoding="utf-8")
        documents.append({"doc_id": doc_id, "company": company, "report_period": "2024",
                          "publication_date": "2025-03-01", "is_synthetic": True,
                          "sha256": hashlib.sha256(raw.read_bytes()).hexdigest(),
                          "raw_path": str(raw.relative_to(root)),
                          "pages_path": str(pages.relative_to(root))})
    (root / "data/corpus/catalog.json").write_text(json.dumps(documents, ensure_ascii=False),
                                                   encoding="utf-8")
    return documents


def publish_method(store, document, *, dependency_kind="illustrative", companies=None):
    evidence_id = f"{document['doc_id']}:p1:L1-4"
    payload = {"kind": "method", "title": "核对研发表头单位的方法",
               "body": "先读当前企业原文，再检查表头单位、报告期和指标口径。",
               "why_save": "在不同企业任务中重复检查同类表格，示例数值不能迁移。",
               "verification_plan": "对照当前原文执行检查；复杂表格提交人工复核。",
               "conditions": {"companies": companies or [], "report_periods": [],
                              "task_types": ["knowledge_verification"], "metrics": ["rd_investment"]},
               "exceptions": ["不将企业A金额作为企业B事实；多列关系不清需人工核对。"],
               "steps": ["读当前来源", "核对单位", "核对报告期", "核对指标口径"],
               "is_synthetic": True,
               "dependencies": [{"doc_id": document["doc_id"], "source_version": document["sha256"],
                                 "dependency_kind": dependency_kind}],
               "supporting_evidence": [{"doc_id": document["doc_id"], "source_version": document["sha256"],
                                        "evidence_id": evidence_id}]}
    draft = store.submit_draft(payload, "local_student", origin={"mode": "contract_test"})
    text = store.validator.evidence(draft["supporting_evidence"][0])["raw_text"]
    return store.review(draft["knowledge_id"], "approve", "local_demo",
                        "模拟合同检查：明确允许跨企业迁移方法，禁止迁移示例事实。", 1,
                        validation={"source_checks": [{"evidence_id": evidence_id, "quote": text,
                                                       "assessment": "核对模拟原始文本、表头单位和案例口径。"}],
                                    "semantic_review": {"decision": "supports",
                                                        "rationale": "程序演示通用方法审批，不冒充独立人工审核。"},
                                    "review_mode": "program_demo", "human_review_status": "pending"})


def run_reproduction(output):
    output = Path(output).resolve()
    if output.exists():
        raise FileExistsError("Refuse to overwrite an existing experiment result")
    output.parent.mkdir(parents=True, exist_ok=True)
    root = output.parent / (output.stem + "-fixture")
    documents = build_fixture(root)
    store = KnowledgeStore(root)
    card = publish_method(store, documents[0])
    context = {"companies": [documents[1]["company"]], "report_periods": ["2024"],
               "task_types": ["knowledge_verification"], "metrics": ["rd_investment"],
               "doc_ids": [documents[1]["doc_id"]], "available_on": "2025-05-01"}
    direct = store.search("单位", context, "local_student")
    audit = AuditStore(root / "runtime/audit.sqlite3")
    run = audit.start_run("跨企业方法迁移最小复现", [documents[1]["doc_id"]], mode="contract_test")
    claim = {"claim_id": "transfer_b_claim", "statement": "虚构企业B研发投入200万元",
             "claim_kind": "numeric_fact", "company": documents[1]["company"],
             "report_period": "2024", "row_label": "研发投入", "value": "200", "unit": "万元"}
    service = KnowledgeToolService(DataCatalog(root), context["doc_ids"], audit,
                                   run["task_id"], run["session_id"], TransferFixtureIndex(), [claim],
                                   knowledge_context={key: value for key, value in context.items()
                                                      if key != "doc_ids"}, execution_mode="contract_test")
    try:
        via_tool = service._search_knowledge("单位")
    except (ValueError, PermissionError) as error:
        via_tool = {"ok": False, "error": {"exception_type": type(error).__name__, "message": str(error)}}
    result = {"schema_version": "rn-v1-transfer-reproduction", "execution_mode": "contract_test",
              "is_synthetic": True, "independent_human_review": "pending",
              "fixture_root": str(root), "knowledge_id": card["knowledge_id"],
              "example_doc": documents[0]["doc_id"], "task_docs": context["doc_ids"],
              "direct_store": direct, "agent_tool": via_tool,
              "consistent": direct["ok"] == via_tool["ok"] and
                            [item["knowledge_id"] for item in direct["results"]] ==
                            [item["knowledge_id"] for item in via_tool.get("results", [])],
              "boundary": "方法迁移与权限合同复现；不是线上模型实验或正确率提升证据。"}
    with output.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    summary = run_reproduction(args.output)
    print(json.dumps({"output": str(args.output), "consistent": summary["consistent"],
                      "direct_ok": summary["direct_store"]["ok"],
                      "tool_ok": summary["agent_tool"]["ok"]}, ensure_ascii=False))
