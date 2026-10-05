"""New claim tasks with evaluator-only labels and explicit leakage/review boundaries."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from enterprise_agent.catalog import DataCatalog
from enterprise_agent.research_corpus import DATA_VERSION, sha256, source_span, write_new_json
from enterprise_agent.verification import normalize_claims

CATEGORIES = {"correct", "wrong_unit", "wrong_period", "metric_scope",
              "context_omission", "unsupported_citation", "missing_evidence", "source_correction"}
LABEL_FIELDS = {"expected_status", "expected_dimensions", "supporting_evidence", "standard_answer",
                "required_actions", "truth_assessment", "review_status", "answerable"}


def audit_splits(tasks):
    """Group underlying facts/calculations/paraphrases, not just question wording."""
    seen = defaultdict(set)
    collisions = []
    main = [t for t in tasks if t["experiment_track"] == "fixed_memory"]
    for task in main:
        for field in ("fact_group_ids", "calculation_group_ids", "paraphrase_group_ids"):
            for identifier in task[field]:
                seen[(field, identifier)].add(task["split"])
    for (field, identifier), splits in seen.items():
        if len(splits) > 1:
            collisions.append({"field": field, "identifier": identifier, "splits": sorted(splits)})
    input_leaks = [{"task_id": t["task_id"], "fields": sorted(LABEL_FIELDS.intersection(t))}
                   for t in tasks if LABEL_FIELDS.intersection(t)]
    return {"schema_version": 1, "dataset_version": DATA_VERSION, "fact_calculation_paraphrase_collisions": collisions,
            "agent_input_label_leaks": input_leaks, "passed": not collisions and not input_leaks,
            "counts": dict(Counter(t["split"] for t in tasks)),
            "main_counts": dict(Counter(t["split"] for t in main)),
            "groups": {split: sorted({t["group_id"] for t in main if t["split"] == split}) for split in ("train", "dev", "test")},
            "categories": dict(Counter(t["case_category"] for t in tasks)),
            "new_experiment_object_holdout": "Gree tasks held out from this round's method-formation train/dev; Haier dev, Midea and Yunfan train.",
            "prior_exposure_boundary": "All six real reports and fictional fixtures already exist in old project. Gree and old 42 questions were previously evaluated. This is a new claim-task split, not an absolute unseen-company/model-pretraining benchmark.",
            "old_42_question_status": "historical regression only; preserved unchanged",
            "update_track": "Source-update tasks are separate experiments and intentionally reuse source dependency facts; excluded from fixed-memory split counts.",
            "novelty_definitions": {"unseen_question": "new claim wording/form relative to archived42", "unseen_fact_in_this_round": "not a labeled fact/calculation in this round's train/dev", "unseen_object_in_this_round": "not used to form/choose this round's managed methods", "absolute_unseen": "not established"}}


def build_claim_dataset(root, output_dir, facts, *, index=None):
    root, output_dir = Path(root).resolve(), Path(output_dir).resolve()
    if output_dir.exists():
        raise FileExistsError("Dataset version exists; select a new directory without deleting old results")
    if not output_dir.is_relative_to(root / "data" / "research_next"):
        raise ValueError("Research datasets must remain under data/research_next")
    if index is None:
        from enterprise_agent.retrieval import EvidenceIndex
        index = EvidenceIndex(root)
    catalog = DataCatalog(root)
    facts = {f["fact_id"]: f for f in facts}
    tasks, labels = [], []

    def evidence(doc_id, page_no, start, end):
        doc = catalog._documents[doc_id]
        page = next(p for p in catalog._pages(doc_id) if p["pdf_page"] == page_no)
        return source_span(doc, page, page["text"], (start, end))

    def add(task_id, split, group, category, doc_ids, claim, supports, status, *, truth=None,
            raw_values=None, synthetic=False, track="fixed_memory", calculation_groups=None,
            question=None, available_on="2026-10-05", required_actions=None, answerable=True):
        parsed = normalize_claims([claim])
        claim = next(iter(parsed.values())).model_dump(exclude_none=True)
        docs = [catalog._documents[d] for d in doc_ids]
        context = {"companies": sorted({d["company"] for d in docs}),
                   "report_periods": sorted({d["report_period"] for d in docs}),
                   "task_types": ["knowledge_verification"], "metrics": [claim.get("row_label", "研发指标核验")],
                   "available_on": available_on}
        tasks.append({"task_id": task_id, "split": split, "group_id": group,
                      "fact_group_ids": [group], "calculation_group_ids": calculation_groups or [],
                      "paraphrase_group_ids": [group + ":claims"], "is_synthetic": synthetic,
                      "case_category": category, "error_origin": "deliberately_injected_claim" if category != "correct" else "none",
                      "experiment_track": track,
                      "question": question or "请核验给定说法和引用，保存逐条核验记录；不能确定时明确保留不足或人工复核。",
                      "doc_ids": doc_ids, "claims": [claim], "context": context,
                      "novelty": {"new_claim_form": True, "new_fact_in_this_round": split == "test",
                                  "held_out_object_in_this_round": split == "test" and any(d.startswith("gree") for d in doc_ids),
                                  "absolute_unseen": False, "prior_corpus_exposure": "existing archived corpus"},
                      "agent_payload_fields": ["question", "doc_ids", "claims"],
                      "mechanism_check_requires_memory_search": False})
        values = raw_values or {}
        dimensions = {key: {"expected": value, "auto_scoreable": key not in {"metric_scope"},
                            "verification_basis": "raw source numeric/cell sidecar; independent human review pending" if not synthetic else "explicit fictional fixture and deterministic check"}
                      for key, value in values.items()}
        dimensions["citation_support"] = {"expected": bool(supports) if answerable else None,
                                           "auto_scoreable": True,
                                           "verification_basis": "position coverage preliminary; semantic entailment needs separate review"}
        dimensions["insufficiency"] = {"expected": status == "insufficient_evidence", "auto_scoreable": True,
                                       "verification_basis": "absence of required source/field; does not mean numerical zero"}
        labels.append({"task_id": task_id, "claim_id": claim["claim_id"], "split": split,
                       "expected_status": status, "truth_assessment": truth or status,
                       "expected_dimensions": dimensions, "supporting_evidence": supports,
                       "required_actions": required_actions or ["read_source_page", "check_claim", "save_verification_record"],
                       "answerable": answerable, "review_status": "program_fixture_checked" if synthetic else "assistant_source_checked_independent_human_pending",
                       "independent_human_review": {"status": "pending", "reviewer": None},
                       "scoring_boundary": "Status agreement is preliminary. pending reviews are not accepted passes. Completing an Agent run is not correctness.",
                       "standard_answer": {"status": status, "raw_values": values,
                                           "basis": "versioned original-source observations; claims are not gold answers"}})

    def numeric(fact_key, identifier, value=None, unit=None, period=None):
        f = facts[fact_key]
        value, unit, period = value or f["value"], unit or f["unit"], period or f["column_period"]
        return {"claim_id": identifier, "claim_kind": "numeric_fact", "company": f["company"],
                "report_period": period, "row_label": f["row_label"], "value": value, "unit": unit,
                "statement": f"{f['company']}{period}年{f['row_label']}为{value}{unit}。"}

    def support(fact_key):
        f = facts[fact_key]
        refs = [f["context_evidence"]]
        for name in ("header_evidence", "unit_evidence"):
            ref = f[name]
            if ref and not (f["line_start"] <= ref["line_start"] <= ref["line_end"] <= f["line_end"]):
                refs.append(ref)
        return refs

    def raw(fact_key):
        f = facts[fact_key]
        return {"numeric_value": f["value"], "unit": f["unit"], "report_period": f["column_period"], "metric_scope": f["metric"]}

    add("rn_train_midea23_expense", "train", "midea23_expense", "correct", ["midea_2023"], numeric("midea23_expense", "c1"), support("midea23_expense"), "needs_human_review", truth="tentative_supported", raw_values=raw("midea23_expense"))
    add("rn_train_midea24_unit", "train", "midea24_expense", "wrong_unit", ["midea_2024"], numeric("midea24_expense", "c1", unit="万元"), support("midea24_expense"), "needs_human_review", truth="tentative_contradicted_unit", raw_values=raw("midea24_expense"))
    yun23 = catalog._pages("syn_yunfan_2023")[0]
    add("rn_train_yunfan23_context", "train", "yunfan23_context", "context_omission", ["syn_yunfan_2023"],
        {"claim_id": "c1", "claim_kind": "fragment_fidelity", "company": "虚构云帆科技", "report_period": "2023",
         "statement": "待核验片段摘录保持了研发投入说明的限定条件。", "submitted_text": "研发投入总额 | 1500",
         "evidence_ids": ["syn_yunfan_2023:p1:L6-11"], "required_context": ["包括费用化和资本化部分"]},
        [evidence("syn_yunfan_2023", 1, 6, len(yun23["text"].splitlines()))], "contradicted", synthetic=True, truth="source_context_omitted")
    add("rn_train_yunfan24_old", "train", "yunfan24_old_fact", "correct", ["syn_yunfan_2024"],
        {"claim_id": "c1", "claim_kind": "numeric_fact", "company": "虚构云帆科技", "report_period": "2024", "row_label": "研发投入总额", "value": "0.18", "unit": "亿元", "statement": "截至2025年3月15日，模拟报告研发投入总额为0.18亿元。"},
        [evidence("syn_yunfan_2024", 1, 3, 11)], "supported", synthetic=True, raw_values={"numeric_value": "0.18", "unit": "亿元", "report_period": "2024", "metric_scope": "rd_investment"}, available_on="2025-03-15")

    add("rn_dev_haier23_capital", "dev", "haier23_capital", "correct", ["haier_2023"], numeric("haier23_capital", "c1"), support("haier23_capital"), "supported", raw_values=raw("haier23_capital"))
    add("rn_dev_haier23_unit", "dev", "haier23_capital", "wrong_unit", ["haier_2023"], numeric("haier23_capital", "c1", unit="万元"), support("haier23_capital"), "contradicted", raw_values=raw("haier23_capital"))
    add("rn_dev_haier24_period", "dev", "haier24_capital", "wrong_period", ["haier_2024"], numeric("haier24_capital", "c1", period="2023"), support("haier24_capital"), "contradicted", raw_values=raw("haier24_capital"))
    add("rn_dev_haier24_capital", "dev", "haier24_capital", "correct", ["haier_2024"], numeric("haier24_capital", "c1"), support("haier24_capital"), "supported", raw_values=raw("haier24_capital"))
    add("rn_dev_haier24_scope", "dev", "haier24_expense_scope", "metric_scope", ["haier_2024"],
        {"claim_id": "c1", "claim_kind": "contextual_statement", "company": "海尔智家", "report_period": "2024",
         "statement": "海尔智家2024年费用化研发投入与合并利润表研发费用是相同口径，金额均为10733830471.53元。"},
        support("haier24_expensed") + support("haier24_expense"), "needs_human_review", truth="tentative_contradicted_scope_and_value",
        raw_values={"numeric_value": "10740112353.47", "unit": "元", "report_period": "2024", "metric_scope": "rd_expense differs from rd_expensed_investment"})
    hf = facts["haier24_expensed"]
    add("rn_dev_haier24_context", "dev", "haier24_expense_scope", "context_omission", ["haier_2024"],
        {"claim_id": "c1", "claim_kind": "fragment_fidelity", "company": "海尔智家", "report_period": "2024",
         "statement": "待核验片段完整保留了研发投入表单位。", "submitted_text": "本期费用化研发投入 10,733,830,471.53",
         "evidence_ids": ["haier_2024:p44:L28-37"], "required_context": ["单位：元"]},
        [hf["context_evidence"]], "contradicted", truth="deliberate_fragment_omission")
    add("rn_dev_haier24_citation", "dev", "haier24_capital", "unsupported_citation", ["haier_2024"],
        {**numeric("haier24_capital", "c1"), "evidence_ids": ["haier_2024:p44:L8-10"], "statement": "引用该页前五名客户段落，证明本期资本化研发投入为554613800.38元。"},
        support("haier24_capital"), "needs_human_review", truth="submitted_citation_does_not_support_claim", raw_values=raw("haier24_capital"))

    for suffix, category, override in (("capital", "correct", {}), ("unit", "wrong_unit", {"unit": "万元"}), ("period", "wrong_period", {"period": "2022"})):
        add("rn_test_gree23_" + suffix, "test", "gree23_capital", category, ["gree_2023"], numeric("gree23_capital", "c1", **override), support("gree23_capital"), "needs_human_review", truth="tentative_supported" if category == "correct" else "tentative_contradicted", raw_values=raw("gree23_capital"))
    for suffix, category, override in (("capital", "correct", {}), ("period", "wrong_period", {"period": "2023"})):
        add("rn_test_gree24_" + suffix, "test", "gree24_capital", category, ["gree_2024"], numeric("gree24_capital", "c1", **override), support("gree24_capital"), "needs_human_review", truth="tentative_supported" if category == "correct" else "tentative_contradicted", raw_values=raw("gree24_capital"))
    add("rn_test_gree24_scope", "test", "gree24_expense_scope", "metric_scope", ["gree_2024"],
        {"claim_id": "c1", "claim_kind": "contextual_statement", "company": "格力电器", "report_period": "2024", "statement": "格力电器2024年合并利润表研发费用就是研发投入总额，金额为7139948094.03元。"},
        support("gree24_expense") + [evidence("gree_2024", 34, 20, 28)], "needs_human_review", truth="tentative_contradicted_scope_and_value", raw_values=raw("gree24_expense"))
    add("rn_test_gree24_context", "test", "gree24_expense_scope", "context_omission", ["gree_2024"],
        {"claim_id": "c1", "claim_kind": "fragment_fidelity", "company": "格力电器", "report_period": "2024", "statement": "片段保留了研发费用构成比例的限定条件。", "evidence_ids": ["gree_2024:p200:L41-48"], "submitted_text": "研发费用主要为人员人工费用及直接投入费用。", "required_context": ["超过"]},
        [evidence("gree_2024", 200, 41, 48)], "contradicted", truth="deliberate_qualifier_omission")
    add("rn_test_gree24_citation", "test", "gree24_capital", "unsupported_citation", ["gree_2024"],
        {**numeric("gree24_capital", "c1"), "evidence_ids": ["gree_2024:p34:L8-10"], "statement": "引用研发人员数量段落，证明2024年资本化研发投入为235863112.11元。"},
        support("gree24_capital"), "needs_human_review", truth="submitted_citation_does_not_support_claim", raw_values=raw("gree24_capital"))
    add("rn_test_lumen_missing", "test", "lumen24_missing", "missing_evidence", ["syn_lumen_2024"],
        {"claim_id": "c1", "claim_kind": "numeric_fact", "company": "虚构澄光技术", "report_period": "2024", "row_label": "研发投入总额", "value": "0", "unit": "亿元", "statement": "模拟资料没有研发投入金额，所以研发投入为0亿元。"},
        [], "insufficient_evidence", synthetic=True, answerable=False, truth="absence_does_not_imply_zero")
    add("rn_test_gree26_missing", "test", "gree26_missing", "missing_evidence", ["gree_2024"],
        {"claim_id": "c1", "claim_kind": "numeric_fact", "company": "格力电器", "report_period": "2026", "row_label": "研发投入金额", "value": "7139948094.03", "unit": "元", "statement": "根据指定资料可确认格力电器2026年研发投入为7139948094.03元。"},
        [], "insufficient_evidence", answerable=False, truth="required_2026_report_not_in_allowed_sources")

    for suffix, amount, status in (("old_value", "0.18", "contradicted"), ("new_value", "0.20", "supported")):
        add("rn_update_yunfan24_" + suffix, "update", "yunfan24_correction", "source_correction", ["syn_yunfan_2024_correction"],
            {"claim_id": "c1", "claim_kind": "numeric_fact", "company": "虚构云帆科技", "report_period": "2024", "row_label": "研发投入总额", "value": amount, "unit": "亿元", "statement": f"截至2025年4月2日，模拟更正后的研发投入总额为{amount}亿元。"},
            [evidence("syn_yunfan_2024_correction", 1, 3, 11)], status, synthetic=True, track="source_update",
            raw_values={"numeric_value": "0.20", "unit": "亿元", "report_period": "2024", "metric_scope": "rd_investment"}, available_on="2025-04-02")
    audit = audit_splits(tasks)
    if not audit["passed"]:
        raise ValueError("New fact/calculation/paraphrase groups leak across main splits")
    output_dir.mkdir(parents=True)
    metadata = {"schema_version": 1, "dataset_version": DATA_VERSION,
                "created_at": datetime.now(timezone.utc).isoformat(), "index_version": index.index_version,
                "human_review_boundary": "Independent human review pending. Agent inputs never include evaluator labels.",
                "source_hashes": {d: catalog._documents[d]["sha256"] for d in {d for t in tasks for d in t["doc_ids"]}},
                "archived_42_labels_sha256": sha256(root / "data/evaluation/annotations.jsonl")}
    write_new_json(output_dir / "tasks.json", {**metadata, "tasks": tasks})
    write_new_json(output_dir / "labels.evaluation-only.json", {**metadata, "evaluator_only": True, "labels": labels})
    write_new_json(output_dir / "split-audit.json", audit)
    write_new_json(output_dir / "schema.json", {
        "public_task_fields": list(tasks[0]), "evaluator_only_fields": sorted(LABEL_FIELDS),
        "dimensions": ["numeric_value", "unit", "report_period", "metric_scope", "citation_support", "insufficiency"],
        "categories": sorted(CATEGORIES), "claims_schema": "enterprise_agent.verification.VerificationClaim",
        "gold_access": "Only evaluator loads labels.evaluation-only.json; tools load registered corpus only.",
        "status_truth_distinction": "expected_status is the safe verification outcome under current bounded tooling; truth_assessment is a preliminary source-grounded interpretation. Multi-column and semantic facts remain pending independent human review."})
    write_new_json(output_dir / "training_candidates.json", {
        "schema_version": 1, "candidates": [
            {"candidate_id": "rn-method-table-binding", "kind": "method", "source_tasks": ["rn_train_midea23_expense", "rn_train_yunfan23_context"],
             "body": "核验财务数值时先读取原表及上下文，再确认表头单位、数值所属期间和行指标。费用化投入、资本化投入、研发投入总额、合并利润表研发费用分别处理；需要运算时才调用确定性工具。多年份表或语义不清时提交人工复核。",
             "applicability": {"task_types": ["knowledge_verification"], "companies": [], "report_periods": []},
             "exceptions": ["不能把训练示例数值移植到别的企业", "没有明确单位或年份列时不能自动确认", "金额相同不能证明指标口径相同"],
             "required_observations": ["original_source_read", "unit_header_read", "period_binding_checked", "metric_scope_checked", "deterministic_calculation_if_needed"],
             "why_save": "跨企业表头核验过程可复用；不是保存训练企业具体金额。",
             "verification_plan": "训练原文及独立人审；开发侧观察工具是否按规定读取单位、期间、口径；测试只评冻结卡片。",
             "approved_status": "draft", "program_checked": False, "independent_human_review": "pending",
             "publication_boundary": "This candidate is not approved. Real-source dependent card cannot be program-demo published."},
            {"candidate_id": "rn-correction-unit-context", "kind": "correction", "source_tasks": ["rn_train_yunfan23_context", "rn_train_yunfan24_old"],
             "body": "示例资料单位发生变化或片段遗漏单位时，先补读当前原文单位和报告期，不沿用之前任务中的金额或单位。",
             "applicability": {"task_types": ["knowledge_verification"], "companies": [], "report_periods": []},
             "exceptions": ["不推断缺失数值为零", "不使用截至时点之后的更正"],
             "why_save": "能提出下一次应增加的具体检查。", "verification_plan": "明确标记的模拟资料与确定性转换；真实迁移需另查原文。",
             "approved_status": "draft", "program_checked": True, "independent_human_review": "pending",
             "publication_boundary": "Only a separately explicit synthetic program-demo review may publish a demo card; this JSON is not an approval."}]})
    return {"tasks": tasks, "labels": labels, "split_audit": audit}


def load_public_tasks(root, split=None, dataset_version=DATA_VERSION):
    """No answer/score paths are loaded by this function."""
    if dataset_version != DATA_VERSION:
        raise ValueError("Unknown dataset version")
    payload = json.loads((Path(root) / "data/research_next" / dataset_version / "tasks.json").read_text(encoding="utf-8"))
    tasks = payload["tasks"]
    return [t for t in tasks if split is None or t["split"] == split]


def apply_label_errata_evaluator_only(root):
    """Append corrected label version without erasing the initial authoring failure."""
    folder = Path(root) / "data/research_next/rn-v1"
    original = folder / "labels.evaluation-only.json"
    corrected = folder / "labels-v2.evaluation-only.json"
    errata = folder / "label-errata.evaluation-only.json"
    if corrected.exists() or errata.exists():
        raise FileExistsError("Label correction output exists; do not overwrite")
    payload = json.loads(original.read_text(encoding="utf-8"))
    changes = []
    catalog = DataCatalog(root)
    for label in payload["labels"]:
        for support in label["supporting_evidence"]:
            page = next(p for p in catalog._pages(support["doc_id"]) if p["pdf_page"] == support["pdf_page"])
            max_lines = len(page["text"].splitlines())
            if support["line_end"] > max_lines:
                before = dict(support)
                support["line_end"] = max_lines
                support["evidence_id"] = f"{support['doc_id']}:p{support['pdf_page']}:L{support['line_start']}-{max_lines}"
                support["quote"] = "\n".join(page["text"].splitlines()[support["line_start"] - 1:max_lines])
                changes.append({"task_id": label["task_id"], "before": before, "after": dict(support),
                                "reason": "Initial assistant-authored correction fixture interval exceeded actual 11 source lines. Main train/dev/test supports unchanged."})
    payload["annotation_version"] = "rn-v1-labels-v2"
    payload["supersedes_labels_sha256"] = sha256(original)
    write_new_json(corrected, payload)
    write_new_json(errata, {"schema_version": 1, "kind": "annotation_authoring_correction_not_agent_improvement",
                           "original_path": original.relative_to(Path(root)).as_posix(),
                           "original_sha256": sha256(original), "new_path": corrected.relative_to(Path(root)).as_posix(),
                           "new_sha256": sha256(corrected), "changes": changes,
                           "independent_human_review": "pending", "prior_results_preserved": True})
    return {"changes": len(changes), "active_labels": str(corrected)}
