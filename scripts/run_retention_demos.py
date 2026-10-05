"""Execute synthetic lifecycle demos using actual tools and persisted SQLite.

Publication is a local program demonstration, not independent human approval.
No model or evaluation answers are used here. Real K calls have a separate file.
"""

import json
import subprocess
import sys
from datetime import datetime, timezone

from enterprise_agent.catalog import DataCatalog
from enterprise_agent.knowledge_store import KnowledgeStore
from enterprise_agent.retrieval import EvidenceIndex
from retention_demo_support import ROOT, verify_fixture

OUT = ROOT / "artifacts/knowledge_retention"


def write_new(path, value):
    if path.exists():
        raise ValueError("Existing demonstration outputs cannot be replaced; use a new experiment version")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def basis(doc_id, index):
    doc = DataCatalog(ROOT).list_documents([doc_id])[0]
    chunk = next(item for item in index.chunks if item["doc_id"] == doc_id)
    return {"evidence_id": chunk["evidence_id"], "doc_id": doc_id,
            "source_version": doc["sha256"], "quote": chunk["raw_text"]}


def fact_payload(record, claim, index):
    doc_id = next(item["doc_id"] for item in DataCatalog(ROOT).list_documents()
                  if item["sha256"] == claim["source_version"])
    proof = basis(doc_id, index)
    return {"kind": "fact", "title": "模拟事实：" + claim["statement"],
            "body": claim["statement"], "why_save": "保存已实际检查的明确单行数值，供同公司同年度任务再次核对。",
            "conditions": {"companies": [claim["company"]], "report_periods": [claim["report_period"]],
                           "task_types": ["knowledge_verification"], "metrics": [claim["row_label"]]},
            "exceptions": ["不能用于其他公司、年度或指标；不能将本模拟企业当成真实企业。",
                           "仍需核对当前原文与后续公告，独立人工语义审核尚未完成。"],
            "steps": ["重新读取当前任务允许的原始证据，再核对年度、指标、单位。"],
            "verification_plan": "原文哈希、证据位置、指标行数值、单位及报告期逐项核验；含义由审核者确认。",
            "origin_tasks": [record["task_id"]], "origin_records": [record["record_id"]],
            "supporting_evidence": [proof], "dependencies": [{"doc_id": proof["doc_id"],
                "source_version": proof["source_version"], "dependency_kind": "factual"}],
            "metric_scope": "合并范围研发投入总额，含费用化与资本化；仅虚构资料。",
            "fact": {"company": claim["company"], "report_period": claim["report_period"],
                     "metric": claim["row_label"], "value": claim["value"], "unit": claim["unit"]},
            "is_synthetic": True}


def approval(card):
    return {"source_checks": [{"evidence_id": item["evidence_id"], "quote": item["quote"],
              "assessment": "程序演示实际对照登记的虚构原文、明确单位和指标；不证明真实财务资料全面正确。"}
              for item in card["supporting_evidence"]],
            "semantic_review": {"decision": "supports", "rationale": "本地程序审核流程演示；独立人工审核未执行，只发布明确标为虚构的练习卡片。"},
            "review_mode": "program_demo", "human_review_status": "pending"}


def publish(store, card):
    return store.review(card["knowledge_id"], "approve", "local_demo",
                        "虚构资料的本地程序演示批准，不冒充独立人工财务审核。",
                        card["version"], validation=approval(card))


def context(doc_id, period):
    return {"companies": ["虚构云帆科技"], "report_periods": [period],
            "task_types": ["knowledge_verification"], "metrics": ["研发投入总额"],
            "doc_ids": [doc_id], "available_on": "2026-10-05"}


def main():
    output = OUT / "demo.public.json"
    if output.exists():
        raise ValueError("This demonstration version already exists")
    OUT.mkdir(parents=True, exist_ok=True)
    index = EvidenceIndex(ROOT)
    store = KnowledgeStore(ROOT)
    wrong = verify_fixture("syn_yunfan_2023", True, OUT / "source-runs")
    original = verify_fixture("syn_yunfan_2023", False, OUT / "source-runs")
    old = verify_fixture("syn_yunfan_2024", False, OUT / "source-runs")
    corrected = verify_fixture("syn_yunfan_2024_correction", False, OUT / "source-runs")
    historical = store.submit_draft(fact_payload(original["record"], original["claim"], index), "local_student")
    draft_search = store.search("研发投入", context("syn_yunfan_2023", "2023"), "local_student")
    historical_published = publish(store, historical)
    proof = basis("syn_yunfan_2023", index)
    method = store.import_verification(wrong["record"]["record_id"], "local_student", overrides={
        "kind": "method", "title": "模拟方法：先核对表头单位，再核验金额",
        "body": "对这类虚构单年度表格，读指标行前后的单位表头；不凭金额大小推测单位；换算交给确定性工具。",
        "why_save": "实际单位矛盾核验产生的方法，可在同类模拟任务中复用。",
        "conditions": {"companies": ["虚构云帆科技"], "report_periods": ["2023"],
                       "task_types": ["knowledge_verification"], "metrics": ["研发投入总额"]},
        "exceptions": ["多列或跨页表格须人工核对，不能由本方法自动确认。", "不适用于缺失金额或其他公司/年度。"],
        "steps": ["读取原始页和邻近表头。", "核对公司、年度、行指标和单位。", "如需换算，调用 convert_unit。", "调用 check_claim 并保存实际结果。"],
        "supporting_evidence": [proof], "dependencies": [{"doc_id": proof["doc_id"],
            "source_version": proof["source_version"], "dependency_kind": "required"}],
        "fact": {}, "is_synthetic": True})
    method_published = publish(store, method)
    correction = store.import_verification(wrong["record"]["record_id"], "local_student", overrides={
        "title": "模拟纠错经验：万元误写亿元", "body": "本次人为设错把1500万元写成1500亿元。原因是提交单位没有跟随原文表头。下次应先核对单位，再确定是否换算。",
        "conditions": method["conditions"], "supporting_evidence": [proof],
        "dependencies": method["dependencies"], "is_synthetic": True})
    correction_published = publish(store, correction)
    annual = store.submit_draft(fact_payload(old["record"], old["claim"], index), "local_student")
    annual_published = publish(store, annual)
    unsupported = store.submit_draft({"kind": "fact", "title": "模拟无依据草稿",
        "body": "缺少证据的候选，不用于正式检索。", "why_save": "验证草稿不会直接进入正式检索。",
        "verification_plan": "等待补充原始证据。", "conditions": {"task_types": ["knowledge_verification"]},
        "is_synthetic": True}, "local_student")
    approval_rejected = False
    try:
        store.review(unsupported["knowledge_id"], "approve", "local_demo", "检查无依据发布被阻止。",
                     unsupported["version"], validation={"passed": True})
    except ValueError:
        approval_rejected = True
    reader_rejected = False
    try:
        store.review(unsupported["knowledge_id"], "approve", "local_student", "测试无审核角色不可发布。",
                     unsupported["version"], validation={"passed": True})
    except PermissionError:
        reader_rejected = True
    before_update = store.search("研发投入", context("syn_yunfan_2024", "2024"), "local_student")
    change = store.notify_source_change("syn_yunfan_2024", old["claim"]["source_version"],
        "syn_yunfan_2024_correction", "local_demo", "既有虚构更正公告：0.18亿元更正为0.20亿元。", "fact_correction")
    pending = store.get_card(annual["knowledge_id"], "local_demo")
    during_update = store.search("研发投入", context("syn_yunfan_2024", "2024"), "local_student")
    replacement = fact_payload(corrected["record"], corrected["claim"], index)
    replacement.pop("kind")
    revised = store.review(annual["knowledge_id"], "modify", "local_demo",
        "根据已实际核验的模拟更正公告修订事实与来源依赖，旧内容保留。", pending["version"], changes=replacement)
    new_published = publish(store, revised)
    mismatch = store.search("研发投入", {**context("syn_lumen_2024", "2024"),
                            "companies": ["虚构澄光技术"]}, "local_student")
    restarted = subprocess.run([sys.executable, "-c",
        "import json;from enterprise_agent.knowledge_store import KnowledgeStore;"
        "from enterprise_agent.config import PROJECT_ROOT;"
        "s=KnowledgeStore(PROJECT_ROOT);print(json.dumps([x['knowledge_id'] for x in s.list_cards('local_student',statuses=['published'])]))"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True)
    persisted_ids = json.loads(restarted.stdout.strip())
    future = store.search("研发投入", {**context("syn_yunfan_2024_correction", "2024"),
                                      "available_on": "2025-03-15"}, "local_student")
    result = {"created_at": datetime.now(timezone.utc).isoformat(), "mode": "tool_demo",
        "model_calls": 0, "is_synthetic": True, "is_simulated_error": True,
        "review_boundary": "Actual program lifecycle on synthetic fixtures; independent human review pending. Not model or human-reviewed real enterprise knowledge.",
        "publication_path": {"problem_record_id": wrong["record"]["record_id"],
            "problem_task_id": wrong["record"]["task_id"], "draft": method,
            "published": method_published, "fact_card": historical_published,
            "correction_card": correction_published},
        "source_update_path": {"before": annual_published, "change": change,
            "pending": pending, "revised_draft": revised, "after": new_published,
            "history": store.history(annual["knowledge_id"], "local_demo")},
        "checks": {"draft_excluded": all(x["knowledge_id"] != historical["knowledge_id"] for x in draft_search["results"]),
            "unsupported_approval_blocked": approval_rejected, "nonreviewer_approval_blocked": reader_rejected,
            "source_original_was_searchable": any(x["knowledge_id"] == annual["knowledge_id"] for x in before_update["results"]),
            "pending_excluded": all(x["knowledge_id"] != annual["knowledge_id"] for x in during_update["results"]),
            "only_related_knowledge_changed": {x["knowledge_id"] for x in change["affected"]} == {annual["knowledge_id"]},
            "historical_year_unchanged": store.get_card(historical["knowledge_id"], "local_student")["version"] == historical_published["version"],
            "inapplicable_not_returned": not mismatch["results"], "future_correction_not_returned": not future["results"],
            "fresh_process_reads_published": all(x["knowledge_id"] in persisted_ids for x in (historical_published,method_published,correction_published,new_published))},
        "restart": {"actual_new_process": True, "published_knowledge_ids": persisted_ids},
        "knowledge_ids": {"historical_fact": historical["knowledge_id"], "unit_method": method["knowledge_id"],
            "unit_correction": correction["knowledge_id"], "updated_fact": annual["knowledge_id"],
            "unsupported_draft": unsupported["knowledge_id"]},
        "source_task_ids": [item["record"]["task_id"] for item in (wrong,original,old,corrected)]}
    result["passed"] = all(result["checks"].values())
    write_new(output, result)
    print(json.dumps({"passed": result["passed"], "checks": result["checks"], "knowledge_ids": result["knowledge_ids"]},ensure_ascii=False))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
