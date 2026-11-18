"""Real-schema engineering fixtures for the read-only second-round component."""

import copy
import ipaddress
import json
import socket
import sqlite3
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest


DIRECTORY = Path("artifacts/memory_research/mr-v10/20261118-fields")
ARMS = ("MIXED", "OBSERVATION")


@pytest.fixture(autouse=True)
def no_database_or_external_network(monkeypatch):
    connect = socket.socket.connect

    def forbidden(*_args, **_kwargs):
        raise AssertionError("Read-only UI must not access databases or external network")

    def loopback_only(connection, address):
        # Windows asyncio uses loopback sockets for its local self-pipe.
        if isinstance(address, tuple):
            try:
                if ipaddress.ip_address(address[0]).is_loopback:
                    return connect(connection, address)
            except ValueError:
                pass
        return forbidden()

    monkeypatch.setattr(sqlite3, "connect", forbidden)
    monkeypatch.setattr(socket.socket, "connect", loopback_only)


def _write(root, name, value):
    path = root / DIRECTORY / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    return path


def _page(root):
    return AppTest.from_string(
        "from pathlib import Path\n"
        "from enterprise_agent.workflow_memory_fields_ui import render_workflow_memory_fields_study\n"
        f"render_workflow_memory_fields_study(Path({str(root)!r}))\n",
        default_timeout=20,
    ).run()


def _fixtures():
    groups, records, tasks = {}, [], []
    for arm, counts in (("MIXED", (4, 5)), ("OBSERVATION", (6, 6))):
        unknown_cost = int(arm == "OBSERVATION")
        groups[arm] = {
            "unique_tasks": 32, "repeats": 2, "denominator": 64,
            "per_repeat": {"1": counts[0], "2": counts[1]}, "correct": sum(counts),
            "requests": 65 if arm == "MIXED" else 64,
            "known_tokens": 12000, "unknown_usage_requests": unknown_cost,
            "statuses": {"completed": 63, "provider_error": 1} if arm == "MIXED" else {"completed": 64},
            "peak_estimate_cny": {
                "normalized_peak_cny": .012 if not unknown_cost else None,
                "known_part_normalized_peak_cny": .012,
                "known_requests": 65 if arm == "MIXED" else 63,
                "unknown_requests": unknown_cost,
            },
        }
        for repeat in (1, 2):
            for index in range(32):
                retried = arm == "MIXED" and repeat == 1 and index == 31
                correct = index < counts[repeat - 1]
                records.append({
                    "task_id": f"fixture-{index:02d}", "repeat": repeat, "arm": arm,
                    "status": "provider_error" if retried else "completed", "correct": correct,
                    "unknown": retried, "had_retry": retried,
                    "recovery_correct": correct or retried,
                    "primary_tokens": None if retried else 200, "primary_elapsed": 1.2,
                })
    for index in range(32):
        question = f"Original engineering question {index:02d}?"
        text = f"Source {index:02d}: answer is ordinary original text."
        packet = {"question": question, "evidence": [{
            "trajectory_id": "fixture-trajectory", "source_hash": "a" * 64,
            "state_index": index, "url": "https://example.test/source", "action": "click('7')",
            "fragments": [{"field": "accessibility_tree", "char_start": 100,
                           "char_end": 100 + len(text), "text": text}],
        }]}
        tasks.append({"task_id": f"fixture-{index:02d}", "question": question,
                      **{arm: copy.deepcopy(packet) for arm in ARMS}})
    summary = {"unique_tasks": 32, "task_result_rows": 128, "groups": groups,
               "at": "engineering fixtures; no model calls", "checkpoint_stop": None,
               "mean_accuracy_difference": 3 / 64, "task_cluster_95_interval": [-.1, .2]}
    return summary, records, {"tasks": tasks}


def _shown(page):
    return "\n".join(str(element.value)
                     for collection in (page.caption, page.markdown, page.info, page.error,
                                        page.warning, page.json, page.dataframe)
                     for element in collection)


def test_no_results_remain_unavailable_and_do_not_create_files(tmp_path):
    page = _page(tmp_path)
    assert not page.exception and not page.metric and not page.dataframe and not page.selectbox
    assert "第二轮结果尚未汇总" in _shown(page)
    assert "实际证据尚未导出" in _shown(page)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("filename", ["summary.public.json", "per-task.public.json", "evidence-view.public.json"])
def test_invalid_json_is_reported_without_placeholder_results(tmp_path, filename):
    path = _write(tmp_path, filename, {})
    path.write_text('{"broken":', encoding="utf-8")
    page = _page(tmp_path)
    assert not page.exception and page.error
    assert "不可用" in _shown(page)
    assert not page.metric and not page.dataframe and not page.selectbox


def test_saved_results_preserve_repeats_failure_retry_unknown_cost_and_all_questions(tmp_path):
    summary, records, evidence = _fixtures()
    for filename, value in zip(
        ("summary.public.json", "per-task.public.json", "evidence-view.public.json"),
        (summary, records, evidence),
    ):
        _write(tmp_path, filename, value)
    page = _page(tmp_path)
    assert not page.exception and not page.error
    table = next(frame.value for frame in page.dataframe if "组别" in frame.value.columns)
    assert list(table["第 1 次正确 / 32 题"]) == ["4 / 32", "6 / 32"]
    assert list(table["第 2 次正确 / 32 题"]) == ["5 / 32", "6 / 32"]
    assert list(table["完整费用估算（元）"]) == ["0.012000", "未知"]
    assert list(table["已知部分费用（元）"]) == ["0.012000", "0.012000"]
    assert list(table["计费未知请求"]) == [0, 1]
    per_task = next(frame.value for frame in page.dataframe if "had_retry" in frame.value.columns)
    retried = per_task[per_task["had_retry"]].iloc[0]
    assert retried["status"] == "provider_error" and not retried["correct"] and retried["recovery_correct"]
    assert "不是 64 道独立题" in _shown(page)
    selector = page.selectbox(key="mr10_fields_evidence_task")
    assert selector.options == [f"fixture-{index:02d}" for index in range(32)]
    selector.set_value("fixture-31").run()
    assert not page.exception
    assert [json.loads(item.value) for item in page.json] == [evidence["tasks"][31][arm] for arm in ARMS]
    assert "Original engineering question 31?" in _shown(page)
    assert "answer is ordinary original text" in _shown(page)


@pytest.mark.parametrize("arm", ARMS)
@pytest.mark.parametrize("level", ["block", "fragment"])
def test_nested_extra_label_fields_are_rejected_before_display(tmp_path, arm, level):
    evidence = _fixtures()[2]
    block = evidence["tasks"][0][arm]["evidence"][0]
    target = block if level == "block" else block["fragments"][0]
    target["gold_answer"] = "DO_NOT_DISPLAY_LABEL_SENTINEL"
    _write(tmp_path, "evidence-view.public.json", evidence)
    page = _page(tmp_path)
    assert not page.exception and page.error and not page.selectbox and not page.json
    assert "DO_NOT_DISPLAY_LABEL_SENTINEL" not in _shown(page)
