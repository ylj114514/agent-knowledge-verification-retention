"""Isolated source-update mechanism cases, separate from fixed-memory V/K tests."""

from datetime import datetime, timezone
from pathlib import Path

from enterprise_agent.audit import AuditStore
from enterprise_agent.catalog import DataCatalog
from enterprise_agent.knowledge_store import KnowledgeStore
from enterprise_agent.research_experiment import digest, snapshot_database, write_new
from enterprise_agent.retrieval import EvidenceIndex
from enterprise_agent.verification_tools import VerificationToolService


def _context(catalog, doc_id, cutoff):
    source = catalog.list_documents([doc_id])[0]
    return {"companies": [source["company"]], "report_periods": [str(source["report_period"])],
            "task_types": ["knowledge_verification"], "metrics": ["研发投入总额"],
            "doc_ids": [doc_id], "available_on": cutoff}


def _approval(card):
    return {"source_checks": [{"evidence_id": row["evidence_id"], "quote": row["quote"],
                              "assessment": "实际核对登记的虚构原文，仅用于来源更新机制演示。"}
                             for row in card["supporting_evidence"]],
            "semantic_review": {"decision": "supports", "rationale": "虚构明确行指标的程序演示审核；独立人工审核待完成。"},
            "review_mode": "program_demo", "human_review_status": "pending"}


def _fact(catalog, index, doc_id, value, unit, origin=None):
    source = catalog.list_documents([doc_id])[0]
    chunk = next(row for row in index.chunks if row["doc_id"] == doc_id)
    statement = f"模拟资料：{source['company']}{source['report_period']}年研发投入总额为{value}{unit}。"
    return {"kind": "fact", "title": statement, "body": statement,
        "why_save": "单独验证虚构来源更正与年度历史事实的版本依赖。",
        "conditions": {"companies": [source["company"]], "report_periods": [str(source["report_period"])],
                       "task_types": ["knowledge_verification"], "metrics": ["研发投入总额"]},
        "exceptions": ["虚构案例，不是实际企业更正；仍需核对当前原文。"],
        "steps": ["核对当前来源版本、年度、指标和单位。"],
        "verification_plan": "原文件哈希、证据引用和确定性结构化检查；独立人工审核待完成。",
        "origin_tasks": [origin["task_id"]] if origin else [],
        "origin_records": [origin["record_id"]] if origin else [],
        "supporting_evidence": [{"evidence_id": chunk["evidence_id"], "doc_id": doc_id,
                                 "source_version": source["sha256"], "quote": chunk["raw_text"]}],
        "dependencies": [{"doc_id": doc_id, "source_version": source["sha256"],
                          "dependency_kind": "factual"}],
        "metric_scope": "虚构合并口径研发投入总额；不迁移金额到其他年度。",
        "fact": {"company": source["company"], "report_period": str(source["report_period"]),
                 "metric": "研发投入总额", "value": value, "unit": unit}, "is_synthetic": True}


def _actual_source_check(root, runtime, catalog, index, doc_id, value, unit):
    source = catalog.list_documents([doc_id])[0]
    claim = {"claim_id": "update_fact", "statement": "核验虚构来源的研发投入行。",
             "claim_kind": "numeric_fact", "company": source["company"],
             "report_period": str(source["report_period"]), "source_version": source["sha256"],
             "row_label": "研发投入总额", "value": value, "unit": unit}
    audit = AuditStore(runtime / "audit.sqlite3")
    run = audit.start_run("来源更新程序机制检查", [doc_id], mode="tool_demo")
    service = VerificationToolService(catalog, [doc_id], audit, run["task_id"], run["session_id"],
                                      index, [claim], runtime_dir=runtime)
    evidence = service.dispatch("read_source_page", {"doc_id": doc_id, "pdf_page": 1})
    check = service.dispatch("check_claim", {"claim_id": claim["claim_id"],
                                             "evidence_ids": [evidence["evidence_id"]]})
    record = service.dispatch("save_verification_record", {"claim_id": claim["claim_id"],
        "check_ids": [check["check_id"]], "suggestion": "仅记录虚构来源确定性检查，独立人审待完成。",
        "pending_questions": ["独立人工审核未执行。"]})
    audit.finish_run(run["task_id"], "completed", record, "tool_demo_complete", 0, 3)
    write_new(runtime / f"source-{doc_id}.public.json", audit.export_run(run["task_id"]))
    return record.get("record", record)


def run_update_experiments(root, output_dir):
    root, output = Path(root).resolve(), Path(output_dir).resolve()
    if output.exists():
        raise ValueError("Update output already exists; use a new experiment version")
    output.mkdir(parents=True)
    catalog, index = DataCatalog(root), EvidenceIndex(root)
    initial_db = output / "initial-knowledge.sqlite3"
    initial = KnowledgeStore(root, db_path=initial_db,
                             origin_runtime_dir=output / "initial-runtime")
    keys = {}
    for doc_id, value, unit in (("syn_yunfan_2023", "1500", "万元"),
                               ("syn_yunfan_2024", "0.18", "亿元")):
        record = _actual_source_check(root, output / "initial-runtime", catalog, index, doc_id, value, unit)
        card = initial.submit_draft(_fact(catalog, index, doc_id, value, unit, record), "local_student")
        card = initial.review(card["knowledge_id"], "approve", "local_demo",
            "仅程序演示虚构事实发布，不冒充独立人工审核。", card["version"], validation=_approval(card))
        keys[doc_id] = card["knowledge_id"]
    cases = []
    case_specs = (("simulated-fact-correction", "fact_correction", "syn_yunfan_2024",
                   "syn_yunfan_2024_correction"),
                  ("simulated-new-annual", "new_annual_report", "syn_yunfan_2023", "syn_yunfan_2024"))
    initial_hash = digest(initial_db)
    for case_id, change_kind, old_doc, new_doc in case_specs:
        case_dir = output / case_id
        db_path = case_dir / "knowledge.sqlite3"
        snapshot_database(initial_db, db_path)
        store = KnowledgeStore(root, db_path=db_path,
                               origin_runtime_dir=case_dir / "runtime")
        before = {doc: store.get_card(key, "local_demo") for doc, key in keys.items()}
        old_cutoff = "2025-03-15" if change_kind == "fact_correction" else "2024-03-15"
        new_cutoff = "2025-04-01" if change_kind == "fact_correction" else "2025-03-01"
        timeline = [{"step": "old_source_query", "available_on": old_cutoff,
                     "result": store.search("研发投入", _context(catalog, old_doc, old_cutoff), "local_student")},
                    {"step": "future_source_query_before_release", "available_on": old_cutoff,
                     "result": store.search("研发投入", _context(catalog, new_doc, old_cutoff), "local_student")}]
        change = store.notify_source_change(old_doc, catalog.list_documents([old_doc])[0]["sha256"],
            new_doc, "local_demo", "明确标记的虚构来源事件；每个案例从同一初始快照开始。", change_kind)
        timeline.append({"step": "source_change", "available_on": new_cutoff, "result": change})
        pending_search = store.search("研发投入", _context(catalog, old_doc, new_cutoff), "local_student")
        timeline.append({"step": "query_while_pending", "available_on": new_cutoff, "result": pending_search})
        after = None
        if change_kind == "fact_correction":
            record = _actual_source_check(root, case_dir / "runtime", catalog, index, new_doc, "0.20", "亿元")
            current = store.get_card(keys[old_doc], "local_demo")
            replacement = _fact(catalog, index, new_doc, "0.20", "亿元", record)
            replacement.pop("kind")
            modified = store.review(current["knowledge_id"], "modify", "local_demo",
                "更正来源已实际原文核对，生成新版本，旧版和理由保留。", current["version"], changes=replacement)
            after = store.review(modified["knowledge_id"], "approve", "local_demo",
                "模拟更新程序审核；独立人工审核仍pending。", modified["version"], validation=_approval(modified))
            timeline.append({"step": "query_after_revision", "available_on": new_cutoff,
                "result": store.search("研发投入", _context(catalog, new_doc, new_cutoff), "local_student")})
        affected = {item["knowledge_id"] for item in change["affected"]}
        historical = store.get_card(keys["syn_yunfan_2023"], "local_demo")
        history = store.history(keys[old_doc], "local_demo")
        checks = {"same_initial_snapshot": initial_hash == digest(initial_db),
            "related_identified": keys[old_doc] in affected if change_kind == "fact_correction" else not affected,
            "unrelated_not_marked": keys["syn_yunfan_2023"] not in affected,
            "pending_not_formal": keys[old_doc] not in {row["knowledge_id"] for row in pending_search["results"]}
                if change_kind == "fact_correction" else None,
            "new_version_used": bool(after and after["fact"]["value"] == "0.20" and
                any(row["knowledge_id"] == after["knowledge_id"] and row["version"] == after["version"]
                    for row in timeline[-1]["result"].get("results", []))) if after else None,
            "historical_fact_retained": historical["version"] == before["syn_yunfan_2023"]["version"] and historical["status"] == "published",
            "old_version_and_reason_retained": len(history["revisions"]) >= (5 if after else 2) and all(event.get("reason") for event in history["events"]),
            "future_source_not_provided": not timeline[1]["result"]["results"]}
        entry = {"case_id": case_id, "mode": "tool_demo", "is_synthetic": True,
            "model_calls": 0, "initial_snapshot_sha256": initial_hash, "timeline": timeline,
            "checks": checks, "passed": all(value for value in checks.values() if value is not None),
            "check_denominator": len(checks),
            "scored_checks": sum(value is not None for value in checks.values()),
            "not_applicable_checks": [name for name, value in checks.items() if value is None],
            "history": history,
            "review_boundary": "Program demonstration; independent human review pending"}
        write_new(case_dir / "result.public.json", entry)
        cases.append(entry)
    result = {"schema_version": "source-updates-rn-v1", "created_at": datetime.now(timezone.utc).isoformat(),
        "mode": "tool_demo", "case_denominator": len(cases), "passed": sum(case["passed"] for case in cases),
        "failed": sum(not case["passed"] for case in cases), "pending": 0,
        "model_calls": 0, "real_correction_cases": {"status": "not_run", "reason": "No independently verified real correction case selected"},
        "cases": [{"case_id": case["case_id"], "checks": case["checks"], "passed": case["passed"],
                   "check_denominator": case["check_denominator"], "scored_checks": case["scored_checks"],
                   "not_applicable_checks": case["not_applicable_checks"],
                   "is_synthetic": True} for case in cases],
        "effect_claim": "Source-update mechanism only, separate from memory efficacy and real financial correctness"}
    write_new(output / "summary.public.json", result)
    write_new(output / "cases.public.json", {"cases": cases})
    return result
