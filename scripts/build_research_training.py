"""Freeze a scripted, source-checked synthetic training method in a new DB.

This is a designed seed/method lifecycle demonstration, not autonomous learning
or independently human-reviewed financial knowledge. No test labels are read.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import time
from pathlib import Path

from enterprise_agent.audit import AuditStore
from enterprise_agent.catalog import DataCatalog
from enterprise_agent.config import PROJECT_ROOT
from enterprise_agent.knowledge_store import KnowledgeStore
from enterprise_agent.knowledge_usage_v2 import SCORER_VERSION
from enterprise_agent.retrieval import EvidenceIndex
from enterprise_agent.tools import AMOUNT_UNITS
from enterprise_agent.verification_tools import VerificationToolService


def write_new(path, value):
    with Path(path).open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)


def build_training(root, output_dir):
    root, output = Path(root).resolve(), Path(output_dir).resolve()
    output.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    catalog = DataCatalog(root)
    document = catalog.list_documents(["syn_yunfan_2023"])[0]
    if not document.get("is_synthetic"):
        raise ValueError("Program demonstration training requires an explicitly synthetic source")
    index = EvidenceIndex(root)
    audit = AuditStore(output / "runtime/audit.sqlite3")
    run = audit.start_run("训练侧脚本：核对虚构2023单位错误并提方法候选", [document["doc_id"]], mode="tool_demo")
    base = {"statement": "模拟年度研发投入总额核验", "claim_kind": "numeric_fact",
            "company": document["company"], "report_period": "2023", "row_label": "研发投入总额",
            "value": "1500", "source_version": document["sha256"],
            "required_context": ["合并范围研发投入总额及营业收入", "研发投入包括费用化和资本化部分"]}
    claims = [{**base, "claim_id": "training_correct", "unit": "万元"},
              {**base, "claim_id": "training_simulated_wrong_unit", "unit": "亿元"}]
    tools = VerificationToolService(catalog, [document["doc_id"]], audit,
                                    run["task_id"], run["session_id"], index, claims,
                                    runtime_dir=output / "runtime")
    original = tools.dispatch("read_source_page", {"doc_id": document["doc_id"], "pdf_page": 1})
    if not original.get("ok"):
        raise ValueError("Actual training source read failed")
    evidence_id = original["evidence_id"]
    correct = tools.dispatch("check_claim", {"claim_id": claims[0]["claim_id"], "evidence_ids": [evidence_id]})
    wrong = tools.dispatch("check_claim", {"claim_id": claims[1]["claim_id"], "evidence_ids": [evidence_id]})
    record = tools.dispatch("save_verification_record", {"claim_id": claims[1]["claim_id"],
                            "check_ids": [wrong["check_id"]],
                            "suggestion": "脚本设计方法候选：先读取原文表头单位、年度和限定条件；不搬用示例金额。"})
    if (correct.get("status") != "supported" or wrong.get("status") != "contradicted"
            or not record.get("ok")):
        raise ValueError("Training tool workflow did not confirm the explicit synthetic unit error")
    audit.finish_run(run["task_id"], status="completed", report={"record_ids": [record["record_id"]]},
                     termination_reason="scripted_training_tools_completed", model_calls=0, tool_calls=4)
    store = KnowledgeStore(root, db_path=output / "knowledge.sqlite3", audit_db_path=audit.db_path,
                           origin_runtime_dir=output / "runtime")
    proof = {"doc_id": document["doc_id"], "source_version": document["sha256"],
             "evidence_id": evidence_id, "quote": original["raw_text"]}
    payload = {"kind": "method", "title": "通用财务表格核验：原文、单位、年度与指标口径",
               "body": "适用于有明确指标行的财务表格核验。先读取当前企业原始页，核对当前表的表头单位和年度，"
                       "再核对准确的指标行及限定条件；不由金额相同推断研发投入与研发费用等价。",
               "why_save": "训练侧虚构单位错例能检查重复步骤；保存步骤而不迁移示例企业数值。",
               "verification_plan": "在当前任务中逐项核对原始页哈希、行前单位、年度表头、准确行标签及口径原文；"
                                    "不能自动确定的表格列或语义提交人审。",
               "conditions": {"companies": [], "report_periods": [], "metrics": [],
                              "task_types": ["knowledge_verification"]},
               "steps": ["读取当前任务允许的原始页并核对来源版本。", "核对目标指标行前对应的单位表头。",
                         "核对表内年度；不使用年报目录年份代替年份列。", "核对准确指标行及明确口径限定条件。"],
               "exceptions": ["跨页、多个年份列、缺失单位、缺失金额或口径不清时保留不足/人工待核。",
                              "示例企业A的任何数值都不能作为新企业事实；当前原文权限仍独立限制。",
                              "程序演示审核，独立人工适用性审核尚未完成；不证明方法提高正确率。"],
               "supporting_evidence": [proof], "dependencies": [{"doc_id": document["doc_id"],
                   "source_version": document["sha256"], "dependency_kind": "illustrative"}],
               "origin_tasks": [run["task_id"]], "origin_records": [record["record_id"]],
               "is_synthetic": True,
               "metric_scope": "只保存检查步骤；研发投入、研发费用、费用化及资本化不得自动视为同一口径。"}
    origin = {"mode": "scripted_training_mechanism", "source_task_id": run["task_id"],
              "source_session_id": run["session_id"], "source_record_id": record["record_id"],
              "audit_db_path": str(audit.db_path),
              "verification_db_path": str(output / "runtime/verification.sqlite3"),
              "provenance_note": "隔离训练记录可检查；未写入旧数据库或旧候选表。"}
    draft = store.submit_draft(payload, "local_student", origin=origin)
    draft_query = store.search("单位", {"doc_ids": [document["doc_id"]],
                               "task_types": ["knowledge_verification"]}, "local_student")
    reviewed_at = time.monotonic()
    published = store.review(draft["knowledge_id"], "approve", "local_demo",
                             "模拟训练方法的程序审批：跨企业和年份迁移仅限检查步骤，例外需人工复核。", 1,
                             validation={"source_checks": [{"evidence_id": evidence_id,
                                            "quote": original["raw_text"],
                                            "assessment": "实际重读虚构原文，并运行正确与错误单位的确定性核验。"}],
                                 "semantic_review": {"decision": "supports",
                                     "rationale": "脚本设计的方法流程演示；独立人工审核未执行，不发布真实企业事实。"},
                                 "review_mode": "program_demo", "human_review_status": "pending"})
    review_seconds = time.monotonic() - reviewed_at
    template = {"schema_version": SCORER_VERSION, "contract_id": "rn-v1-header-period-scope",
                "knowledge_id": published["knowledge_id"], "knowledge_version": published["version"],
                "review": {"status": "reviewed", "mode": "developer_check",
                           "reason": "开发助手检查的结构化执行要求；独立人工适用性审核待做。"},
                "steps": [{"step_id": "original", "kind": "read_original", "claim_id": "$current_numeric_claim"},
                          {"step_id": "unit", "kind": "header_unit", "claim_id": "$current_numeric_claim",
                           "units": list(AMOUNT_UNITS), "after": ["original"]},
                          {"step_id": "period", "kind": "check_period", "claim_id": "$current_numeric_claim",
                           "after": ["unit"]},
                          {"step_id": "scope", "kind": "check_metric", "claim_id": "$current_numeric_claim",
                           "after": ["period"]}],
                "binding_rule": "bind_method_contract只读取公开claim_id,row_label,required_context；未读测试答案或标签"}
    write_new(output / "contracts.templates.json", {published["knowledge_id"]: template})
    write_new(output / "source-run.json", audit.export_run(run["task_id"]))
    snapshot = output / "knowledge.snapshot.sqlite3"
    with sqlite3.connect(store.db_path) as source, sqlite3.connect(snapshot) as target:
        source.backup(target)
    result = {"experiment_version": "rn-v1", "execution_mode": "scripted_training_mechanism",
              "is_synthetic": True, "is_simulated_error": True, "model_calls": 0, "tool_calls": 4,
              "independent_human_review": "pending", "autonomous_learning": False,
              "test_answers_or_support_labels_read": False, "draft_excluded": not draft_query["results"],
              "source_task_id": run["task_id"], "source_record_id": record["record_id"],
              "correct_check_status": correct["status"], "wrong_unit_check_status": wrong["status"],
              "draft": draft, "published": published,
              "freeze": {"knowledge_db": str(store.db_path), "snapshot": str(snapshot),
                         "sha256": hashlib.sha256(store.db_path.read_bytes()).hexdigest(),
                         "snapshot_sha256": hashlib.sha256(snapshot.read_bytes()).hexdigest(),
                         "index_version": index.index_version, "contracts_file": str(output / "contracts.templates.json")},
              "cost": {"wall_seconds": round(time.monotonic() - started, 6),
                       "program_review_seconds": round(review_seconds, 6), "model_cost": 0,
                       "independent_human_review_cost": None,
                       "boundary": "Script/program time only; design effort and independent human review not measured"},
              "boundary": "方法由开发助手设计、脚本从训练示例产生并程序演示发布；不是模型自主学得，也未证明效果提升。"}
    write_new(output / "training.public.json", result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=PROJECT_ROOT)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    report = build_training(args.root, args.output_dir)
    print(json.dumps({"knowledge_id": report["published"]["knowledge_id"],
                      "version": report["published"]["version"],
                      "correct_check": report["correct_check_status"],
                      "wrong_unit_check": report["wrong_unit_check_status"],
                      "independent_human_review": "pending"}, ensure_ascii=False))
