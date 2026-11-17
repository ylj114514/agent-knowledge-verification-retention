"""Keep unsent inputs across navigation without retaining reviewer privileges."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from test_knowledge_ui import knowledge_page as knowledge_page
from test_rag_ui import rag_page as rag_page
from ui_navigation import navigate_to


APP = Path(__file__).resolve().parents[1] / "app.py"


def test_analysis_unsent_variant_scope_preset_and_question_survive_navigation(rag_page):
    at, _, source = rag_page
    navigate_to(at, "企业分析测试场景")
    at.selectbox(key="agent_variant").set_value("A").run()
    selected = [source["doc_id"]]
    at.multiselect(key="selected_documents").set_value(selected)
    at.selectbox(key="analysis_preset").set_value("证据不足").run()
    question = "仅保留未提交输入：核对当前来源的研发口径，不执行真实模型。"
    at.text_area(key="question").set_value(question).run()
    assert not at.exception

    navigate_to(at, "工作台")
    navigate_to(at, "企业分析测试场景")
    assert at.selectbox(key="agent_variant").value == "A"
    assert at.multiselect(key="selected_documents").value == selected
    assert at.selectbox(key="analysis_preset").value == "证据不足"
    assert at.text_area(key="question").value == question
    assert "last_agent_run" not in at.session_state


def test_retrieval_unsent_document_scope_and_query_survive_navigation(rag_page):
    at, _, source = rag_page
    navigate_to(at, "资料与工具演示")
    selected = [source["doc_id"]]
    query = "未提交检索输入：研发费用与资本化部分的范围"
    at.multiselect(key="retrieval_documents").set_value(selected)
    at.text_input(key="retrieval_query").set_value(query).run()
    assert not at.exception

    navigate_to(at, "工作台")
    navigate_to(at, "资料与工具演示")
    assert at.multiselect(key="retrieval_documents").value == selected
    assert at.text_input(key="retrieval_query").value == query
    assert "last_rag_search" not in at.session_state
    assert "last_rag_read" not in at.session_state


def _knowledge_app(knowledge_page, monkeypatch):
    import enterprise_agent

    _, store, _, _, _ = knowledge_page
    monkeypatch.setattr(enterprise_agent, "PROJECT_ROOT", store.root)
    at = AppTest.from_file(str(APP), default_timeout=30).run()
    return navigate_to(at, "知识沉淀")


def test_student_unsent_knowledge_draft_survives_navigation(knowledge_page, monkeypatch):
    _, store, _, _, _ = knowledge_page
    at = _knowledge_app(knowledge_page, monkeypatch)
    before = store.list_cards("local_student")
    title = "未提交的导航契约草稿"
    body = "仅保留编辑中的输入；未提交、未审核、未发布。"
    at.text_input(key="knowledge_draft_title").set_value(title)
    at.text_area(key="knowledge_draft_body").set_value(body).run()
    assert not at.exception

    navigate_to(at, "工作台")
    navigate_to(at, "知识沉淀")
    assert at.selectbox(key="knowledge_actor").value == "local_student"
    assert at.text_input(key="knowledge_draft_title").value == title
    assert at.text_area(key="knowledge_draft_body").value == body
    assert store.list_cards("local_student") == before


def test_leaving_reviewer_page_resets_identity_and_private_card_cache(knowledge_page, monkeypatch):
    _, store, _, _, payload = knowledge_page
    private = store.submit_draft({
        **payload, "title": "仅审核者可见的导航契约卡片",
        "body": "NAVIGATION_REVIEWER_ONLY_SENTINEL", "reader_ids": ["local_reviewer"],
    }, "local_reviewer")
    at = _knowledge_app(knowledge_page, monkeypatch)
    at.selectbox(key="knowledge_actor").set_value("local_reviewer").run()
    at.selectbox(key="knowledge_card").set_value(private["knowledge_id"]).run()
    at.session_state["knowledge_last_lookup"] = {"results": [private]}
    at.session_state["knowledge_last_action"] = private
    at.run()
    assert not at.exception

    navigate_to(at, "工作台")
    navigate_to(at, "知识沉淀")
    assert at.selectbox(key="knowledge_actor").value == "local_student"
    assert at.button(key="knowledge_review").disabled
    assert "knowledge_last_lookup" not in at.session_state
    assert "knowledge_last_action" not in at.session_state
    assert private["knowledge_id"] not in at.selectbox(key="knowledge_card").options
    rendered = [
        element.value
        for collection in (at.markdown, at.caption, at.json, at.code)
        for element in collection
    ]
    assert all("NAVIGATION_REVIEWER_ONLY_SENTINEL" not in str(value) for value in rendered)
    assert all("NAVIGATION_REVIEWER_ONLY_SENTINEL" not in str(table.value) for table in at.dataframe)
    with pytest.raises(PermissionError):
        store.get_card(private["knowledge_id"], "local_student")
