"""Source-grounded synthetic verification helpers, not preset model answers."""

import json
from pathlib import Path

from enterprise_agent.audit import AuditStore
from enterprise_agent.catalog import DataCatalog
from enterprise_agent.retrieval import EvidenceIndex
from enterprise_agent.verification import validate_verification_report
from enterprise_agent.verification_tools import VerificationToolService

ROOT = Path(__file__).resolve().parents[1]


def source_claim(doc_id, index=None, wrong_unit=False):
    catalog = DataCatalog(ROOT)
    index = index or EvidenceIndex(ROOT)
    doc = catalog.list_documents([doc_id])[0]
    if not doc.get("is_synthetic"):
        raise ValueError("This demo helper only accepts registered fictional fixtures")
    text = catalog._pages(doc_id)[0]["text"]
    unit_line = next(line for line in text.splitlines() if line.startswith("表格单位："))
    unit = unit_line.replace("表格单位：人民币", "").strip()
    value_line = next(line for line in text.splitlines() if line.startswith("研发投入总额 |"))
    value = value_line.split("|", 1)[1].strip()
    if value not in {"1500", "0.18", "0.20"}:
        raise ValueError("Missing fixture values are not treated as zero")
    if wrong_unit:
        unit = "亿元" if unit == "万元" else "万元"
    chunk = next(chunk for chunk in index.chunks if chunk["doc_id"] == doc_id)
    return {"claim_id": "unit_error" if wrong_unit else "source_fact",
            "statement": f"{doc['company']}{doc['report_period']}年度合并范围研发投入总额为{value}{unit}。",
            "claim_kind": "numeric_fact", "company": doc["company"],
            "report_period": doc["report_period"], "source_version": doc["sha256"],
            "evidence_ids": [chunk["evidence_id"]], "row_label": "研发投入总额",
            "value": value, "unit": unit}


def verify_fixture(doc_id, wrong_unit=False, output_dir=None):
    index = EvidenceIndex(ROOT)
    catalog = DataCatalog(ROOT)
    audit = AuditStore(ROOT / "runtime/audit.sqlite3")
    claim = source_claim(doc_id, index, wrong_unit)
    run = audit.start_run("第三阶段程序核验演示：" + claim["statement"], [doc_id],
                          mode="tool_demo", model_info={"variant": "V", "is_synthetic": True,
                           "is_simulated_error": wrong_unit, "model_calls": 0})
    service = VerificationToolService(catalog, [doc_id], audit, run["task_id"],
                                     run["session_id"], index, [claim])
    read = service.dispatch("read_evidence_context", {"evidence_id": claim["evidence_ids"][0],
                                                      "context_lines": 8})
    check = service.dispatch("check_claim", {"claim_id": claim["claim_id"],
                                             "evidence_ids": claim["evidence_ids"]})
    if not read.get("ok") or not check.get("ok"):
        raise ValueError("Source verification tool failed")
    saved = service.dispatch("save_verification_record", {
        "claim_id": claim["claim_id"], "check_ids": [check["check_id"]],
        "suggestion": "按原始表头确认单位；这是模拟资料的程序演示，不是独立人工财务审核。",
        "pending_questions": ["独立人工审核尚未执行。"]})
    report = validate_verification_report(json.dumps({"record_ids": [saved["record_id"]],
        "summary": "实际原文核验及候选保存已执行；模拟错误单独标记。"}, ensure_ascii=False), service)
    audit.finish_run(run["task_id"], "completed", report, "tool_demo_finished", 0, 3)
    exported = audit.export_run(run["task_id"])
    if output_dir:
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        output = output_dir / (run["task_id"] + ".json")
        if output.exists():
            raise ValueError("An existing run export cannot be overwritten")
        output.write_text(json.dumps(exported, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"record": saved, "run": exported, "claim": claim,
            "mode": "tool_demo", "model_calls": 0, "is_synthetic": True,
            "is_simulated_error": wrong_unit}
