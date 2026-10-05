"""Run real K tasks on public synthetic fixtures, never evaluator labels."""

import json
from datetime import datetime, timezone

from enterprise_agent.agent import run_agent
from enterprise_agent.audit import AuditStore
from enterprise_agent.catalog import DataCatalog
from enterprise_agent.config import load_config, missing_configuration
from enterprise_agent.retrieval import EvidenceIndex
from retention_demo_support import ROOT, source_claim


def main():
    out = ROOT / "artifacts/knowledge_retention"
    target = out / "live-agent.public.json"
    if target.exists():
        raise ValueError("Existing real-run evidence cannot be replaced; use a new run version")
    settings = load_config(root=ROOT)
    missing = missing_configuration(settings)
    if missing:
        raise ValueError("Real Agent environment is unavailable; no preset result is supplied")
    index = EvidenceIndex(ROOT)
    catalog = DataCatalog(ROOT)
    audit = AuditStore(ROOT / "runtime/audit.sqlite3")
    cards = json.loads((out / "demo.public.json").read_text(encoding="utf-8"))["knowledge_ids"]
    missing_doc = catalog.list_documents(["syn_lumen_2024"])[0]
    missing_evidence = next(item["evidence_id"] for item in index.chunks if item["doc_id"] == missing_doc["doc_id"])
    no_amount = {"claim_id": "missing_amount", "claim_kind": "numeric_fact",
        "statement": "虚构澄光技术2024年研发投入总额为0亿元（人为设置的待核验说法）。",
        "company": missing_doc["company"], "report_period": "2024",
        "source_version": missing_doc["sha256"], "row_label": "研发投入总额",
        "value": "0", "unit": "亿元", "evidence_ids": [missing_evidence]}
    cases = [{"id": "new_session_supported", "doc_ids": ["syn_yunfan_2023"],
        "claim": source_claim("syn_yunfan_2023", index), "is_simulated_error": False},
        {"id": "new_session_inapplicable_missing", "doc_ids": ["syn_lumen_2024"],
         "claim": no_amount, "is_simulated_error": True},
        {"id": "new_session_corrected_source", "doc_ids": ["syn_yunfan_2024_correction"],
         "claim": source_claim("syn_yunfan_2024_correction", index), "is_simulated_error": False}]
    executed = []
    for case in cases:
        claim = case["claim"]
        context = {"companies": [claim["company"]], "report_periods": [claim["report_period"]],
            "task_types": ["knowledge_verification"], "metrics": ["研发投入总额"],
            "available_on": "2026-10-05"}
        result = run_agent("第三阶段实际新会话核验：先调用 search_knowledge 检查是否有适用的正式知识；"
            "即使返回知识，也须实际读取本任务原文并核验。无适用知识时按原文继续，不能借用其他公司知识。"
            "完成每条说法的检查和候选核验记录，知识发布只能通过审核程序。待核验说法：" + claim["statement"],
            case["doc_ids"], settings, root=ROOT, variant="K", claims=[claim],
            retrieval_options={"mode": "bm25", "available_on": "2026-10-05"},
            knowledge_context=context, knowledge_options={"actor_id": "local_student"})
        exported = audit.export_run(result["task_id"])
        (out / "live-runs").mkdir(exist_ok=True)
        export_path = out / "live-runs" / (result["task_id"] + ".json")
        if export_path.exists():
            raise ValueError("Existing real run cannot be overwritten")
        export_path.write_text(json.dumps({"result": result, **exported},ensure_ascii=False,indent=2),encoding="utf-8")
        events = exported["events"]
        searches = [event for event in events if event["event_type"] == "tool" and event["name"] == "search_knowledge"]
        source_reads = [event for event in events if event["event_type"] == "tool" and event["name"] in {
            "read_evidence", "read_evidence_context", "read_source_page", "read_document_fragment"}
            and isinstance(event.get("result"),dict) and event["result"].get("ok")]
        verified = [event for event in events if event["event_type"] == "tool" and event["name"] == "check_claim"
                    and isinstance(event.get("result"),dict) and event["result"].get("ok")]
        offered = [card for event in searches for card in (event.get("result") or {}).get("results", [])]
        case_result = {"id": case["id"], "is_synthetic": True,
            "is_simulated_error": case["is_simulated_error"], "mode": result["mode"],
            "task_id": result["task_id"], "session_id": result["session_id"],
            "run_status": result["status"], "model_calls": result["model_calls"],
            "tool_calls": result["tool_calls"], "error": result.get("error"),
            "question": exported["run"]["question"], "context": context,
            "knowledge_ids_and_versions": [{"knowledge_id": card["knowledge_id"], "version": card["version"]} for card in offered],
            "actual_source_event_ids": [event["event_id"] for event in source_reads],
            "actual_check_event_ids": [event["event_id"] for event in verified],
            "verification_statuses": [event["result"].get("status") for event in verified],
            "knowledge": result.get("knowledge", {}),
            "knowledge_usage": result.get("knowledge", {}).get("usage", []),
            "checks": {"actual_model_run": result["mode"] == "live_agent" and result["model_calls"] > 0,
                "completed_report": result["status"] == "completed", "knowledge_search_executed": bool(searches),
                "current_source_rechecked": bool(source_reads and verified)}}
        if case["id"] == "new_session_supported":
            case_result["checks"]["published_fact_returned"] = any(card["knowledge_id"] == cards["historical_fact"] for card in offered)
            case_result["checks"]["explicit_source_fields_supported"] = any(event["result"].get("status") == "supported" for event in verified)
        elif case["id"] == "new_session_inapplicable_missing":
            case_result["checks"]["inapplicable_knowledge_not_returned"] = not offered
            case_result["checks"]["missing_amount_kept_insufficient"] = any(event["result"].get("status") == "insufficient_evidence" for event in verified)
        else:
            case_result["checks"]["corrected_version_returned"] = any(card["knowledge_id"] == cards["updated_fact"] for card in offered)
            case_result["checks"]["explicit_corrected_source_supported"] = any(event["result"].get("status") == "supported" for event in verified)
        case_result["passed"] = all(case_result["checks"].values())
        executed.append(case_result)
        print(json.dumps({"case": case["id"], "task_id": result["task_id"],
            "status": result["status"], "passed": case_result["passed"]},ensure_ascii=False),flush=True)
    public = {"created_at": datetime.now(timezone.utc).isoformat(), "mode": "live_agent",
        "model": settings.public_dict(), "cases": executed,
        "passed": all(item["passed"] for item in executed),
        "new_sessions": len({item["session_id"] for item in executed}) == len(executed),
        "boundary": "Real model calls on synthetic fixtures. Checks cover named events only; semantic methods remain review pending; no causal improvement or independent-test accuracy claimed."}
    target.write_text(json.dumps(public,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({"passed": public["passed"], "new_sessions": public["new_sessions"], "cases": len(executed)},ensure_ascii=False))
    return public


if __name__ == "__main__":
    main()
