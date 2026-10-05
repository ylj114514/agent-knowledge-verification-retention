"""Managed-knowledge page contracts with temporary, explicit fictional sources."""

import hashlib
import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest


@pytest.fixture
def knowledge_page(tmp_path):
    from enterprise_agent.knowledge_store import KnowledgeStore

    corpus = tmp_path / "data/corpus"
    (corpus / "pages").mkdir(parents=True)
    (tmp_path / "data/raw").mkdir(parents=True)
    docs, texts = [], {}
    for period in ("2024", "2025"):
        doc_id = "syn_ui_" + period
        text = ("【明确虚构资料，仅用于页面契约测试】\n企业：虚构测试企业\n"
                f"报告期：{period}\n指标口径：合并范围研发投入总额。\n"
                "表格单位：人民币万元\n研发投入总额 | 100\n说明：包括费用化和资本化部分。")
        raw = text.encode("utf-8")
        (tmp_path / f"data/raw/{doc_id}.txt").write_bytes(raw)
        pages_path = f"data/corpus/pages/{doc_id}.json"
        (tmp_path / pages_path).write_text(json.dumps([{"pdf_page": 1, "printed_page": None,
            "text": text, "parse_status": "synthetic_fixture_checked"}], ensure_ascii=False), encoding="utf-8")
        docs.append({"doc_id": doc_id, "company": "虚构测试企业", "report_period": period,
                     "publication_date": str(int(period) + 1) + "-03-01", "is_synthetic": True,
                     "sha256": hashlib.sha256(raw).hexdigest(), "raw_path": f"data/raw/{doc_id}.txt",
                     "pages_path": pages_path, "url": None, "page_count": 1})
        texts[doc_id] = text
    (corpus / "catalog.json").write_text(json.dumps(docs, ensure_ascii=False), encoding="utf-8")
    evidence = {"evidence_id": "syn_ui_2024:p1:L1-7", "doc_id": "syn_ui_2024", "source_version": docs[0]["sha256"]}
    payload = {"kind": "fact", "title": "虚构单值研发事实", "body": "虚构测试企业2024年度研发投入为100万元。",
               "why_save": "用于检查有来源的知识审核与版本流程。", "metric_scope": "合并范围研发投入总额",
               "verification_plan": "复读对应原文件、行与单位。", "conditions": {"companies": ["虚构测试企业"],
               "report_periods": ["2024"], "metrics": ["研发投入总额"], "task_types": ["knowledge_verification"]},
               "fact": {"company": "虚构测试企业", "report_period": "2024", "metric": "研发投入总额", "value": "100", "unit": "万元"},
               "supporting_evidence": [evidence], "dependencies": [{"doc_id": "syn_ui_2024", "source_version": docs[0]["sha256"],
               "evidence_ids": [evidence["evidence_id"]]}], "is_synthetic": True}
    store = KnowledgeStore(tmp_path)
    card = store.submit_draft(payload, "local_student")
    script = (
        "import streamlit as st\nfrom pathlib import Path\n"
        "from enterprise_agent.audit import AuditStore\nfrom enterprise_agent.catalog import DataCatalog\n"
        "from enterprise_agent.config import ModelConfig\n"
        "from enterprise_agent.knowledge_ui import display_knowledge_workspace\n"
        "st.session_state.setdefault('ui_session_id','knowledge-ui-contract')\n"
        f"root=Path({str(tmp_path)!r})\ncatalog=DataCatalog(root)\n"
        "display_knowledge_workspace(root,catalog,AuditStore(root/'runtime/audit.sqlite3'),catalog.list_documents(),"
        "ModelConfig(),['No model configured'],lambda events:None)\n"
    )
    return AppTest.from_string(script, default_timeout=20).run(), store, card, texts, payload


def test_student_can_read_draft_but_cannot_review_or_claim_live_agent(knowledge_page):
    at, store, card, _, _ = knowledge_page
    assert not at.exception
    assert at.selectbox(key="knowledge_actor").value == "local_student"
    assert at.button(key="knowledge_review").disabled
    assert store.get_card(card["knowledge_id"], "local_student")["status"] == "draft"
    assert any("不是企业登录系统" in warning.value for warning in at.warning)
    assert any("尚未就绪" in info.value or "not_run" in info.value for info in at.info)
    assert any("不表示随后实际应用" in caption.value for caption in at.caption)
    assert any("实际检查或计算" in caption.value for caption in at.caption)


def test_review_requires_matching_original_quote_and_retains_versions(knowledge_page):
    at, store, card, texts, _ = knowledge_page
    at.selectbox(key="knowledge_actor").set_value("local_reviewer").run()
    assert not at.exception
    at.text_area(key="knowledge_review_reason").set_value("对照明确单值表及指标范围审核。")
    at.text_area(key="knowledge_review_rationale").set_value("原文公司、2024报告期、单值金额、单位和合并范围均已具体核对。")
    checks = [{"evidence_id": "syn_ui_2024:p1:L1-7", "quote": "不在原始资料中的文字",
               "assessment": "明确对照来源的检查说明。"}]
    at.text_area(key="knowledge_review_checks").set_value(json.dumps(checks, ensure_ascii=False)).run()
    at.button(key="knowledge_review").click().run()
    assert not at.exception
    assert at.error
    assert store.get_card(card["knowledge_id"], "local_student")["version"] == 1
    checks[0]["quote"] = texts["syn_ui_2024"]
    at.text_area(key="knowledge_review_checks").set_value(json.dumps(checks, ensure_ascii=False)).run()
    at.button(key="knowledge_review").click().run()
    assert not at.exception
    current = store.get_card(card["knowledge_id"], "local_student")
    assert current["status"] == "published" and current["version"] == 2
    history = store.history(card["knowledge_id"], "local_student")
    assert [value["version"] for value in history["revisions"]] == [1, 2]
    assert history["revisions"][0]["effective_status"] == "superseded"
    assert any("已发布" in caption.value for caption in at.caption)


def test_switching_identity_does_not_leak_cached_reviewer_only_card(knowledge_page):
    at, store, _, _, payload = knowledge_page
    private = store.submit_draft({**payload, "title": "私有角色测试", "body": "REVIEWER_ONLY_SENTINEL",
                                 "reader_ids": ["local_reviewer"]}, "local_reviewer")
    at.selectbox(key="knowledge_actor").set_value("local_reviewer").run()
    at.selectbox(key="knowledge_card").set_value(private["knowledge_id"]).run()
    at.session_state["knowledge_last_lookup"] = {"results": [private]}
    at.session_state["knowledge_last_action"] = private
    at.run()
    assert not at.exception
    at.selectbox(key="knowledge_actor").set_value("local_student").run()
    assert not at.exception
    assert "knowledge_last_lookup" not in at.session_state
    assert "knowledge_last_action" not in at.session_state
    assert private["knowledge_id"] not in at.selectbox(key="knowledge_card").options
    rendered = [value.value for group in (at.markdown, at.caption, at.json, at.code) for value in group]
    assert all("REVIEWER_ONLY_SENTINEL" not in str(value) for value in rendered)
    with pytest.raises(PermissionError):
        store.get_card(private["knowledge_id"], "local_student")


def test_ui_creates_unpublished_method_draft(knowledge_page):
    at, store, _, _, _ = knowledge_page
    at.selectbox(key="knowledge_draft_kind").set_value("method").run()
    at.text_input(key="knowledge_draft_title").set_value("先核表头的方法草稿")
    at.text_area(key="knowledge_draft_body").set_value("补读单位及年份表头后再解释金额。")
    at.text_input(key="knowledge_draft_why").set_value("重复任务可能遗漏单位，保存候选供审核。")
    at.text_area(key="knowledge_draft_steps").set_value("先定位原文\n读取表头\n分别检查单位与年份")
    at.text_area(key="knowledge_draft_exceptions").set_value("多列或跨页表不能自动确认。")
    at.text_area(key="knowledge_draft_verification").set_value("针对本次资料复读原文件。")
    at.run()
    at.button(key="knowledge_submit_draft").click().run()
    assert not at.exception
    cards = store.list_cards("local_student")
    saved = next(value for value in cards if value["title"] == "先核表头的方法草稿")
    assert saved["kind"] == "method" and saved["status"] == "draft"
    assert saved["reviewer"] is None


def test_new_annual_report_notification_does_not_invalidate_old_fact(knowledge_page):
    at, store, card, texts, _ = knowledge_page
    validation = {"source_checks": [{"evidence_id": "syn_ui_2024:p1:L1-7", "quote": texts["syn_ui_2024"],
                                    "assessment": "实际核对明确单值与单位、范围。"}],
                  "semantic_review": {"decision": "supports", "rationale": "引用的虚构原文完整支持2024单值事实及合并范围。"}}
    store.review(card["knowledge_id"], "approve", "local_reviewer", "页面通知回归的已审核夹具。", 1, validation=validation)
    at.selectbox(key="knowledge_actor").set_value("local_reviewer").run()
    at.selectbox(key="knowledge_new_source").set_value("syn_ui_2025")
    at.selectbox(key="knowledge_change_kind").set_value("new_annual_report")
    at.text_input(key="knowledge_source_reason").set_value("新年度资料不更正旧年度数据。")
    at.run()
    at.button(key="knowledge_notify").click().run()
    assert not at.exception
    current = store.get_card(card["knowledge_id"], "local_student")
    assert current["status"] == "published" and current["version"] == 2
    notice = at.session_state["knowledge_last_source_notice"]
    assert notice["change_kind"] == "new_annual_report"
    assert notice["affected"] == []


def test_page_never_opens_gold_labels(knowledge_page, monkeypatch):
    at, _, _, _, _ = knowledge_page
    original_open = Path.open

    def deny_gold(path, *args, **kwargs):
        if "evaluation" in path.parts or "verification_evaluation" in path.parts or "evaluation-only" in path.name:
            raise PermissionError("Gold inputs must not enter managed-knowledge UI")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", deny_gold)
    at.run()
    assert not at.exception


def test_public_tool_demo_preserves_pending_human_boundary(knowledge_page):
    at, store, card, _, _ = knowledge_page
    directory = store.root / "artifacts/knowledge_retention"
    directory.mkdir(parents=True)
    published = {**card, "version": 2, "status": "published", "validation": {
        "review_mode": "program_demo", "human_review_status": "pending"}}
    public = {"mode": "tool_demo", "model_calls": 0, "is_synthetic": True,
              "review_boundary": "独立人工审核尚未完成。",
              "publication_path": {"draft": card, "published": published},
              "checks": {"draft_excluded": True},
              "restart": {"actual_new_process": True, "published_knowledge_ids": [card["knowledge_id"]]},
              "unknown_private_debug": "DO_NOT_DISPLAY_SENTINEL"}
    (directory / "demo.public.json").write_text(json.dumps(public, ensure_ascii=False), encoding="utf-8")
    at.run()
    assert not at.exception
    assert any("独立人工审核仍待完成" in value.value for value in at.warning)
    tables = [value.value for value in at.dataframe]
    lifecycle = next(value for value in tables if "步骤" in value.columns)
    assert list(lifecycle["状态"]) == ["草稿", "已发布"]
    assert lifecycle.iloc[1]["人工复核"] == "pending"
    rendered = [value.value for group in (at.markdown, at.caption, at.json, at.code) for value in group]
    assert all("DO_NOT_DISPLAY_SENTINEL" not in str(value) for value in rendered)


def test_public_actual_k_runs_distinguish_read_use_and_pending_method(knowledge_page):
    at, store, card, _, _ = knowledge_page
    directory = store.root / "artifacts/knowledge_retention"
    directory.mkdir(parents=True)
    usage = {"knowledge_id": card["knowledge_id"], "version": 2, "read_id": "read_contract",
             "outcome": "needs_review", "tool_event_ids": [101, 103],
             "checks": {"causal_attribution": "not_established", "matched_check_ids": []},
             "unknown_private_debug": "LIVE_DO_NOT_DISPLAY_SENTINEL"}
    report = {"mode": "live_agent", "model": {"model_name": "test-interface-contract"},
              "boundary": "页面合同测试样例，不是实际模型运行。", "cases": [
                  {"id": "contract_supported", "mode": "live_agent", "task_id": "task_contract_1",
                   "session_id": "session_contract_1", "run_status": "completed", "model_calls": 7, "tool_calls": 8,
                   "verification_statuses": ["supported"], "actual_source_event_ids": [101], "actual_check_event_ids": [103],
                   "knowledge_ids_and_versions": [{"knowledge_id": card["knowledge_id"], "version": 2}],
                   "knowledge": {"reads": [{"read_id": "read_contract", "knowledge_id": card["knowledge_id"], "version": 2}],
                                 "usage": [usage]}},
                  {"id": "contract_missing", "mode": "live_agent", "task_id": "task_contract_2",
                   "session_id": "session_contract_2", "run_status": "completed", "model_calls": 7, "tool_calls": 8,
                   "verification_statuses": ["insufficient_evidence"], "knowledge": {"reads": [], "usage": []}}]}
    (directory / "live-agent.public.json").write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    at.run()
    assert not at.exception
    tables = [value.value for value in at.dataframe]
    cases = next(value for value in tables if "会话 ID" in value.columns)
    assert list(cases["会话 ID"]) == ["session_contract_1", "session_contract_2"]
    assert list(cases["模型调用"]) == [7, 7]
    uses = next(value for value in tables if "使用结果" in value.columns)
    assert uses.iloc[0]["使用结果"] == "needs_review"
    assert uses.iloc[0]["后续工具事件 ID"] == "101, 103"
    assert any("不能由这些样例宣称" in value.value for value in at.warning)
    assert any("本次没有保存知识使用观察" in value.value for value in at.info)
    rendered = [value.value for group in (at.markdown, at.caption, at.json, at.code) for value in group]
    assert all("LIVE_DO_NOT_DISPLAY_SENTINEL" not in str(value) for value in rendered)
