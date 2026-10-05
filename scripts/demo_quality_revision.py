"""Executed fictional revision demonstrations, isolated from current corpus/index."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from enterprise_agent.quality_corpus import read_registered_source_page, text_sha256
from enterprise_agent.quality_feedback import CandidateFeedbackStore
from enterprise_agent.quality_versions import ContentVersionStore


def validate_candidate(candidate, reference, required_context):
    def unit(text):
        matches = re.findall(r"(?:表格)?单位\s*[:：][^\n]*?(百万元|亿元|万元|千元|元)(?:\s|$)", text)
        return matches
    candidate_units, reference_units = unit(candidate), unit(reference)
    missing = [condition for condition in required_context if condition not in candidate]
    return {"executed": True, "method": "original_text_exact_compare_and_explicit_unit_context_checks",
            "exact_reference_match": candidate == reference,
            "candidate_units": candidate_units, "reference_units": reference_units,
            "unit_match": bool(reference_units) and candidate_units == reference_units,
            "missing_required_context": missing, "context_complete": not missing,
            "passed": candidate == reference and candidate_units == reference_units and not missing,
            "reference_text_sha256": text_sha256(reference), "candidate_text_sha256": text_sha256(candidate),
            "boundary": "只证明该模拟片段与指定原文及字面限定一致；不证明真实财务语义或RAG提升。"}


def build_demo(root, output_dir):
    root, output_dir = Path(root).resolve(), Path(output_dir).resolve()
    if not output_dir.is_relative_to(root / "artifacts" / "rag_quality"):
        raise ValueError("Demo outputs must stay under artifacts/rag_quality")
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / "revision_demo.json"
    if target.exists():
        raise FileExistsError("Existing revision demo is immutable; use a new run directory")
    source = read_registered_source_page(root, "syn_yunfan_2023", 1)
    reference = source["raw_text"]
    conditions = ["合并范围", "费用化和资本化部分"]
    unit_line = next(line for line in reference.splitlines() if "单位" in line)
    if "万元" not in unit_line or any(condition not in reference for condition in conditions):
        raise ValueError("Registered fictional reference no longer matches explicit demo conditions")
    store = ContentVersionStore(root)
    feedback_store = CandidateFeedbackStore(root / "runtime" / "quality_feedback.sqlite3")
    evidence = [{"doc_id": "syn_yunfan_2023", "pdf_page": 1, "line_start": 1,
                 "line_end": len(reference.splitlines()), "source_version": source["source_version"],
                 "source_hash_verified": True, "is_synthetic": True,
                 "raw_text": reference, "source_path": source["source_path"]}]
    incorrect = [
        ("unit_error", reference.replace(unit_line, unit_line.replace("万元", "亿元")),
         "模拟入库单位错误：万元被写成亿元。"),
        ("context_omission", "\n".join(line for line in reference.splitlines()
                                      if not line.startswith(("指标口径：", "说明："))),
         "模拟切分遗漏：删除口径和研发投入包含范围，尚未写入现有索引。"),
    ]
    revisions = []
    for identifier, before, reason in incorrect:
        before_result = validate_candidate(before, reference, conditions)
        after_result = validate_candidate(reference, reference, conditions)
        record = store.create_revision(
            "simulated_candidate:" + identifier, before, reference, reason, evidence,
            {"executed": True, "before": before_result, "after": after_result,
             "no_retrieval_or_model_improvement_claimed": True},
            scenario_kind="simulated_error", parent_version=source["source_version"],
        )
        candidate = feedback_store.append(
            "reusable_method", "核对来源哈希和公司/期次后，补读单位表头及限定条件；修订片段按原文重新验证并提交审核。",
            evidence, ["明确单值、明确原文单位的表格片段", "有指定版本原文可复读", "修订仅为候选，不自动发布"],
            ["多列、跨页表和解释性财务口径需人工核对", "本实验不能证明检索或回答正确率提高"],
            origin_revision_id=record["revision_id"],
        )
        revisions.append({**record,
                          "before": {"text": before, "sha256": record["before_sha256"], "file": record["before_file"]},
                          "after": {"text": reference, "sha256": record["after_sha256"], "file": record["after_file"]},
                          "actual_validations": [before_result, after_result],
                          "candidate_feedback": candidate})
    # New, explicitly fictional development examples test the same checks. They do
    # not reuse any existing test labels and are never added to the Agent index.
    dev_reference = ("【独立模拟开发资料，不是真实披露】\n企业：虚构星辰试验公司\n报告期：2024\n"
                     "指标口径：合并范围研发投入总额。\n单位：万元\n研发投入总额 | 250\n"
                     "说明：研发投入包括费用化和资本化部分。")
    dev_bad_unit = dev_reference.replace("单位：万元", "单位：亿元")
    dev_bad_context = "\n".join(line for line in dev_reference.splitlines()
                                if not line.startswith(("指标口径：", "说明：")))
    dev_cases = [{"case_id": identifier, "split": "new_simulated_development",
                  "is_synthetic": True, "reference": dev_reference, "before": before,
                  "after": dev_reference,
                  "before_result": validate_candidate(before, dev_reference, conditions),
                  "after_result": validate_candidate(dev_reference, dev_reference, conditions),
                  "validation_basis": "controlled_explicit_source_text_and_deterministic_comparison_not_model_answers"}
                 for identifier, before in [("dev_unit", dev_bad_unit), ("dev_context", dev_bad_context)]]
    result = {"schema_version": 1, "mode": "tool_demo", "model_calls": 0,
              "simulation_notice": "错误内容只存在于独立候选版本，不是原知识库已发现的真实错误。",
              "revisions": revisions, "development_same_type_checks": dev_cases,
              "corpus_modified": False, "index_modified": False,
              "formal_memory_published": False, "review_status": "pending",
              "boundary": "校正后同类开发示例通过仅说明局部检查流程可执行，不能据此宣称RAG效果提升。"}
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", default="artifacts/rag_quality/qa-v1")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    result = build_demo(root, root / args.output_dir)
    print(json.dumps({"revisions": len(result["revisions"]),
                      "dev_cases": len(result["development_same_type_checks"]),
                      "all_after_checks_passed": all(case["after_result"]["passed"] for case in result["development_same_type_checks"]),
                      "mode": result["mode"], "model_calls": 0}, ensure_ascii=False))


if __name__ == "__main__":
    main()
