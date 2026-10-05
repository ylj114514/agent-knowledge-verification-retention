"""Independent v2 execution scoring: contract fixtures, not online results."""

from copy import deepcopy
import json

from enterprise_agent.knowledge_usage_v2 import bind_method_contract, score_method_usage


def card():
    return {"knowledge_id": "method_unit", "version": 2, "kind": "method", "status": "published",
            "conditions": {"companies": [], "report_periods": [],
                           "task_types": ["knowledge_verification"], "metrics": []},
            "dependencies": [{"doc_id": "example_a", "source_version": "ha",
                              "dependency_kind": "illustrative"}]}


def context():
    return {"companies": ["企业B"], "report_periods": ["2024"],
            "task_types": ["knowledge_verification"], "metrics": ["rd_investment"],
            "doc_ids": ["current_b"], "available_on": "2025-05-01"}


def contract():
    return {"schema_version": "method-execution-v2", "contract_id": "unit-period-scope-v2",
            "knowledge_id": "method_unit", "knowledge_version": 2,
            "review": {"status": "reviewed", "mode": "developer_check",
                       "reason": "Exact original-text and deterministic-tool contract, independent human review pending"},
            "steps": [{"step_id": "original", "kind": "read_original", "claim_id": "rd"},
                      {"step_id": "header", "kind": "header_unit", "claim_id": "rd",
                       "row_labels": ["研发投入"], "units": ["万元"], "after": ["original"]},
                      {"step_id": "period", "kind": "check_period", "claim_id": "rd", "after": ["header"]},
                      {"step_id": "scope", "kind": "check_metric", "claim_id": "rd",
                       "row_labels": ["研发投入"], "required_context": ["包括费用化与资本化投入"],
                       "after": ["period"]},
                      {"step_id": "calculate", "kind": "calculate", "operation": "percentage",
                       "operand_claim_ids": ["rd", "revenue"], "unit": "万元", "after": ["scope"]}]}


def observations():
    source = {"ok": True, "doc_id": "current_b", "source_version": "hb", "company": "企业B",
              "report_period": "2024", "pdf_page": 1, "line_start": 1,
              "source_file_hash_verified": True, "evidence_id": "original_b",
              "raw_text": "企业B2024年度\n单位：万元\n研发投入 200\n口径：包括费用化与资本化投入。\n营业收入 1000"}
    result = [{"name": "read_source_page", "event_id": 2, "result": source}]
    for event_id, claim_id, label, amount, line_number in [(3, "rd", "研发投入", "200", 3),
                                                          (4, "revenue", "营业收入", "1000", 5)]:
        check = {"ok": True, "claim_id": claim_id, "status": "supported",
                 "claim": {"claim_kind": "numeric_fact", "company": "企业B", "report_period": "2024",
                           "row_label": label, "value": amount, "unit": "万元",
                           "required_context": ["包括费用化与资本化投入"]},
                 "checked_fields": ["company", "report_period", "source_version", "row_label",
                                    "value", "unit", "required_context"],
                 "evidence": [source], "evidence_ids": ["original_b"],
                 "observed_value": amount, "observed_unit": "万元",
                 "observed_row": {"doc_id": "current_b", "pdf_page": 1,
                                  "line_number": line_number, "line": f"{label} {amount}"},
                 "period_binding": {"years": ["2024"], "heading": "企业B2024年度"}}
        result.append({"name": "check_claim", "event_id": event_id, "result": check})
    result.append({"name": "calculate", "event_id": 5,
                   "result": {"ok": True, "operation": "percentage", "operands": ["200", "1000"],
                              "input_unit": "万元", "unit": "%", "result": "20",
                              "evidence_ids": ["original_b"], "decimal_places": None}})
    return result


def score(*, rows=None, memory=None, rules=None, task=None, read_event_id=1):
    return score_method_usage(card() if memory is None else memory,
                               observations() if rows is None else rows, read_event_id,
                               context() if task is None else task, contract() if rules is None else rules)


def test_all_exact_steps_match_and_causality_remains_unestablished():
    result = score()
    assert result["outcome"] == "correct_execution"
    assert result["coverage"] == {"required_steps": 5, "matched_steps": 5, "ratio": 1.0}
    assert result["tool_event_ids"] == [2, 3, 4, 5]
    assert result["causal_attribution"] == "not_established"
    assert result["preliminary"] and result["independent_human_review"] == "pending"


def test_no_knowledge_and_read_only_are_distinct():
    assert score_method_usage(None, observations(), None, context(), None)["outcome"] == "no_applicable_knowledge"
    assert score(rows=[])["outcome"] == "found_not_used"


def test_arbitrary_calculate_and_check_do_not_prove_method_adoption():
    result = score(rows=[{"name": "calculate", "event_id": 2,
                          "result": {"ok": True, "operation": "add", "operands": ["1", "2"], "result": "3"}},
                         {"name": "check_claim", "event_id": 3,
                          "result": {"ok": True, "claim_id": "another_claim", "status": "supported"}}])
    assert result["outcome"] == "found_not_used"
    assert result["coverage"]["matched_steps"] == 0


def test_sources_must_be_original_hash_checked_and_in_current_task():
    for field, value in [("source_file_hash_verified", False), ("doc_id", "example_a")]:
        rows = observations()
        rows[0]["result"][field] = value
        assert score(rows=rows)["outcome"] == "found_not_used"


def test_wrong_unit_header_missing_scope_and_wrong_period_are_not_passes():
    rows = observations()
    rows[0]["result"]["raw_text"] = rows[0]["result"]["raw_text"].replace("单位：万元", "单位：亿元")
    assert score(rows=rows)["outcome"] == "found_not_used"
    rows = observations()
    rows[1]["result"]["claim"]["required_context"] = []
    assert score(rows=rows)["coverage"]["matched_steps"] == 3
    rows = observations()
    rows[1]["result"]["period_binding"]["years"] = ["2023"]
    assert score(rows=rows)["coverage"]["matched_steps"] == 2


def test_known_wrong_claim_year_can_be_correctly_detected_by_method():
    rows = observations()
    rows[1]["result"]["claim"]["report_period"] = "2023"
    rows[1]["result"].update(status="contradicted", issue_types=["company_or_period_mismatch"])
    rules = contract()
    rules["steps"] = rules["steps"][:3]
    assert score(rows=rows, rules=rules)["outcome"] == "correct_execution"


def test_calculation_requires_ordered_source_bound_operands():
    for field, value in [("operands", ["1000", "200"]), ("input_unit", "亿元"),
                         ("result", "21"), ("evidence_ids", [])]:
        rows = observations()
        rows[-1]["result"][field] = value
        result = score(rows=rows)
        assert result["outcome"] == "found_not_used"
        assert result["coverage"]["matched_steps"] == 4


def test_steps_before_knowledge_read_cannot_count():
    assert score(read_event_id=5)["outcome"] == "found_not_used"
    rows = observations()
    rows[-1]["event_id"] = 2  # Before the bound amount checks.
    assert score(rows=rows)["coverage"]["matched_steps"] == 4


def test_contract_version_unknown_or_pending_semantics_require_review():
    rules = contract()
    rules["knowledge_version"] = 1
    assert score(rules=rules)["outcome"] == "needs_human_review"
    rules = contract()
    rules["review"]["status"] = "pending"
    assert score(rules=rules)["outcome"] == "needs_human_review"
    rules = contract()
    rules["semantic_review_required"] = True
    assert score(rules=rules)["outcome"] == "needs_human_review"


def test_model_adoption_claim_cannot_prove_misuse():
    memory = card()
    memory["conditions"]["companies"] = ["企业A"]
    rows = observations() + [{"name": "model_says_used", "event_id": 6,
                              "result": {"ok": True, "knowledge_id": "method_unit", "used": True}}]
    assert score(memory=memory, rows=rows)["outcome"] == "needs_human_review"


def test_explicit_trusted_program_checkpoint_exposes_inapplicable_adoption():
    memory = card()
    memory["conditions"]["companies"] = ["企业A"]
    rows = [{"name": "apply_knowledge", "event_id": 2, "event_type": "knowledge_application",
             "result": {"ok": True, "origin": "trusted_program_checkpoint",
                        "knowledge_id": "method_unit", "version": 2}}]
    assert score(memory=memory, rows=rows)["outcome"] == "misused_inapplicable"
    rows[0]["result"]["origin"] = "model_claim"
    assert score(memory=memory, rows=rows)["outcome"] == "needs_human_review"


def test_raw_audit_json_columns_score_like_decoded_exports():
    rows = deepcopy(observations())
    for row in rows:
        row["result"] = json.dumps(row["result"], ensure_ascii=False)
        row["arguments"] = "{}"
        row["event_type"] = "tool"
    assert score(rows=rows)["outcome"] == "correct_execution"


def test_complex_multi_year_heading_retains_human_review_boundary():
    rows = observations()
    rows[1]["result"]["period_binding"]["years"] = ["2024", "2023"]
    rules = contract()
    rules["semantic_review_required"] = True
    assert score(rows=rows, rules=rules)["outcome"] == "needs_human_review"


def test_public_claim_binding_does_not_use_gold_or_claimed_amount():
    template = contract()
    for step in template["steps"][:-1]:
        step["claim_id"] = "$current_numeric_claim"
    public_claim = {"claim_id": "rd", "row_label": "研发投入", "value": "incorrect_claim_amount",
                    "required_context": ["包括费用化与资本化投入"], "standard_answer": "forbidden_gold"}
    bound = bind_method_contract(template, public_claim)
    assert bound["steps"][0]["claim_id"] == "rd"
    assert "incorrect_claim_amount" not in str(bound)
    assert "forbidden_gold" not in str(bound)
    missing_scope = bind_method_contract(template, {"claim_id": "rd", "row_label": "研发投入"})
    assert missing_scope["semantic_review_required"] is True
