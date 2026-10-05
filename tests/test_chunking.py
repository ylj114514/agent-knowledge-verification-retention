from enterprise_agent.chunking import chunk_page, compact_text


CONFIG = {"version": "layout-line-window-v1", "max_lines": 80, "target_chars": 100,
          "overlap_lines": 20, "table_context_lines": 12}
DOC = {"doc_id": "fixture", "company": "虚构测试公司", "report_period": "2024",
       "publication_date": "2025-03-01", "sha256": "a" * 64, "is_synthetic": True}


def test_original_layout_and_short_table_remain_together():
    text = ("测试用虚构年度报告\n公司研发投入情况\n单位：万元\n"
            "项目          2024年       2023年\n"
            "研发投入       1800        1500\n"
            "营业收入      120000      100000\n说明：研发投入是投入总额。\n")
    chunks = chunk_page(DOC, {"pdf_page": 1, "text": text}, CONFIG)
    assert any("单位：万元" in c["raw_text"] and "营业收入      120000" in c["raw_text"]
               and "2024年       2023年" in c["raw_text"] for c in chunks)
    for chunk in chunks:
        assert chunk["raw_text"] == "\n".join(text.splitlines()[
            chunk["line_start"] - 1:chunk["line_end"]])
        assert chunk["line_end"] - chunk["line_start"] < 80


def test_versions_and_raw_corrections_change_evidence_identity():
    original = chunk_page(DOC, {"pdf_page": 1, "text": "研发投入 1800 万元"}, CONFIG)[0]
    changed = chunk_page(DOC, {"pdf_page": 1, "text": "研发投入 1900 万元",
                                "correction_ids": ["manual-1"]}, CONFIG)[0]
    assert changed["evidence_id"] != original["evidence_id"]
    assert changed["correction_ids"] == ["manual-1"]
    assert changed["source_version"] == original["source_version"]
    new_source = chunk_page({**DOC, "sha256": "b" * 64},
                             {"pdf_page": 1, "text": "研发投入 1800 万元"}, CONFIG)[0]
    assert new_source["evidence_id"] != original["evidence_id"]


def test_all_lines_reachable_without_infinite_table_overlap():
    text = "\n".join(f"段落{i}，这里是测试描述和原始布局。" * 3 for i in range(200))
    chunks = chunk_page(DOC, {"pdf_page": 2, "text": text}, CONFIG)
    assert len(chunks) < 210
    covered = {i for chunk in chunks for i in range(chunk["line_start"], chunk["line_end"] + 1)}
    assert covered == set(range(1, 201))
    assert chunk_page(DOC, {"pdf_page": 3, "text": "\n  "}, CONFIG) == []
    assert compact_text("甲    乙\n\n 丙") == "甲 乙\n丙"


def test_oversized_tables_are_explicitly_flagged():
    text = "单位：万元\n项目         2024年    2023年\n" + "\n".join(
        f"测试项目{i}       100     90" for i in range(100))
    chunks = chunk_page(DOC, {"pdf_page": 1, "text": text}, CONFIG)
    assert all(c["table_layout_status"] == "oversized_table_may_be_split" for c in chunks)
