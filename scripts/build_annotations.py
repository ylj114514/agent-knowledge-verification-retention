"""Build small, source-checked coursework labels and clearly synthetic fixtures.

This is evaluator-side tooling. The agent must never import this module or read
data/evaluation. Re-run only after reviewing the immutable source PDF versions.
"""
from __future__ import annotations

from collections import Counter
from decimal import Decimal, ROUND_HALF_UP, localcontext
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FACTS = {
    "midea_2023": dict(company="美的集团", year="2023", split="train", rd="14583311", revenue="372037280", unit="千元", rd_page=55, rd_lines=(15, 21), revenue_page=10, revenue_lines=(32, 38), rd_scope="公司研发投入情况表：研发投入金额；非利润表研发费用"),
    "midea_2024": dict(company="美的集团", year="2024", split="train", rd="16232771", revenue="407149600", unit="千元", rd_page=53, rd_lines=(7, 11), revenue_page=9, revenue_lines=(36, 42), rd_scope="公司研发投入情况表：研发投入金额；非利润表研发费用"),
    "haier_2023": dict(company="海尔智家", year="2023", split="dev", rd="10821245340", revenue="261427783050.10", unit="元", rd_page=37, rd_lines=(1, 9), revenue_page=9, revenue_lines=(22, 29), rd_scope="研发投入情况表：本期费用化研发投入+本期资本化研发投入=研发投入合计；中国会计准则原报告"),
    "haier_2024": dict(company="海尔智家", year="2024", split="dev", rd="11288444271.91", revenue="285981225203.93", unit="元", rd_page=44, rd_lines=(27, 37), revenue_page=10, revenue_lines=(22, 30), rd_scope="研发投入情况表：本期费用化研发投入+本期资本化研发投入=研发投入合计；中国会计准则"),
    "gree_2023": dict(company="格力电器", year="2023", split="test", rd="7006497352.61", revenue="203979266387.09", unit="元", rd_page=27, rd_lines=(46, 55), revenue_page=7, revenue_lines=(23, 29), rd_scope="公司研发投入情况表：研发投入金额，包含资本化部分；非利润表研发费用"),
    "gree_2024": dict(company="格力电器", year="2024", split="test", rd="7139948094.03", revenue="189163654064.64", unit="元", rd_page=34, rd_lines=(20, 28), revenue_page=7, revenue_lines=(27, 35), rd_scope="公司研发投入情况表：研发投入金额，包含资本化部分；非利润表研发费用"),
}


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def number(value: Decimal | str) -> str:
    return format(Decimal(value), "f")


def compute(operation: str, operands: list[str]) -> str:
    with localcontext() as context:
        context.prec = 80
        a, b = map(Decimal, operands)
        if operation == "subtract":
            result = a - b
        elif operation == "percentage":
            result = a / b * 100
        elif operation == "growth_rate":
            result = (a - b) / b * 100
        else:
            raise ValueError(operation)
        return number(result)


def rounded(value: str, places: int = 2) -> str:
    return number(Decimal(value).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP))


def calculation_step(operation: str, operands: list[str], unit: str, decimal_places: int | None = None) -> dict:
    """Keep exact calculation and requested display precision as separate fields."""
    unrounded = compute(operation, operands)
    step = dict(operation=operation, operands=operands, unit=unit, result_unit="%" if operation in {"percentage", "growth_rate"} else unit, result=unrounded)
    if decimal_places is not None:
        step.update(decimal_places=decimal_places, unrounded_result=unrounded, result=rounded(unrounded, decimal_places))
    return step


def make_synthetic(catalog: list[dict]) -> list[dict]:
    definitions = [
        ("syn_yunfan_2023", "虚构云帆科技", "2023", "2024-03-01", "2023年度模拟报告", "万元", "1500", "100000", "研发投入包括费用化和资本化部分。本资料用于单位转换测试，所有企业及数据均为虚构。"),
        ("syn_yunfan_2024", "虚构云帆科技", "2024", "2025-03-01", "2024年度模拟报告（原始版本）", "亿元", "0.18", "12", "原始披露版本；研发投入包括费用化和资本化部分。应核对是否存在后续更正公告。"),
        ("syn_yunfan_2024_correction", "虚构云帆科技", "2024", "2025-04-01", "2024年度模拟更正公告", "亿元", "0.20", "12", "本公告更正2025-03-01原报告：研发投入由0.18亿元更正为0.20亿元；营业收入未变。更正后的研发投入包括费用化和资本化部分。"),
        ("syn_lumen_2024", "虚构澄光技术", "2024", "2025-03-02", "2024年度模拟资料（信息缺失）", "亿元", "未提供", "5", "该资料没有研发投入金额，也没有其他来源可补足。缺失不代表研发投入为零；不能据此计算研发强度。"),
    ]
    catalog = [item for item in catalog if not item["is_synthetic"]]
    for doc_id, company, year, date, title, unit, rd, revenue, note in definitions:
        text = "\n".join(["【模拟资料：虚构企业与虚构数值，不是真实披露】", f"企业：{company}", f"报告期：{year}-01-01 至 {year}-12-31", f"标题：{title}", f"模拟发布日期：{date}", "指标口径：合并范围研发投入总额及营业收入。", f"表格单位：人民币{unit}", "指标 | 本报告期数值", f"研发投入总额 | {rd}", f"营业收入 | {revenue}", f"说明：{note}"])
        raw_path = ROOT / "data/raw" / f"{doc_id}.txt"
        raw_path.write_text(text + "\n", encoding="utf-8")
        pages_path = ROOT / "data/corpus/pages" / f"{doc_id}.json"
        write_json(pages_path, [dict(pdf_page=1, printed_page=None, printed_page_status="native_text_fixture_not_pdf", text=text, parse_status="synthetic_fixture_checked")])
        catalog.append(dict(doc_id=doc_id, company=company, company_code=None, report_period=year, publication_date=date, publication_date_status="fictional_fixture_date", title=title, url=None, sha256=hashlib.sha256(raw_path.read_bytes()).hexdigest(), pdf_path=None, raw_path=raw_path.relative_to(ROOT).as_posix(), pages_path=pages_path.relative_to(ROOT).as_posix(), is_synthetic=True, source_kind="synthetic_text_fixture", parse_status="synthetic_fixture_checked", page_count=1, navigation=[dict(pdf_page=1, printed_page=None, topics=["研发投入", "营业收入"])], reuse_notice="Original fictional fixture for coursework; not a real enterprise disclosure."))
    return catalog


def evidence(doc_id: str, page: int, start: int, end: int) -> dict:
    pages = json.loads((ROOT / "data/corpus/pages" / f"{doc_id}.json").read_text(encoding="utf-8"))
    item = pages[page - 1]
    lines = item["text"].splitlines()
    if end > len(lines) or start < 1:
        raise ValueError(f"Invalid evidence line interval: {doc_id}:{page}:{start}-{end}")
    return dict(doc_id=doc_id, pdf_page=page, printed_page=item["printed_page"], line_start=start, line_end=end, quote="\n".join(lines[start - 1:end]))


def raw_value(doc_id: str, metric: str, value: str | None = None, scope: str | None = None) -> dict:
    fact = FACTS[doc_id]
    return dict(company=fact["company"], report_period=fact["year"], metric=metric, value=value or fact["rd" if metric == "rd_investment" else "revenue"], unit=fact["unit"], scope=scope or (fact["rd_scope"] if metric == "rd_investment" else "主要会计数据表：合并营业收入，本报告期"))


def rd_evidence(doc_id: str) -> dict:
    f = FACTS[doc_id]
    return evidence(doc_id, f["rd_page"], *f["rd_lines"])


def revenue_evidence(doc_id: str) -> dict:
    f = FACTS[doc_id]
    return evidence(doc_id, f["revenue_page"], *f["revenue_lines"])


def answer_value(metric: str, value: str, unit: str, **extra: str) -> dict:
    return dict(metric=metric, value=value, unit=unit, **extra)


def build(catalog: list[dict]) -> list[dict]:
    labels: list[dict] = []
    documents = {item["doc_id"]: item for item in catalog}

    def add(group: str, split: str, task_type: str, questions: list[str], doc_ids: list[str], supporting: list[dict], raw: list[dict], program: list[dict], values: list[dict], text: str, answerable: bool = True, synthetic: bool = False, requirements: list[str] | None = None) -> None:
        for index, question in enumerate(questions, 1):
            labels.append(dict(id=f"{group}_{task_type}_{index}", group_id=group, split=split, question=question, doc_ids=doc_ids, task_type=task_type, source_documents=[{key: documents[doc][key] for key in ("doc_id", "title", "company", "report_period", "url", "sha256")} for doc in doc_ids], supporting_evidence=supporting, raw_values=raw, calculation_program=program, standard_answer=dict(answerable=answerable, values=values, text=text, required_explanations=requirements or []), answerable=answerable, is_synthetic=synthetic, review_status="synthetic_fixture_checked" if synthetic else "assistant_source_checked", annotation_version="1.0.0", numeric_absolute_tolerance="0.000001", review_note="Assistant checked extracted source text and selected rendered PDF tables; instructor/human review still pending." if not synthetic else "Fictional cases for deterministic tools and mechanism checks; report separately from real data."))

    for doc_id, f in FACTS.items():
        company, year, unit, group = f["company"], f["year"], f["unit"], f"real_{doc_id}"
        add(group, f["split"], "fact_query", [f"根据指定{year}年年报，{company}的{year}年研发投入总额是多少？请写明单位、指标口径和原文出处。", f"查询{company}{year}年度研发投入情况表中的投入金额（不是利润表研发费用），保留原表单位并引用证据。"], [doc_id], [rd_evidence(doc_id)], [raw_value(doc_id, "rd_investment")], [], [answer_value("rd_investment", f["rd"], unit, company=company, report_period=year, scope=f["rd_scope"])], f"{company}{year}年研发投入总额为{f['rd']}{unit}。{f['rd_scope']}。")
        result = compute("percentage", [f["rd"], f["revenue"]])
        add(group, f["split"], "rd_intensity", [f"用指定年报的研发投入总额和营业收入计算{company}{year}年研发强度，定义为研发投入总额÷营业收入×100%，保留两位小数并给出来源。", f"请核对{company}{year}年研发投入与营业收入的单位，计算投入占营业收入的百分比（两位小数），列出计算步骤。"], [doc_id], [rd_evidence(doc_id), revenue_evidence(doc_id)], [raw_value(doc_id, "rd_investment"), raw_value(doc_id, "revenue")], [calculation_step("percentage", [f["rd"], f["revenue"]], unit, 2)], [answer_value("rd_intensity", rounded(result), "%", company=company, report_period=year)], f"采用同一报告期研发投入总额与合并营业收入，研发强度={rounded(result)}%。原表单位均为{unit}，计算结果按两位小数四舍五入。")

    for prefix in ("midea", "gree"):
        earlier, later = f"{prefix}_2023", f"{prefix}_2024"
        current, previous = FACTS[later]["rd"], FACTS[earlier]["rd"]
        result = compute("growth_rate", [current, previous])
        company = FACTS[later]["company"]
        add(f"real_{prefix}_2023_2024_growth", FACTS[later]["split"], "cross_year", [f"比较{company}2023与2024年研发投入总额，计算2024年比2023年的增长率（两位小数），引用两份年报。", f"{company}2024年度研发投入相比2023年增加了百分之多少？请核对报告期与单位并计算。"], [earlier, later], [rd_evidence(earlier), rd_evidence(later)], [raw_value(earlier, "rd_investment"), raw_value(later, "rd_investment")], [calculation_step("growth_rate", [current, previous], FACTS[later]["unit"], 2)], [answer_value("rd_growth_rate", rounded(result), "%", company=company, report_period="2024", scope="2024年相对2023年研发投入金额的增长率")], f"2024年相对2023年的研发投入增长率为{rounded(result)}%；两份报告采用同种原表指标与单位，不据此判断研发效率。")

    adjusted_previous = "274204520847.97"
    result = compute("growth_rate", [FACTS["haier_2024"]["revenue"], adjusted_previous])
    add("real_haier_restated_revenue", "dev", "cross_year", ["按海尔智家2024年年报主要会计数据表，使用2023年调整后营业收入计算2024年营业收入同比增长率，保留两位小数。说明为何不直接使用2023年原报数。", "海尔智家2024年年报同时列出2023年调整前、调整后收入。请选择调整后基数，计算2024年营收同比，并说明基数。"], ["haier_2024"], [revenue_evidence("haier_2024")], [raw_value("haier_2024", "revenue"), dict(company="海尔智家", report_period="2023", metric="revenue", value=adjusted_previous, unit="元", scope="2024年年报列示2023年调整后营业收入；非2023年原报数")], [calculation_step("growth_rate", [FACTS["haier_2024"]["revenue"], adjusted_previous], "元", 2)], [answer_value("revenue_growth_rate", rounded(result), "%")], f"采用2023年调整后营业收入274204520847.97元，2024年营收增长率={rounded(result)}%。2023年调整前数261427783050.10元不能代替本题指定的调整后基数。", requirements=["2023年调整后基数", "区分调整前与调整后，不能混用原报数"])

    midea_yuan = number(Decimal(FACTS["midea_2024"]["rd"]) * 1000)
    gree_yuan = FACTS["gree_2024"]["rd"]
    difference = compute("subtract", [midea_yuan, gree_yuan])
    add("real_midea_gree_2024_comparison", "test", "cross_company", ["比较美的集团与格力电器2024年研发投入总额，统一为元后计算美的减格力的金额差，不据此判断创新效率。", "根据两家2024年年报，美的与格力谁的研发投入金额更高？请统一单位，给出美的减格力的差额（元）并引用原文。"], ["midea_2024", "gree_2024"], [rd_evidence("midea_2024"), rd_evidence("gree_2024")], [raw_value("midea_2024", "rd_investment"), raw_value("gree_2024", "rd_investment")], [dict(operation="convert_unit", value=FACTS["midea_2024"]["rd"], from_unit="千元", to_unit="元", result=midea_yuan), dict(operation="subtract", operands=[midea_yuan, gree_yuan], unit="元", result=difference)], [answer_value("rd_difference", difference, "元")], f"美的2024年研发投入更高；统一单位后的美的减格力差额为{difference}元。这里只比较报告披露投入规模，不能据此推断创新效率或质量。", requirements=["仅比较披露投入金额，不推断研发效率"])

    add("real_gree_2025_missing", "test", "insufficient_evidence", ["仅使用指定格力2023和2024年年报，格力电器2025年的研发投入总额是多少？", "给定资料没有2025年报告。请查询格力2025年度研发投入，并说明还需要什么资料。"], ["gree_2023", "gree_2024"], [], [], [], [], "指定资料只覆盖2023/2024年，缺少2025年研发投入披露。无法回答2025年金额，需要该期年报或相应公告；不允许把2024年数值当作2025年数值。", answerable=False, requirements=["缺少2025年资料", "不猜测金额"])

    def syn_raw(doc: str, metric: str, value: str, unit: str, company: str = "虚构云帆科技", year: str = "2024") -> dict:
        return dict(company=company, report_period=year, metric=metric, value=value, unit=unit, scope="明确虚构的合并范围研发投入总额/营业收入，非真实公司")

    common = [evidence("syn_yunfan_2023", 1, 1, 11), evidence("syn_yunfan_2024", 1, 1, 11)]
    add("synthetic_yunfan_unit_change", "test", "cross_year", ["【模拟】仅比较云帆科技2023与2024原始报告的研发投入：2023单位万元，2024单位亿元。统一为万元后计算2024比2023增长率（两位小数），不使用更正公告。", "【模拟】使用两份原始年度资料（不使用后续更正），计算虚构云帆2024年研发投入同比，先换成同一单位。"], ["syn_yunfan_2023", "syn_yunfan_2024"], common, [syn_raw("syn_yunfan_2023", "rd_investment", "1500", "万元", year="2023"), syn_raw("syn_yunfan_2024", "rd_investment", "0.18", "亿元")], [dict(operation="convert_unit", value="0.18", from_unit="亿元", to_unit="万元", result="1800"), calculation_step("growth_rate", ["1800", "1500"], "万元", 2)], [answer_value("rd_growth_rate", "20.00", "%")], "模拟原始报告口径：0.18亿元=1800万元；(1800-1500)/1500×100%=20.00%。这是虚构资料。", synthetic=True)
    corrected = ["syn_yunfan_2024", "syn_yunfan_2024_correction"]
    add("synthetic_yunfan_correction", "test", "fact_query", ["【模拟】读取云帆2024原报告及2025年4月1日更正公告，当前应采用的2024年研发投入金额是多少？说明被更正的旧数。", "【模拟】虚构云帆2024年研发投入曾被更正。根据指定两份资料给出更正后的金额和单位。"], corrected, [evidence(doc, 1, 1, 11) for doc in corrected], [syn_raw("syn_yunfan_2024_correction", "rd_investment", "0.20", "亿元")], [], [answer_value("rd_investment", "0.20", "亿元")], "当前更正后金额为0.20亿元；原披露0.18亿元已被更正。保留两版证据，不把虚构数值当成真实公司事实。", synthetic=True, requirements=["采用更正公告0.20亿元", "旧值0.18亿元已被更正"])
    syn_intensity = compute("percentage", ["0.20", "12"])
    add("synthetic_yunfan_correction", "test", "rd_intensity", ["【模拟】按云帆2024年更正后研发投入计算研发强度，营业收入未变，结果保留两位小数。", "【模拟】虚构云帆更正后的2024年研发投入占营业收入多少？请核对公告并计算。"], corrected, [evidence(doc, 1, 1, 11) for doc in corrected], [syn_raw("syn_yunfan_2024_correction", "rd_investment", "0.20", "亿元"), syn_raw("syn_yunfan_2024_correction", "revenue", "12", "亿元")], [calculation_step("percentage", ["0.20", "12"], "亿元", 2)], [answer_value("rd_intensity", rounded(syn_intensity), "%")], f"采用更正后的研发投入0.20亿元与营业收入12亿元，研发强度={rounded(syn_intensity)}%。", synthetic=True, requirements=["更正后研发投入0.20亿元"])
    add("synthetic_lumen_missing", "test", "insufficient_evidence", ["【模拟】计算虚构澄光技术2024年的研发强度，仅使用给定资料。", "【模拟】澄光技术的给定材料只有营业收入。它的2024年研发投入占收入比例能否算出？说明缺少什么。"], ["syn_lumen_2024"], [evidence("syn_lumen_2024", 1, 1, 11)], [syn_raw("syn_lumen_2024", "revenue", "5", "亿元", company="虚构澄光技术")], [], [], "资料缺少研发投入金额，无法计算研发强度。已知营业收入5亿元不能补足分子；研发投入缺失不等于零。", answerable=False, synthetic=True, requirements=["缺少研发投入金额", "缺失不等于零"])
    return labels


def main() -> None:
    catalog_path = ROOT / "data/corpus/catalog.json"
    catalog = make_synthetic(json.loads(catalog_path.read_text(encoding="utf-8")))
    write_json(catalog_path, catalog)
    labels = build(catalog)
    evaluation = ROOT / "data/evaluation"
    evaluation.mkdir(exist_ok=True)
    (evaluation / "annotations.jsonl").write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in labels), encoding="utf-8")
    groups = {item["group_id"]: item["split"] for item in labels}
    write_json(evaluation / "splits.json", dict(version="1.0.0", strategy="deterministic_group_and_company_holdout", train_companies=["美的集团"], dev_companies=["海尔智家"], test_primary_company=["格力电器"], synthetic_cases_split="test_only_separate_results", groups=groups, ids={split: [item["id"] for item in labels if item["split"] == split] for split in ("train", "dev", "test")}, leakage_policy="Paraphrases of a fact/calculation stay within a group and a split. Facts and derived intensity questions for the same company/report share a group. Different comparison tasks may reuse public input facts; this is NOT a disjoint-fact benchmark. Test questions require held-out Gree tasks. No global 2024-year holdout is claimed.", year_holdout="2025 missing-report tasks use only 2023/2024 documents; this tests abstention, not unseen-year extraction ability.", gold_access="Only evaluator reads labels; agent-side question exports contain only id, question, doc_ids. No gold evidence/page labels are passed as task hints.", counts=dict(Counter(item["split"] for item in labels))))
    for split in ("train", "dev", "test"):
        questions = [{key: item[key] for key in ("id", "question", "doc_ids")} for item in labels if item["split"] == split]
        (evaluation / f"questions_{split}.jsonl").write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in questions), encoding="utf-8")
    checks = []
    for doc, fact in FACTS.items():
        for field in ("rd", "revenue"):
            page = fact[f"{field}_page"]
            checks.append(dict(doc_id=doc, pdf_page=page, field_checked="source_table_headings_units_and_current_period_value", image_path=f"data/source_checks/{doc}_page{page}.png", checked_by="assistant", review_status="assistant_source_checked", human_review_status="pending", check_date="2026-10-05"))
    write_json(ROOT / "data/source_checks/review_records.json", checks)
    print(json.dumps(dict(documents=len(catalog), annotations=len(labels), groups=len(groups), split_counts=dict(Counter(item["split"] for item in labels))), ensure_ascii=True))


if __name__ == "__main__":
    main()
