"""Integrity, evidence location, split leakage and arithmetic label checks."""
from __future__ import annotations

from collections import Counter, defaultdict
from decimal import Decimal, ROUND_HALF_UP, localcontext
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CATALOG = json.loads((ROOT / "data/corpus/catalog.json").read_text(encoding="utf-8"))
ANNOTATIONS = [json.loads(line) for line in (ROOT / "data/evaluation/annotations.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]


def test_six_real_reports_two_periods_each():
    real = [item for item in CATALOG if not item["is_synthetic"]]
    assert len(real) == 6
    companies = defaultdict(set)
    for item in real:
        companies[item["company"]].add(item["report_period"])
        assert item["url"].startswith(("https://static.cninfo.com.cn/", "https://www.midea.com.cn/"))
        assert item["publication_date"]
        assert item["publication_date_status"]
    assert len(companies) == 3
    assert all(periods == {"2023", "2024"} for periods in companies.values())


@pytest.mark.parametrize("document", CATALOG, ids=lambda item: item["doc_id"])
def test_source_hash_and_page_structure(document):
    raw = ROOT / (document["pdf_path"] or document["raw_path"])
    assert hashlib.sha256(raw.read_bytes()).hexdigest() == document["sha256"]
    pages = json.loads((ROOT / document["pages_path"]).read_text(encoding="utf-8"))
    assert len(pages) == document["page_count"]
    assert [page["pdf_page"] for page in pages] == list(range(1, len(pages) + 1))
    assert all("parse_status" in page and "printed_page_status" in page for page in pages)
    assert all(isinstance(page["text"], str) for page in pages)
    if document["is_synthetic"]:
        assert document["pdf_path"] is None
        assert "模拟资料" in pages[0]["text"] and "虚构" in pages[0]["text"]
        assert pages[0]["printed_page"] is None


def test_groups_and_paraphrases_never_cross_splits():
    split_groups = defaultdict(set)
    ids = []
    for item in ANNOTATIONS:
        split_groups[item["group_id"]].add(item["split"])
        ids.append(item["id"])
    assert all(len(splits) == 1 for splits in split_groups.values())
    assert len(ids) == len(set(ids))
    assert Counter(item["split"] for item in ANNOTATIONS) == {"train": 10, "dev": 10, "test": 22}
    for item in ANNOTATIONS:
        if item["split"] in {"train", "dev"}:
            assert not any(value["company"] == "格力电器" for value in item["raw_values"])


def test_questions_exports_have_no_gold_fields():
    for split in ("train", "dev", "test"):
        exported = [json.loads(line) for line in (ROOT / f"data/evaluation/questions_{split}.jsonl").read_text(encoding="utf-8").splitlines()]
        assert exported
        assert all(set(item) == {"id", "question", "doc_ids"} for item in exported)


def test_every_supporting_quote_matches_exact_page_lines():
    pages = {item["doc_id"]: json.loads((ROOT / item["pages_path"]).read_text(encoding="utf-8")) for item in CATALOG}
    for item in ANNOTATIONS:
        assert item["answerable"] == item["standard_answer"]["answerable"]
        if item["answerable"]:
            assert item["supporting_evidence"] and item["standard_answer"]["values"]
        for evidence in item["supporting_evidence"]:
            assert evidence["doc_id"] in item["doc_ids"]
            page = pages[evidence["doc_id"]][evidence["pdf_page"] - 1]
            lines = page["text"].splitlines()
            assert evidence["quote"] == "\n".join(lines[evidence["line_start"] - 1:evidence["line_end"]])
            assert evidence["printed_page"] == page["printed_page"]
    # Table headings and unit text must accompany the relevant current-period row.
    for item in ANNOTATIONS:
        if item["is_synthetic"] or not item["answerable"]:
            continue
        all_quotes = "\n".join(e["quote"] for e in item["supporting_evidence"]).replace(" ", "")
        for raw in item["raw_values"]:
            assert raw["value"].replace(",", "") in all_quotes.replace(",", "")
            assert raw["unit"] in all_quotes


def test_calculation_programs_replay_without_executable_code():
    factors = {"元": Decimal(1), "千元": Decimal(1000), "万元": Decimal(10000), "百万元": Decimal(1000000), "亿元": Decimal(100000000)}
    with localcontext() as context:
        context.prec = 80
        for item in ANNOTATIONS:
            for step in item["calculation_program"]:
                operation = step["operation"]
                if operation == "convert_unit":
                    actual = Decimal(step["value"]) * factors[step["from_unit"]] / factors[step["to_unit"]]
                else:
                    first, second = map(Decimal, step["operands"])
                    if operation == "percentage":
                        assert step["unit"] in factors and step["result_unit"] == "%"
                        actual = first / second * 100
                    elif operation == "growth_rate":
                        assert step["unit"] in factors and step["result_unit"] == "%"
                        actual = (first - second) / second * 100
                    elif operation == "subtract":
                        actual = first - second
                    else:
                        pytest.fail(f"Unexpected operation: {operation}")
                if step.get("decimal_places") is not None:
                    assert Decimal(step["unrounded_result"]) == actual
                    actual = actual.quantize(Decimal(1).scaleb(-step["decimal_places"]), rounding=ROUND_HALF_UP)
                assert abs(actual - Decimal(step["result"])) <= Decimal("1e-30")


def test_rounded_gold_replays_through_actual_allowed_calculator():
    from enterprise_agent.tools import deterministic_calculate

    for item in ANNOTATIONS:
        for step in item["calculation_program"]:
            if step.get("decimal_places") is None:
                continue
            assert step["decimal_places"] == 2
            result = deterministic_calculate(step["operation"], step["operands"], step["unit"], decimal_places=step["decimal_places"])
            assert Decimal(result["result"]) == Decimal(step["result"])
            assert Decimal(result["unrounded_result"]) == Decimal(step["unrounded_result"])
            assert result["unit"] == step["result_unit"]
            matching = [value for value in item["standard_answer"]["values"] if value["unit"] == step["result_unit"]]
            assert matching
            assert any(Decimal(value["value"]) == Decimal(step["result"]) for value in matching)
            assert all(len(value["value"].split(".")[-1]) == 2 for value in matching)


def test_annotation_and_corpus_json_schemas():
    # jsonschema is also a Streamlit dependency; the schema files remain portable.
    from jsonschema import Draft202012Validator
    validator = Draft202012Validator(json.loads((ROOT / "data/evaluation/annotation.schema.json").read_text(encoding="utf-8")))
    for item in ANNOTATIONS:
        validator.validate(item)
    Draft202012Validator(json.loads((ROOT / "data/corpus/catalog.schema.json").read_text(encoding="utf-8"))).validate(CATALOG)
    page_validator = Draft202012Validator(json.loads((ROOT / "data/corpus/page.schema.json").read_text(encoding="utf-8")))
    for document in CATALOG:
        page_validator.validate(json.loads((ROOT / document["pages_path"]).read_text(encoding="utf-8")))


def _collector():
    spec = importlib.util.spec_from_file_location("collect_data", ROOT / "scripts/collect_data.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_printed_page_is_read_not_inferred():
    module = _collector()
    assert module.printed_page("表格数值\n123\n尚未结束\n")[0] is None
    assert module.printed_page("报告正文\n第 27 页 共 249 页\n")[0] == "27"
    assert module.printed_page("报告正文\n10 / 247\n")[0] == "10"
    assert module.printed_page("报告正文\n- 52 -\n")[0] == "52"


def test_corrections_preserve_original_and_reject_source_drift(tmp_path):
    module = _collector()
    original = "单位：万元\n研发投入 | 100"
    record = dict(id="test-correction-1", doc_id="fixture", pdf_page=1, old_text_sha256=hashlib.sha256(original.encode()).hexdigest(), new_text="单位：万元\n研发投入 | 110", reason="test-only extraction correction", actor="test-reviewer", timestamp="2026-10-05T00:00:00Z", status="approved")
    path = tmp_path / "corrections.jsonl"
    path.write_text(json.dumps(record) + "\n", encoding="utf-8")
    pages = [dict(text=original)]
    module.apply_corrections("fixture", pages, path)
    assert pages[0]["raw_extracted_text"] == original
    assert pages[0]["text"] == record["new_text"]
    assert pages[0]["correction_ids"] == [record["id"]]
    with pytest.raises(ValueError, match="source changed"):
        module.apply_corrections("fixture", [dict(text="changed source")], path)


def test_restated_revenue_is_explicitly_distinguished():
    items = [item for item in ANNOTATIONS if item["group_id"] == "real_haier_restated_revenue"]
    assert items
    for item in items:
        assert item["calculation_program"][0]["operands"][1] == "274204520847.97"
        assert "调整后" in item["raw_values"][1]["scope"]
        assert "261427783050.10" in item["standard_answer"]["text"]
