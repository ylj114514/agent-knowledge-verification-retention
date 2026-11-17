"""Isolated UI contracts; controlled fixtures are not public benchmark results."""

import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from enterprise_agent.memory_research_ui import (
    BASE,
    PAPERS,
    available_phases,
    paper_experiment_status,
    read_public_json,
    summary_rows,
)


def _write(root, relative, value):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def test_missing_records_do_not_create_runtime_or_zero_results(tmp_path):
    assert read_public_json(tmp_path, BASE / "final/summary.public.json") is None
    assert available_phases(tmp_path) == []
    assert list(tmp_path.iterdir()) == []
    assert len(PAPERS) == 10 and len({row[0] for row in PAPERS}) == 10


def test_public_artifact_path_must_stay_in_project(tmp_path):
    for name in ("../outside.json", str(tmp_path / "absolute.json"), "record.txt"):
        with pytest.raises(ValueError):
            read_public_json(tmp_path, name)
    _write(tmp_path, "invalid.json", [])
    with pytest.raises(ValueError):
        read_public_json(tmp_path, "invalid.json")


def test_summary_preserves_unknown_cost_and_fixed_denominator():
    rows = summary_rows({"schema_version": "memory-research-summary-v1", "by_group": {
        "G0": {"correct": 1, "denominator": 2, "official_subset_accuracy": .5,
               "effective_predictions": 1, "failed_or_unanswered": 1,
               "known_reported_tokens": None, "unknown_usage_requests": 1}}})
    assert rows[0]["固定分母"] == 2 and rows[0]["失败或未答"] == 1
    assert rows[0]["已知token"] is None
    assert rows[0]["未知用量请求"] == 1
    with pytest.raises(ValueError):
        summary_rows({"schema_version": "old", "by_group": {}})


def test_each_paper_status_distinguishes_study_and_existing_results(tmp_path):
    assert "尚未形成" in paper_experiment_status(tmp_path, "ace")
    assert "历史" in paper_experiment_status(tmp_path, "reflexion")
    assert "未运行完整" in paper_experiment_status(tmp_path, "memgpt")
    _write(tmp_path, BASE / "development/summary.public.json", {"by_group": {"ACE_DELTA": {}}})
    assert "development汇总已保存" in paper_experiment_status(tmp_path, "ace")


def _app(root):
    return AppTest.from_string(
        "from pathlib import Path\n"
        "from enterprise_agent.memory_research_ui import render_memory_research\n"
        f"render_memory_research(Path({str(root)!r}))\n",
        default_timeout=20,
    ).run()


def test_empty_page_is_read_only_and_never_fakes_results(tmp_path):
    at = _app(tmp_path)
    assert not at.exception
    assert any("四组真实模型实验尚未运行" in element.value for element in at.info)
    assert any("实验草稿不是已审核" in element.value for element in at.warning)
    assert not at.button and not at.metric
    assert list(tmp_path.iterdir()) == []


def test_partial_phase_keeps_record_without_final_score(tmp_path):
    _write(tmp_path, BASE / "development/configuration.public.json", {"phase": "development"})
    _write(tmp_path, BASE / "development/records/000-G0.json", {
        "public_task": {"statement": "UI_CONTRACT_ONLY"}, "result": {"status": "failed"}})
    at = _app(tmp_path)
    assert not at.exception
    assert any("尚未形成最终汇总" in element.value for element in at.info)
    assert any("UI_CONTRACT_ONLY" in element.value for element in at.markdown)
    assert not at.dataframe


def test_completed_summary_and_unapproved_pool_are_separate(tmp_path):
    _write(tmp_path, BASE / "final/summary.public.json", {
        "schema_version": "memory-research-summary-v1", "by_group": {
            "G0": {"correct": 1, "denominator": 2, "official_subset_accuracy": .5,
                   "known_reported_tokens": 123, "unknown_usage_requests": 1}},
        "paired": {"SELF_REFINE": {"counts": {"wrong_to_correct": 0, "correct_to_wrong": 1},
                                    "accuracy_difference": -.5}}})
    _write(tmp_path, BASE / "formation/ACE_DELTA.pool.public.json", {
        "status": "experimental_draft", "human_review": "pending", "items": []})
    at = _app(tmp_path)
    assert not at.exception
    assert at.dataframe[0].value.iloc[0]["正确数"] == 1
    assert at.dataframe[0].value.iloc[0]["固定分母"] == 2
    assert any("experimental_draft" in element.value for element in at.json)
    assert not at.button


def test_retrieval_page_uses_same_target_unit_and_not_qa_accuracy(tmp_path):
    from enterprise_agent.memory_research_ui import LONGMEM
    main = {"denominator": 2, "means": {"session": {"recall_all@5": .5, "recall_any@5": 1},
                                        "turn": {"recall_all@5": .1}}}
    _write(tmp_path, LONGMEM, {"retrieval_runs": {"turn": {"official_main": main}}})
    at = _app(tmp_path)
    assert not at.exception
    assert at.dataframe[0].value.iloc[0]["评分目标单元"] == "session"
    assert at.dataframe[0].value.iloc[0]["Recall_all@5"] == .5
    assert any("Recall不是问答准确率" in element.value for element in at.caption)


def test_app_preserves_old_tabs_and_appends_new_entry():
    source = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
    from enterprise_agent.workspace_ui import PAGE_GROUPS

    pages = {page for group in PAGE_GROUPS.values() for page in group}
    assert {"论文方法与知识演化", "知识库与经验流程", "十篇论文与经验研究"} <= pages
    assert "render_memory_research(PROJECT_ROOT)" in source
