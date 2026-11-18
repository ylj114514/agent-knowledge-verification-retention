"""Read-only UI fixtures; all numbers here are engineering contracts, not model scores."""

import copy
import ipaddress
import json
import socket
import sqlite3
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from enterprise_agent.workflow_memory_ui import _read_public


RESULTS = Path("artifacts/memory_research/mr-v10/20261118-segments-v2")


@pytest.fixture(autouse=True)
def no_database_or_interface_calls(monkeypatch):
    original_connect = socket.socket.connect

    def forbidden(*_args, **_kwargs):
        raise AssertionError("The results component must not open databases or network interfaces")

    def local_test_runtime_only(connection, address):
        # Windows asyncio implements its own self-pipe with a loopback socket pair.
        if isinstance(address, tuple):
            try:
                if ipaddress.ip_address(address[0]).is_loopback:
                    return original_connect(connection, address)
            except ValueError:
                pass
        return forbidden()

    monkeypatch.setattr(sqlite3, "connect", forbidden)
    monkeypatch.setattr(socket.socket, "connect", local_test_runtime_only)


def _write(root, filename, value):
    target = root / RESULTS / filename
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    return target


def _page(root):
    script = (
        "from pathlib import Path\n"
        "from enterprise_agent.workflow_memory_ui import render_workflow_memory_study\n"
        f"render_workflow_memory_study(Path({str(root)!r}))\n"
    )
    return AppTest.from_string(script, default_timeout=20).run()


def _summary():
    groups = {}
    for arm, results, unknown in (("PREFIX", [2, 3], 0), ("SEGMENT", [4, 5], 1)):
        groups[arm] = {
            "unique_tasks": 32, "repeats": 2, "denominator": 64,
            "per_repeat": {"1": results[0], "2": results[1]}, "correct": sum(results),
            "requests": 2, "known_tokens": 240 if unknown else 120,
            "unknown_usage_requests": unknown, "elapsed_seconds": 1.25,
            "statuses": {"contract_test": 2},
            "peak_estimate_cny": {"normalized_peak_cny": 0.012,
                                  "known_part_normalized_peak_cny": 0.012,
                                  "unknown_requests": unknown, "known_requests": 2 - unknown},
        }
    return {"unique_tasks": 32, "groups": groups, "at": "engineering fixture only",
            "mean_accuracy_difference": 0.0625, "task_cluster_95_interval": [-0.05, 0.15],
            "paired": {"1": {"0_to_1": 2, "1_to_0": 0, "1_to_1": 2, "0_to_0": 28},
                       "2": {"0_to_1": 2, "1_to_0": 0, "1_to_1": 3, "0_to_0": 27}},
            "scoring": "engineering fixture, no live reader",
            "source_checks": "fixture only", "independent_human_review": "not_run"}


def _evidence():
    tasks = []
    for index in range(32):
        question = f"Original engineering question {index:02d}?"
        text = f"Original UI text {index:02d}; the word answer is ordinary source text."
        tasks.append({
            "task_id": f"fixture-{index:02d}", "question": question,
            "PREFIX": {"question": question, "evidence": [{
                "trajectory_id": "fixture-trajectory", "states": [{
                    "state_index": index, "url": "https://example.test/original", "action": None,
                    "accessibility_tree": text, "truncated_fields": [],
                }],
            }]},
            "SEGMENT": {"question": question, "evidence": [{
                "trajectory_id": "fixture-trajectory", "source_hash": "a" * 64,
                "state_index": index, "url": "https://example.test/original", "action": None,
                "fragments": [{"field": "accessibility_tree", "char_start": 100,
                               "char_end": 100 + len(text), "text": text}],
            }]},
        })
    return {"tasks": tasks}


def _displayed(at):
    return "\n".join(
        str(element.value)
        for collection in (at.markdown, at.caption, at.info, at.warning, at.error, at.json, at.dataframe)
        for element in collection
    )


def test_missing_results_remain_unavailable_without_creating_files(tmp_path):
    at = _page(tmp_path)
    assert not at.exception
    assert not at.metric and not at.dataframe
    assert any("不展示默认成绩" in info.value for info in at.info)
    assert any("证据对照尚未导出" in info.value for info in at.info)
    assert list(tmp_path.iterdir()) == []


def test_corrupt_summary_is_not_presented_as_missing_or_zero_results(tmp_path):
    target = _write(tmp_path, "summary.public.json", {})
    target.write_text('{"broken":', encoding="utf-8")
    at = _page(tmp_path)
    assert not at.exception and not at.metric
    assert any("汇总文件" in error.value and "结果不可用" in error.value for error in at.error)
    assert not any("结果尚未汇总" in info.value for info in at.info)


def test_complete_summary_keeps_repeats_cost_unknowns_and_research_boundaries(tmp_path):
    _write(tmp_path, "summary.public.json", _summary())
    at = _page(tmp_path)
    assert not at.exception
    table = next(frame.value for frame in at.dataframe if "组别" in frame.value.columns)
    assert list(table["第 1 次正确 / 32 题"]) == ["2 / 32", "4 / 32"]
    assert list(table["第 2 次正确 / 32 题"]) == ["3 / 32", "5 / 32"]
    assert list(table["完整费用估算（元）"]) == ["0.012000", "未知"]
    assert list(table["仅已知部分费用（元）"]) == ["0.012000", "0.012000"]
    assert any(metric.value == "+6.25 个百分点" for metric in at.metric)
    assert any(metric.value == "[-5.00, +15.00] 个百分点" for metric in at.metric)
    shown = _displayed(at)
    assert "不是官方完整基准成绩" in shown
    assert "不是把 64 个槽位当独立题" in shown
    assert "未知部分未计为 0" in shown
    assert "engineering fixture, no live reader" in shown


def test_all_32_questions_select_their_exact_original_evidence_packets(tmp_path):
    evidence = _evidence()
    _write(tmp_path, "evidence-view.public.json", evidence)
    at = _page(tmp_path)
    assert not at.exception
    assert at.selectbox(key="mr10_evidence_task").options == [f"fixture-{index:02d}" for index in range(32)]
    at.selectbox(key="mr10_evidence_task").set_value("fixture-31").run()
    assert not at.exception
    packets = [json.loads(element.value) for element in at.json]
    assert packets == [evidence["tasks"][31]["PREFIX"], evidence["tasks"][31]["SEGMENT"]]
    assert "Original engineering question 31?" in _displayed(at)
    assert "the word answer is ordinary source text" in _displayed(at)
    assert "Original UI text 00" not in _displayed(at)


def test_evidence_rejects_extra_label_fields_at_each_export_level(tmp_path):
    targets = (
        lambda value: value,
        lambda value: value["tasks"][0],
        lambda value: value["tasks"][0]["PREFIX"],
        lambda value: value["tasks"][0]["PREFIX"]["evidence"][0],
        lambda value: value["tasks"][0]["PREFIX"]["evidence"][0]["states"][0],
        lambda value: value["tasks"][0]["SEGMENT"]["evidence"][0],
        lambda value: value["tasks"][0]["SEGMENT"]["evidence"][0]["fragments"][0],
    )
    for target in targets:
        evidence = _evidence()
        target(evidence)["gold_answer"] = "DO_NOT_DISPLAY_LABEL_SENTINEL"
        _write(tmp_path, "evidence-view.public.json", evidence)
        at = _page(tmp_path)
        assert not at.exception
        assert any("实际证据文件" in error.value and "对照不可用" in error.value for error in at.error)
        assert not at.selectbox
        assert "DO_NOT_DISPLAY_LABEL_SENTINEL" not in _displayed(at)


def test_evidence_rejects_missing_duplicate_and_mismatched_original_tasks(tmp_path):
    for mutation in ("missing", "duplicate", "question"):
        evidence = _evidence()
        if mutation == "missing":
            evidence["tasks"].pop()
        elif mutation == "duplicate":
            evidence["tasks"][1] = copy.deepcopy(evidence["tasks"][0])
        else:
            evidence["tasks"][0]["SEGMENT"]["question"] = "different question"
        _write(tmp_path, "evidence-view.public.json", evidence)
        at = _page(tmp_path)
        assert not at.exception
        assert any("对照不可用" in error.value for error in at.error)
        assert not at.json and not at.selectbox


def test_per_task_table_shows_only_public_outcomes_and_keeps_missing_usage_null(tmp_path):
    _write(tmp_path, "per-task.public.json", [{
        "task_id": "fixture-00", "repeat": 1, "arm": "PREFIX", "status": "contract_test",
        "correct": False, "unknown": True, "primary_tokens": None, "primary_elapsed": None,
        "had_retry": True, "recovery_correct": True,
        "gold_answer": "DO_NOT_DISPLAY_LABEL_SENTINEL", "private_payload": "DO_NOT_DISPLAY_PRIVATE_SENTINEL",
    }])
    at = _page(tmp_path)
    assert not at.exception
    frame = at.dataframe[0].value
    assert list(frame.columns) == ["task_id", "repeat", "arm", "status", "correct", "unknown",
                                   "primary_tokens", "primary_elapsed", "had_retry", "recovery_correct"]
    assert frame["primary_tokens"].isna().all()
    assert not bool(frame.iloc[0]["correct"]) and bool(frame.iloc[0]["recovery_correct"])
    assert "DO_NOT_DISPLAY" not in _displayed(at)


def test_public_reader_uses_only_fixed_bounded_paths_and_rejects_links(tmp_path, monkeypatch):
    target = _write(tmp_path, "summary.public.json", _summary())
    for filename in ("../summary.public.json", "../../config/model.json", "evaluator.json", str(target)):
        with pytest.raises(ValueError, match="Unregistered"):
            _read_public(tmp_path, filename)
    assert _read_public(tmp_path, "summary.public.json") == _summary()
    original = Path.is_symlink

    def linked(path):
        return path == target.parent or original(path)

    # Explicit filesystem double: Windows need not grant symlink creation rights.
    monkeypatch.setattr(Path, "is_symlink", linked)
    with pytest.raises(ValueError, match="Linked"):
        _read_public(tmp_path, "summary.public.json")
    at = _page(tmp_path)
    assert not at.exception
    assert any("范围" in error.value for error in at.error)
    assert not at.metric and not at.dataframe
