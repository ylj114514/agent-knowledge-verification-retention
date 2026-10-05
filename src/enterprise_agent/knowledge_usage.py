"""Conservative reuse observations; model self-reports are never proof of use."""

from enterprise_agent.tools import number

_METRIC_ROWS = {
    "rd_investment": {"研发投入", "研发投入总额", "研发投入合计", "研发投入总金额"},
    "revenue": {"营业收入"}, "rd_expense": {"研发费用"},
}
_READ_TOOLS = {"read_source_page", "read_evidence_context", "read_evidence", "read_document_fragment"}
_FACT_FIELDS = {"company", "report_period", "row_label", "value", "unit", "source_version"}


def classify_knowledge_use(card, observations, read_event_id, execution_mode):
    """Observe later evidence checks, without claiming memory caused the action."""
    later = [row for row in observations if row.get("event_id", 0) > read_event_id
             and row.get("result", {}).get("ok") is True]
    checks = {"execution_mode": execution_mode,
              "classifier": "post_read_structured_fact_reverification_v1",
              "causal_attribution": "not_established", "matched_check_ids": [],
              "verified_fields": [], "source_evidence_pairs": []}
    fact = card.get("fact") or {}
    required = {"company", "report_period", "metric", "value", "unit"}
    if card.get("kind") not in {"fact", "correction"} or not required.issubset(fact) or any(
            fact[key] is None for key in required):
        inspected = [row for row in later if row["name"] in {"check_claim", "calculate", "convert_unit"}]
        return {"outcome": "needs_review" if inspected else "not_used", "checks": checks,
                "tool_event_ids": [row["event_id"] for row in inspected],
                "reason": "观察到后续实际检查；方法或纠错经验的自由语义及采用因果仍需人审" if inspected else
                          "只有知识检索，未观察到后续可验证的相关检查；模型声称使用不作证明"}
    dependencies = {(row.get("doc_id"), row.get("source_version"))
                    for row in card.get("dependencies", [])}
    for row in later:
        result = row["result"]
        claim = result.get("claim") or {}
        if row["name"] != "check_claim" or claim.get("claim_kind") != "numeric_fact":
            continue
        rows = _METRIC_ROWS.get(fact["metric"], {fact["metric"]})
        try:
            same_fields = (claim.get("company") == fact["company"]
                           and claim.get("report_period") == fact["report_period"]
                           and claim.get("row_label") in rows and claim.get("unit") == fact["unit"]
                           and number(claim.get("value")) == number(fact["value"]))
        except (ValueError, TypeError):
            same_fields = False
        if not same_fields or not _FACT_FIELDS.issubset(result.get("checked_fields", [])):
            continue
        pairs = {(item.get("doc_id"), item.get("source_version") or item.get("sha256"))
                 for item in result.get("evidence", [])}
        reads = [item for item in later if item["name"] in _READ_TOOLS and
                 (item["result"].get("doc_id"), item["result"].get("source_version") or
                  item["result"].get("sha256")) in pairs and item["event_id"] < row["event_id"]]
        checks.update(matched_check_ids=[result.get("check_id")],
                      source_evidence_pairs=[{"doc_id": doc, "source_version": version}
                                             for doc, version in sorted(pairs, key=lambda pair:
                                                                        (str(pair[0] or ""), str(pair[1] or "")))],
                      verified_fields=sorted(_FACT_FIELDS))
        event_ids = [item["event_id"] for item in reads] + [row["event_id"]]
        if not dependencies or not pairs or not pairs.issubset(dependencies) or not reads:
            return {"outcome": "needs_review", "checks": checks, "tool_event_ids": event_ids,
                    "reason": "结构化字段相符，但当前来源版本或检索后的原文读取不足；不确认为复用"}
        if result.get("status") == "supported":
            return {"outcome": "used_verified", "checks": checks, "tool_event_ids": event_ids,
                    "reason": "知识读取后，观察到相同结构化字段按同版本原文再次核验；仅这些字段可验证，未建立采用因果"}
        return {"outcome": "rejected_inapplicable" if result.get("status") == "contradicted" else "needs_review",
                "checks": checks, "tool_event_ids": event_ids,
                "reason": "当前实际检查与卡片字段冲突，不能采用" if result.get("status") == "contradicted" else
                          "当前实际检查不足或存在复杂表格，需人工复核，未升级为支持"}
    return {"outcome": "not_used", "checks": checks, "tool_event_ids": [],
            "reason": "未观察到检索后对卡片同字段和同来源版本的实际检查；不采信模型使用声明"}
