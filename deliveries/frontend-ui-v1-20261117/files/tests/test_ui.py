"""Page contracts: no credentials and no canned live-agent results."""

from decimal import Decimal
from pathlib import Path

from streamlit.testing.v1 import AppTest

from ui_navigation import navigate_to


APP = Path(__file__).resolve().parents[1] / "app.py"


def test_page_without_model(monkeypatch):
    monkeypatch.delenv("ENTERPRISE_AGENT_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    at = AppTest.from_file(str(APP), default_timeout=20).run()
    assert not at.exception
    assert at.title[0].value == "知识库构建与知识沉淀机制研究"
    assert at.radio(key="workspace_page").value == "工作台"
    navigate_to(at, "企业分析测试场景")
    assert any("真实 Agent 尚未验证" in warning.value for warning in at.warning)
    assert at.button(key="run_live_agent").disabled
    assert at.selectbox(key="agent_variant").value == "B"


def test_select_document_and_calculate(monkeypatch):
    monkeypatch.delenv("ENTERPRISE_AGENT_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    at = AppTest.from_file(str(APP), default_timeout=20).run()
    assert not at.exception
    navigate_to(at, "来源目录")
    if at.selectbox(key="source_id").options:
        selector = at.selectbox(key="source_id")
        selector.select_index(len(selector.options) - 1).run()
        assert not at.exception
    navigate_to(at, "资料与工具演示")
    button = next(button for button in at.button if button.label == "执行计算")
    button.click().run()
    assert not at.exception
    result = at.session_state["last_tool_result"]["result"]
    assert result["ok"]
    assert Decimal(result["result"]) == Decimal("4")
    assert any("计算结果：4%" in message.value for message in at.success)
    assert any(expander.label == "查看完整工具记录" for expander in at.expander)


def test_real_fragment_is_visible_before_raw_record():
    from enterprise_agent import PROJECT_ROOT
    from enterprise_agent.catalog import DataCatalog

    catalog = DataCatalog(PROJECT_ROOT)
    match = catalog.find_pages("midea_2023", "研发投入金额", 1)["matches"][0]
    at = AppTest.from_file(str(APP), default_timeout=20).run()
    navigate_to(at, "资料与工具演示")
    selector = at.selectbox(key="tool_doc_id")
    index = next(i for i, label in enumerate(selector.options) if "midea_2023" in label)
    selector.select_index(index).run()
    page = next(element for element in at.number_input if element.label == "PDF 页码")
    page.set_value(match["pdf_page"])
    button = next(button for button in at.button if button.label == "读取片段")
    button.click().run()
    assert not at.exception
    result = at.session_state["last_tool_result"]["result"]
    assert "研发投入金额" in result["text"]
    assert any(code.value == result["text"] for code in at.code)
    assert any("PDF 页" in caption.value and "印刷页" in caption.value for caption in at.caption)
    assert any(expander.label == "查看完整工具记录" for expander in at.expander)


def test_ui_runs_without_access_to_evaluation(monkeypatch):
    original_open = Path.open

    def deny_evaluation(path, *args, **kwargs):
        if "evaluation" in path.parts:
            raise PermissionError("Evaluation labels must not enter the UI")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", deny_evaluation)
    at = AppTest.from_file(str(APP), default_timeout=20).run()
    assert not at.exception
    # Every historical entry remains reachable without reading evaluation labels.
    for page in (
        "知识核验", "RAG质量验收", "企业分析测试场景", "来源目录", "资料与工具演示",
        "运行记录", "数据评测规范", "知识沉淀", "研究结果与人工复核",
        "公开基准与版本对照", "公开基准增量优化", "经验形成与条件复用",
        "论文方法与知识演化", "知识库与经验流程", "十篇论文与经验研究",
    ):
        navigate_to(at, page)


def test_invalid_config_preserves_tools_and_hides_input(monkeypatch):
    import enterprise_agent.config as model_config

    def invalid_config(*args, **kwargs):
        raise ValueError("invalid_secret_input_that_must_not_be_displayed")

    monkeypatch.setattr(model_config, "load_config", invalid_config)
    at = AppTest.from_file(str(APP), default_timeout=20).run()
    assert not at.exception
    navigate_to(at, "企业分析测试场景")
    assert at.button(key="run_live_agent").disabled
    assert all("invalid_secret_input" not in error.value for error in at.error)
    navigate_to(at, "资料与工具演示")
    assert any(button.label == "执行计算" for button in at.button)
    assert all("invalid_secret_input" not in error.value for error in at.error)
