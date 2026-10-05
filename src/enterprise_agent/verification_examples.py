"""Public verification requests built from corpus evidence, never scoring labels."""

from __future__ import annotations

import copy

def load_verification_examples(root, index=None):
    """Construct six bounded requests; no expected outcome is sent to the model.

    The intentionally changed claims concern fictional fixtures only. The correct
    example also uses a fixture, so the table's one value column can be checked
    deterministically without claiming reliable recovery of complex PDF tables.
    """
    from enterprise_agent.retrieval import EvidenceIndex

    index = index or EvidenceIndex(root)
    index.assert_current()
    selected = {}
    for chunk in index.chunks:
        if chunk["doc_id"] in {"syn_yunfan_2023", "syn_lumen_2024"}:
            selected.setdefault(chunk["doc_id"], chunk)
    if set(selected) != {"syn_yunfan_2023", "syn_lumen_2024"}:
        raise ValueError("Registered fictional fixtures are unavailable")
    source = selected["syn_yunfan_2023"]
    missing = selected["syn_lumen_2024"]
    base = {
        "claim_id": "correct_content", "statement": "虚构云帆科技2023年度合并范围研发投入总额为1500万元。",
        "claim_kind": "numeric_fact", "company": source["company"],
        "report_period": source["report_period"], "source_version": source["source_version"],
        "evidence_ids": [source["evidence_id"]], "row_label": "研发投入总额",
        "value": "1500", "unit": "万元",
    }
    examples = []

    def add(identifier, label, claim, *, simulated=False, doc_id="syn_yunfan_2023", notice=""):
        value = copy.deepcopy(claim)
        value["claim_id"] = identifier
        examples.append({"id": identifier, "label": label, "is_simulated_error": simulated,
                         "claim": value, "doc_ids": [doc_id], "notice": notice,
                         "basis": "输入来自已登记的虚构资料和当前索引；结果由实际核验工具另行确定。"})

    add("correct_content", "正确内容（虚构资料）", base)
    unit = {**base, "statement": "虚构云帆科技2023年度研发投入总额为1500亿元。", "unit": "亿元"}
    add("wrong_unit", "错误单位（人为模拟错误）", unit, simulated=True,
        notice="仅将待核验说法的单位改为亿元；原始资料和索引没有修改。")
    period = {**base, "statement": "这份资料证明虚构云帆科技2024年度研发投入总额为1500万元。",
              "report_period": "2024"}
    add("wrong_period", "错误报告期（人为模拟错误）", period, simulated=True,
        notice="将待核验说法标为2024，引用仍指向2023资料；原始资料没有修改。")
    omitted = "\n".join(line for line in source["raw_text"].splitlines()
                         if not line.startswith(("指标口径：", "说明：")))
    fragment = {**base, "claim_kind": "fragment_fidelity",
                "statement": "这个待入库片段完整保留了原文指标口径及研发投入包含范围。",
                "submitted_text": omitted,
                "required_context": ["合并范围", "费用化和资本化部分"]}
    add("context_omission", "切分遗漏限定条件（人为模拟错误）", fragment, simulated=True,
        notice="待入库文本删除口径和说明行，仅作为候选文本输入；现有索引未改动。")
    unsupported = {**base, "statement": "引用的表格证明虚构云帆科技2023年度净利润为1500万元。",
                   "row_label": "净利润"}
    add("unsupported_citation", "引用不支持说法（人为模拟错误）", unsupported, simulated=True,
        notice="把研发投入表格引用用于净利润说法；这不是虚构企业的正式披露。")
    lacking = {**base, "statement": "虚构澄光技术2024年度研发投入总额为0亿元，待核验。",
               "company": missing["company"], "report_period": missing["report_period"],
               "source_version": missing["source_version"], "evidence_ids": [missing["evidence_id"]],
               "value": "0", "unit": "亿元"}
    add("insufficient_evidence", "证据不足（虚构资料，零值说法人为设置）", lacking,
        simulated=True, doc_id="syn_lumen_2024",
        notice="资料的研发金额未提供；待核验的零值是人为设置的说法，不是披露数值。")
    return examples
