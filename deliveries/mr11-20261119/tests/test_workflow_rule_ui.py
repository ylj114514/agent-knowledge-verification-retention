"""Engineering fixtures only: no model-generated results or measured task scores."""

import copy
import ipaddress
import json
import socket
import sqlite3
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from enterprise_agent.workflow_rule_schema import bind_draft
from enterprise_agent.workflow_rule_ui import _read_public


PUBLIC = Path("artifacts/memory_research/mr-v11/20261118-formation-v2/formation.public.json")


@pytest.fixture(autouse=True)
def forbid_database_and_external_network(monkeypatch):
    original = socket.socket.connect

    def forbidden(*_args, **_kwargs):
        raise AssertionError("Engineering UI fixture forbids DB and external network")

    def loopback_only(connection, address):
        # Streamlit/asyncio on Windows uses local sockets for its self-pipe.
        if isinstance(address, tuple):
            try:
                if ipaddress.ip_address(address[0]).is_loopback:
                    return original(connection, address)
            except ValueError:
                pass
        return forbidden()

    monkeypatch.setattr(sqlite3, "connect", forbidden)
    monkeypatch.setattr(socket.socket, "connect", loopback_only)


def _artifact():
    quote = "Engineering fixture: the word answer is normal source text."
    clause = {"text": "Engineering candidate; semantic support is not established.",
              "evidence": [{"source_id": "fixture-window", "quote": quote}]}
    payload = {"object": copy.deepcopy(clause), "condition": copy.deepcopy(clause),
               "action": copy.deepcopy(clause), "exceptions": [copy.deepcopy(clause)],
               "not_established": ["Engineering fixture: effectiveness remains untested."],
               "method_steps": ["Engineering proposed step; not an executed procedure."]}
    window = {"source_id": "fixture-window", "trajectory_id": "fixture-trajectory",
              "state_index": 0, "field": "accessibility_tree", "char_start": 100,
              "char_end": 100 + len(quote), "source_hash": "a" * 64,
              "source_version": "fixture-v1", "text": quote}
    draft = bind_draft(payload, [window],
                       lambda _: {"source_integrity": True, "status": "matched"},
                       formation_id="fixture-slot-0")
    records = []
    for index, status in enumerate(("completed", "provider_error", "unrecognized_state", "completed")):
        records.append({"slot_id": f"fixture-slot-{index}", "source_id": "fixture-trajectory",
                        "status": status,
                        "binding_status": "source_bound_semantics_pending" if index == 0 else "not_bound",
                        "draft": draft if index == 0 else None,
                        "error_type": "FixtureProviderError" if index == 1 else None,
                        "usage": None if index == 1 else {
                            "prompt_tokens": 2, "completion_tokens": 1, "total_tokens": 3},
                        "request_id": None if index == 1 else f"fixture-request-{index}"})
    return {"schema_version": "workflow-rule-formation-public-v1", "status": "partial",
            "slots_planned": 4, "records": records, "known_tokens": 9,
            "actual_model_requests": 4, "unknown_usage_requests": 1,
            "estimated_known_cost_cny": 0.0001, "official_task_accuracy": None,
            "published_cards": 0, "semantic_review": [{
                "slot_id": "fixture-slot-0", "reviewer_kind": "development_assistant",
                "status": "supported_with_limits", "findings": "Engineering review fixture only.",
                "scope": "Does not assess applicability or task success."}]}


def _write(root, value, *, version="v2", reviewed=False):
    folder = PUBLIC.parent if version == "v2" else PUBLIC.parent.with_name("20261118-formation-v3")
    filename = "formation-reviewed.public.json" if reviewed else "formation.public.json"
    path = root / folder / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    return path


def _page(root):
    return AppTest.from_string(
        "from pathlib import Path\n"
        "from enterprise_agent.workflow_rule_ui import render_workflow_rule_formation\n"
        f"render_workflow_rule_formation(Path({str(root)!r}))\n", default_timeout=20,
    ).run()


def _shown(page):
    return "\n".join(str(element.value) for collection in
                     (page.caption, page.markdown, page.text, page.info, page.error,
                      page.metric, page.dataframe, page.json) for element in collection)


def test_missing_archive_is_not_run_and_creates_nothing(tmp_path):
    page = _page(tmp_path)
    assert not page.exception and not page.error and not page.metric and not page.dataframe
    assert "尚未运行" in _shown(page) and "G0–G3：未运行" in _shown(page)
    assert list(tmp_path.iterdir()) == []


def test_old_formation_archive_is_not_used_as_a_fallback(tmp_path):
    old = tmp_path / "artifacts/memory_research/mr-v11/20261118-formation/formation.public.json"
    old.parent.mkdir(parents=True)
    old.write_text(json.dumps(_artifact()), encoding="utf-8")
    page = _page(tmp_path)
    assert not page.exception and not page.error and not page.metric
    assert "尚未运行" in _shown(page)


@pytest.mark.parametrize("content", ['{"broken":', "null", "x" * (256 * 1024 + 1)],
                         ids=["malformed", "null", "oversize"])
def test_bad_null_and_oversize_archives_show_unavailable(tmp_path, content):
    path = _write(tmp_path, {})
    path.write_text(content, encoding="utf-8")
    page = _page(tmp_path)
    assert not page.exception and page.error and not page.metric and not page.dataframe
    assert "结果不可用" in _shown(page) and "尚未运行" not in _shown(page)


def test_fixture_keeps_binding_pending_review_and_failed_requests_separate(tmp_path, monkeypatch):
    artifact = _artifact()
    path = _write(tmp_path, artifact)
    before = path.read_bytes()
    opened = []
    original = Path.open

    def public_only(candidate, *args, **kwargs):
        if candidate.is_relative_to(tmp_path):
            assert candidate == path, "Only the fixed public artifact may be opened"
            opened.append(candidate)
        return original(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "open", public_only)
    page = _page(tmp_path)
    assert not page.exception and not page.error and not page.success
    assert opened == [path]
    assert [metric.value for metric in page.metric] == ["4", "4", "9", "1", "0.000100"]
    table = next(frame.value for frame in page.dataframe if "槽位" in frame.value.columns)
    assert list(table["请求状态（原值）"]) == [row["status"] for row in artifact["records"]]
    assert table.iloc[1]["错误类型"] == "FixtureProviderError"
    assert "pending（待审）" in _shown(page)
    review = next(frame.value for frame in page.dataframe if "reviewer_kind" in frame.value.columns)
    assert review.iloc[0]["status"] == "supported_with_limits"
    assert "不是独立人工验证" in _shown(page)
    assert "word answer is normal source text" in _shown(page)
    assert "模型形成≠发布≠效果验证" in _shown(page)
    selector = page.selectbox(key="mr11_formation_slot")
    assert selector.options == [f"fixture-slot-{index}" for index in range(4)]
    selector.set_value("fixture-slot-1").run()
    assert not page.exception and "此槽没有可展示的绑定草稿" in _shown(page)
    assert not page.success and "Engineering candidate" not in _shown(page)
    assert path.read_bytes() == before


def test_unknown_cost_and_missing_condition_are_not_zero_or_unconditional(tmp_path):
    artifact = _artifact()
    artifact["estimated_known_cost_cny"] = None
    artifact["semantic_review"] = []
    artifact["records"][0]["draft"]["condition"] = None
    artifact["records"][0]["draft"]["exceptions"] = []
    _write(tmp_path, artifact)
    page = _page(tmp_path)
    assert not page.exception and not page.error
    assert page.metric[-1].value == "未知"
    assert "不代表无条件适用" in _shown(page) and "不代表不存在例外" in _shown(page)
    assert "尚无已保存的助手语义检查" in _shown(page)


@pytest.mark.parametrize("location", ["top", "record", "draft", "clause", "evidence", "usage", "review"])
def test_extra_nested_fields_are_rejected_before_any_record_is_displayed(tmp_path, location):
    artifact = _artifact()
    row = artifact["records"][0]
    targets = {"top": artifact, "record": row, "draft": row["draft"],
               "clause": row["draft"]["object"], "evidence": row["draft"]["object"]["evidence"][0],
               "usage": row["usage"], "review": artifact["semantic_review"][0]}
    targets[location]["gold_answer"] = "FORBIDDEN_EXTRA_FIELD_SENTINEL"
    _write(tmp_path, artifact)
    page = _page(tmp_path)
    assert not page.exception and page.error and not page.dataframe and not page.metric
    assert "FORBIDDEN_EXTRA_FIELD_SENTINEL" not in _shown(page)


@pytest.mark.parametrize("field,value", [("official_task_accuracy", .9), ("published_cards", 1),
                                         ("slots_planned", True), ("estimated_known_cost_cny", float("nan"))])
def test_incompatible_evaluation_or_summary_state_is_rejected(tmp_path, field, value):
    artifact = _artifact()
    artifact[field] = value
    _write(tmp_path, artifact)
    page = _page(tmp_path)
    assert not page.exception and page.error and not page.metric


def test_draft_cannot_claim_semantic_approval(tmp_path):
    artifact = _artifact()
    artifact["records"][0]["draft"]["object"]["semantic_status"] = "approved"
    _write(tmp_path, artifact)
    page = _page(tmp_path)
    assert not page.exception and page.error and not page.dataframe


@pytest.mark.parametrize("field", ["thought", "answer"])
def test_non_observation_quote_fields_are_rejected(tmp_path, field):
    artifact = _artifact()
    artifact["records"][0]["draft"]["action"]["evidence"][0]["field"] = field
    _write(tmp_path, artifact)
    page = _page(tmp_path)
    assert not page.exception and page.error and not page.dataframe


@pytest.mark.parametrize("clause_name", ["object", "action", "condition", "exception"])
def test_every_quote_must_belong_to_the_record_source(tmp_path, clause_name):
    artifact = _artifact()
    draft = artifact["records"][0]["draft"]
    clause = draft["exceptions"][0] if clause_name == "exception" else draft[clause_name]
    foreign = copy.deepcopy(clause["evidence"][0])
    foreign["trajectory_id"] = "other-fixture-trajectory"
    clause["evidence"].append(foreign)
    _write(tmp_path, artifact)
    page = _page(tmp_path)
    assert not page.exception and page.error and not page.dataframe and not page.metric


def test_draft_must_belong_to_the_record_slot(tmp_path):
    artifact = _artifact()
    artifact["records"][0]["draft"]["formation_id"] = "other-fixture-slot"
    _write(tmp_path, artifact)
    page = _page(tmp_path)
    assert not page.exception and page.error and not page.dataframe


def test_url_quote_field_remains_supported(tmp_path):
    artifact = _artifact()
    artifact["records"][0]["draft"]["object"]["evidence"][0]["field"] = "url"
    _write(tmp_path, artifact)
    page = _page(tmp_path)
    assert not page.exception and not page.error and page.dataframe


def test_versions_compare_formation_only_and_select_separate_drafts(tmp_path):
    _write(tmp_path, _artifact())
    version3 = _artifact()
    version3["records"][1]["status"] = "completed"
    version3["records"][0]["draft"]["method_steps"] = ["V3 engineering candidate only."]
    version3["estimated_known_cost_cny"] = None
    version3["semantic_review"][0]["status"] = "needs_revision"
    _write(tmp_path, version3, version="v3")
    page = _page(tmp_path)
    assert not page.exception and not page.error
    table = next(frame.value for frame in page.dataframe if "版本" in frame.value.columns)
    assert list(table["版本"]) == ["v2", "v3", "20261119-WITH_EXAMPLE", "20261119-NO_EXAMPLE"]
    assert list(table["模型返回数"]) == ["2", "3", "未运行", "未运行"]
    assert list(table["来源绑定数"]) == ["1", "1", "未运行", "未运行"]
    assert list(table["仅已知部分费用估算（元）"]) == ["0.000100", "未知", "未运行", "未运行"]
    assert "形成对比不是任务正确率" in _shown(page)
    selector = page.selectbox(key="mr11_formation_version")
    assert selector.options == ["v2", "v3", "20261119-WITH_EXAMPLE", "20261119-NO_EXAMPLE"]
    selector.set_value("v3").run()
    assert not page.exception and "V3 engineering candidate only." in _shown(page)
    assert page.metric[-1].value == "未知"
    review = next(frame.value for frame in page.dataframe if "reviewer_kind" in frame.value.columns)
    assert review.iloc[0]["status"] == "needs_revision"
    assert "pending（待审）" in _shown(page)


def test_missing_version_comparison_does_not_fabricate_zero_results(tmp_path):
    _write(tmp_path, _artifact())
    page = _page(tmp_path)
    table = next(frame.value for frame in page.dataframe if "版本" in frame.value.columns)
    assert list(table.iloc[1])[1:] == ["未运行"] * 4
    page.selectbox(key="mr11_formation_version").set_value("v3").run()
    assert not page.exception and not page.metric and "尚未运行" in _shown(page)


@pytest.mark.parametrize("version", ["v2", "v3"])
def test_reviewed_archive_takes_precedence_without_changing_original(tmp_path, version):
    original = _write(tmp_path, _artifact(), version=version)
    before = original.read_bytes()
    reviewed = _artifact()
    reviewed["semantic_review"][0]["findings"] = "REVIEWED_ENGINEERING_FIXTURE_ONLY"
    _write(tmp_path, reviewed, version=version, reviewed=True)
    assert _read_public(tmp_path, version) == reviewed
    page = _page(tmp_path)
    page.selectbox(key="mr11_formation_version").set_value(version).run()
    assert not page.exception and not page.error
    review = next(frame.value for frame in page.dataframe if "reviewer_kind" in frame.value.columns)
    assert review.iloc[0]["findings"] == "REVIEWED_ENGINEERING_FIXTURE_ONLY"
    assert original.read_bytes() == before


@pytest.mark.parametrize("problem", ["malformed", "null", "schema", "oversize"])
def test_existing_broken_reviewed_archive_never_falls_back(tmp_path, problem):
    _write(tmp_path, _artifact())
    reviewed = _write(tmp_path, _artifact(), reviewed=True)
    content = {"malformed": "{", "null": "null", "schema": '{}',
               "oversize": "x" * (256 * 1024 + 1)}[problem]
    reviewed.write_text(content, encoding="utf-8")
    page = _page(tmp_path)
    assert not page.exception and page.error and not page.metric and not page.dataframe
    assert "不会回退为原文件" in _shown(page)


def test_unregistered_version_cannot_select_a_path(tmp_path):
    with pytest.raises(ValueError, match="Unregistered"):
        _read_public(tmp_path, "../other")


@pytest.mark.parametrize("linked", ["root", "directory", "file"])
def test_link_detection_rejects_before_opening_public_file(tmp_path, monkeypatch, linked):
    target = _write(tmp_path, _artifact())
    linked_path = {"root": tmp_path, "directory": target.parent, "file": target}[linked]
    original = Path.is_symlink
    monkeypatch.setattr(Path, "is_symlink", lambda path: path == linked_path or original(path))

    def forbidden_open(*_args, **_kwargs):
        raise AssertionError("Linked artifact must not be opened")

    monkeypatch.setattr(Path, "open", forbidden_open)
    with pytest.raises(ValueError, match="Linked"):
        _read_public(tmp_path)


@pytest.mark.parametrize("group", ["WITH_EXAMPLE", "NO_EXAMPLE"])
def test_new_paired_groups_remain_read_only_and_not_task_scores(tmp_path, group):
    from enterprise_agent.workflow_rule_ui import _DIRECTORIES
    path = tmp_path / _DIRECTORIES["20261119-" + group] / "formation.public.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(_artifact()),encoding="utf-8")
    page = _page(tmp_path)
    page.selectbox(key="mr11_formation_version").set_value("20261119-" + group).run()
    assert not page.exception and not page.error
    assert "G0–G3：未运行" in _shown(page)
    assert "同日配对" in _shown(page)
    assert "Engineering candidate" in _shown(page)
