"""Read-only home and navigation contracts; fixtures are not live-agent results."""

import sqlite3
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest


def test_app_home_opens_only_read_only_database_connections(monkeypatch):
    original_connect = sqlite3.connect
    write_attempts = []

    def read_only_connect(database, *args, **kwargs):
        if not kwargs.get("uri") or "mode=ro" not in str(database):
            write_attempts.append(str(database))
            raise AssertionError("Home must not initialize or write a runtime database")
        return original_connect(database, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", read_only_connect)
    app = Path(__file__).resolve().parents[1] / "app.py"
    at = AppTest.from_file(str(app), default_timeout=30).run()
    assert not at.exception
    assert write_attempts == []
    assert at.radio(key="workspace_page").value == "工作台"
    assert at.title[0].value == "知识库构建与知识沉淀机制研究"


def _home_page(root, documents=None, *, config_ready=False):
    script = (
        "from pathlib import Path\n"
        "from enterprise_agent.workspace_ui import (\n"
        "    render_navigation, render_home, render_page_header,\n"
        ")\n"
        "page = render_navigation()\n"
        "if page == '工作台':\n"
        f"    render_home(Path({str(root)!r}), {documents or []!r}, {config_ready!r})\n"
        "else:\n"
        "    render_page_header(page)\n"
    )
    return AppTest.from_string(script, default_timeout=20).run()


@pytest.mark.parametrize("config_ready", [False, True])
def test_home_empty_inventory_is_read_only_and_does_not_invent_scores(tmp_path, config_ready):
    at = _home_page(tmp_path, config_ready=config_ready)
    assert not at.exception
    assert list(tmp_path.iterdir()) == []
    assert at.radio(key="workspace_page").value == "工作台"
    assert {metric.label: metric.value for metric in at.metric} == {
        "真实资料": "0", "模拟资料": "0", "已保存任务": "0", "核验候选": "0",
    }
    assert not at.dataframe
    assert any("尚未登记真实资料" in info.value for info in at.info)
    assert any("尚无已保存任务" in info.value for info in at.info)
    assert any("任务记录 ≠ 正确率" in caption.value for caption in at.caption)
    config_text = "配置已提供" if config_ready else "配置待补全"
    assert any(config_text in element.value for element in at.markdown)
    assert any("配置状态不代表接口在线" in element.value for element in at.markdown)


def test_home_preserves_actual_record_modes_and_never_scores_completion(tmp_path):
    from enterprise_agent.audit import AuditStore

    store = AuditStore(tmp_path / "runtime/audit.sqlite3")
    for mode in ("tool_demo", "contract_test"):
        run = store.start_run("Explicit UI contract fixture, no live model", [], mode=mode)
        store.finish_run(
            run["task_id"], status="completed", report=None,
            termination_reason="ui_contract_finished", model_calls=0, tool_calls=0,
        )
    documents = [
        {"doc_id": "registered_fixture", "company": "Fixture", "report_period": "2024",
         "is_synthetic": False},
        {"doc_id": "synthetic_fixture", "company": "Synthetic", "report_period": "2024",
         "is_synthetic": True},
    ]
    before = {path.name: path.read_bytes() for path in (tmp_path / "runtime").iterdir()}
    at = _home_page(tmp_path, documents)
    assert not at.exception
    assert before == {path.name: path.read_bytes() for path in (tmp_path / "runtime").iterdir()}
    assert {metric.label: metric.value for metric in at.metric} == {
        "真实资料": "1", "模拟资料": "1", "已保存任务": "2", "核验候选": "0",
    }
    records = next(table.value for table in at.dataframe if "mode" in table.value.columns)
    assert set(records["mode"]) == {"tool_demo", "contract_test"}
    assert set(records["status"]) == {"completed"}
    assert set(records["model_calls"]) == {0}
    assert any("执行完成不代表答案正确" in caption.value for caption in at.caption)


@pytest.mark.parametrize(("button_key", "page", "group"), [
    ("workspace_open_sources", "来源目录", "知识库"),
    ("workspace_open_knowledge", "知识沉淀", "知识沉淀"),
    ("workspace_open_benchmarks", "公开基准与版本对照", "实验与论文"),
])
def test_home_entry_buttons_navigate_to_the_actual_workspace_page(tmp_path, button_key, page, group):
    at = _home_page(tmp_path)
    assert not at.exception
    at.button(key=button_key).click().run()
    assert not at.exception
    assert at.selectbox(key="workspace_group").value == group
    assert at.radio(key="workspace_page").value == page
    assert at.title[0].value == page
    assert not (tmp_path / "runtime").exists()


@pytest.mark.parametrize("error_type", [OSError, ValueError, TypeError, sqlite3.DatabaseError])
def test_home_snapshot_failure_is_unavailable_not_zero_or_success(tmp_path, monkeypatch, error_type):
    import enterprise_agent.workspace_ui as workspace_ui

    def unavailable_snapshot(*_args):
        raise error_type("PRIVATE_READ_FAILURE_SENTINEL")

    monkeypatch.setattr(workspace_ui, "workflow_snapshot", unavailable_snapshot)
    at = _home_page(tmp_path, [{"doc_id": "fixture", "is_synthetic": True}])
    assert not at.exception
    assert {metric.label: metric.value for metric in at.metric} == {
        "真实资料": "0", "模拟资料": "1", "已保存任务": "不可用", "核验候选": "不可用",
    }
    assert any("任务与候选清单读取失败" in warning.value for warning in at.warning)
    assert any("任务记录暂不可用" in info.value for info in at.info)
    assert not at.dataframe
    displayed = [
        element.value
        for collection in (at.markdown, at.caption, at.info, at.warning, at.error)
        for element in collection
    ]
    assert all("PRIVATE_READ_FAILURE_SENTINEL" not in value for value in displayed)
    assert list(tmp_path.iterdir()) == []


def test_switching_groups_resets_a_page_that_is_not_in_the_new_group(tmp_path):
    at = _home_page(tmp_path)
    at.selectbox(key="workspace_group").set_value("实验与论文").run()
    at.radio(key="workspace_page").set_value("公开基准与版本对照").run()
    at.selectbox(key="workspace_group").set_value("知识库").run()
    assert not at.exception
    assert at.radio(key="workspace_page").options == ["来源目录", "资料与工具演示", "RAG质量验收", "知识核验"]
    assert at.radio(key="workspace_page").value == "来源目录"
    assert at.title[0].value == "来源目录"
