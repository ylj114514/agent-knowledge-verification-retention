"""Run observable verification checks; never load scoring labels into the Agent."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from enterprise_agent.agent import run_agent
from enterprise_agent.audit import AuditStore
from enterprise_agent.catalog import DataCatalog
from enterprise_agent.retrieval import EvidenceIndex
from enterprise_agent.verification import STATUS_CONDITIONS
from enterprise_agent.verification_examples import load_verification_examples
from enterprise_agent.verification_tools import VerificationToolService

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "artifacts/verification_demo_runs.json"


def execute_tools(example, audit, index):
    claim = example["claim"]
    run = audit.start_run(
        f"核验工具实际演示：{claim['statement']}", example["doc_ids"],
        mode="tool_demo", model_info={"variant": "V", "example_id": example["id"]},
    )
    calls = 0
    report = None
    status = "tool_error"
    error = None
    try:
        service = VerificationToolService(
            DataCatalog(ROOT), example["doc_ids"], audit, run["task_id"],
            run["session_id"], index, [claim],
        )
        for evidence_id in claim.get("evidence_ids", []):
            read = service.dispatch("read_evidence_context", {
                "evidence_id": evidence_id, "context_lines": 8,
            })
            calls += 1
            if not read.get("ok"):
                raise ValueError("Source read failed")
        checked = service.dispatch("check_claim", {"claim_id": claim["claim_id"]})
        calls += 1
        if not checked.get("ok") or not checked.get("check_id"):
            raise ValueError("Check failed")
        saved = service.dispatch("save_verification_record", {
            "claim_id": claim["claim_id"], "check_ids": [checked["check_id"]],
        })
        calls += 1
        if not saved.get("ok") or not service.saved_records:
            raise ValueError("Save failed")
        report = {"report_kind": "knowledge_verification", "records": list(service.saved_records.values()),
                  "publication_status": "candidate_only", "status_conditions": STATUS_CONDITIONS}
        status = "completed"
    except (ValueError, RuntimeError, OSError, AttributeError) as exc:
        error = {"code": "verification_demo_failed", "exception_type": type(exc).__name__}
    audit.finish_run(run["task_id"], status=status, report=report,
                     termination_reason="tool_demo_finished" if report else "tool_demo_error",
                     model_calls=0, tool_calls=calls, error=error)
    return {**run, "status": status, "report": report, "mode": "tool_demo",
            "model_calls": 0, "tool_calls": calls, "error": error}


def real_source_example(index):
    """Real registered single-current-period row; no claim about broader scope."""
    source = next(chunk for chunk in index.chunks if chunk["doc_id"] == "haier_2024"
                  and chunk["pdf_page"] == 44 and "研发投入合计" in chunk["raw_text"])
    return {"id": "real_haier_2024", "label": "真实海尔2024研发投入合计",
            "is_simulated_error": False, "doc_ids": ["haier_2024"],
            "notice": "真实年报；人工视觉核对仅限已记录页面，不声称全PDF已核对。",
            "claim": {"claim_id": "real_haier_2024", "statement": "海尔智家2024年报研发投入情况表列示研发投入合计11,288,444,271.91元。",
                      "claim_kind": "numeric_fact", "company": source["company"],
                      "report_period": source["report_period"], "source_version": source["source_version"],
                      "evidence_ids": [source["evidence_id"]], "row_label": "研发投入合计",
                      "value": "11288444271.91", "unit": "元"}}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--examples", nargs="+")
    args = parser.parse_args()
    index = EvidenceIndex(ROOT)
    index.assert_current()
    examples = load_verification_examples(ROOT, index)
    examples.append(real_source_example(index))
    if args.examples:
        if set(args.examples) - {item["id"] for item in examples}:
            parser.error("Unknown example id")
        examples = [item for item in examples if item["id"] in args.examples]
    audit = AuditStore(ROOT / "runtime/audit.sqlite3")
    previous = json.loads(OUTPUT.read_text(encoding="utf-8")) if OUTPUT.exists() else {"attempts": []}
    input_dir = ROOT / "data/verification_inputs"
    input_dir.mkdir(parents=True, exist_ok=True)
    input_path = input_dir / "examples.json"
    if not input_path.exists():
        input_path.write_text(json.dumps(load_verification_examples(ROOT, index) + [real_source_example(index)],
                                         ensure_ascii=False, indent=2), encoding="utf-8")
    for example in examples:
        result = (run_agent(
            "核验这条提交说法。实际读取原始证据、运行检查并保存候选问题；不发布长期记忆。",
            example["doc_ids"], root=ROOT, variant="V", claims=[example["claim"]],
        ) if args.live else execute_tools(example, audit, index))
        attempt = {"example_id": example["id"], "is_simulated_error": example["is_simulated_error"],
                   "started_or_recorded_at": datetime.now(timezone.utc).isoformat(),
                   "result": result, "audit": audit.export_run(result["task_id"])}
        previous["attempts"].append(attempt)
        OUTPUT.write_text(audit._json(previous), encoding="utf-8")
        statuses = [record["status"] for record in (result.get("report") or {}).get("records", [])]
        print(json.dumps({"example_id": example["id"], "mode": result["mode"],
                          "task_status": result["status"], "verification_statuses": statuses,
                          "task_id": result["task_id"], "model_calls": result["model_calls"],
                          "tool_calls": result["tool_calls"]}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
