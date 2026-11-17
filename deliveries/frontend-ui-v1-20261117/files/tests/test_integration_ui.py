"""UI contracts with isolated temporary state, never public accuracy results."""

import json
import hashlib
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

from enterprise_agent.integration_ui import (
    memory_caption,
    load_latest_smoke,
    list_smoke_batches,
    load_smoke_batch,
    trusted_claim_context,
    workflow_snapshot,
)
from test_knowledge_ui import knowledge_page as knowledge_page


def test_context_is_only_claim_scope_not_labels_identity_or_document_permissions():
    claim = {"company": "Example", "report_period": "2024", "row_label": "R&D",
             "answer": "SECRET_LABEL", "actor_id": "local_reviewer", "doc_ids": ["restricted"]}
    context = trusted_claim_context(claim, "2025-03-01")
    assert context == {"companies": ["Example"], "report_periods": ["2024"],
                       "metrics": ["R&D"], "task_types": ["knowledge_verification"],
                       "available_on": "2025-03-01"}
    assert trusted_claim_context({})["companies"] == []
    assert "SECRET_LABEL" not in json.dumps(context)


def test_k_caption_does_not_claim_memory_disabled_or_successful_reuse():
    assert "未启用" not in memory_caption("K")
    assert "以本次记录为准" in memory_caption("K")
    assert "未启用" in memory_caption("V")


def test_snapshot_missing_runtime_is_read_only(tmp_path):
    result = workflow_snapshot(tmp_path, [{"doc_id": "a", "is_synthetic": True}])
    assert result["counts"] == {"documents": 1, "real_documents": 0, "synthetic_documents": 1,
                                "runs": 0, "verification_candidates": 0}
    assert not (tmp_path / "runtime").exists()


def test_snapshot_preserves_real_contract_and_tool_demo_modes(tmp_path):
    from enterprise_agent.audit import AuditStore
    from enterprise_agent.verification_store import VerificationStore
    audit = AuditStore(tmp_path / "runtime/audit.sqlite3")
    VerificationStore(tmp_path / "runtime/verification.sqlite3")
    # Explicit fixture events verify presentation only, not actual model calls.
    for mode in ("live_agent", "tool_demo", "contract_test"):
        audit.start_run("UI fixture only", [], mode=mode, model_info={"variant": "K"})
    before = (tmp_path / "runtime/audit.sqlite3").read_bytes()
    result = workflow_snapshot(tmp_path, [])
    assert result["counts"]["runs"] == 3
    assert result["recent_execution_modes"] == {"contract_test": 1, "tool_demo": 1, "live_agent": 1}
    assert before == (tmp_path / "runtime/audit.sqlite3").read_bytes()


def _verification_page(tmp_path, monkeypatch):
    import enterprise_agent.verification_ui as module
    calls = []

    def contract_run(*args, **kwargs):
        calls.append({"args": args, "kwargs": kwargs})
        return {"task_id": "ui_contract", "status": "contract_only", "mode": "contract_test",
                "variant": kwargs["variant"], "model_calls": 0, "tool_calls": 0,
                "report": None, "knowledge": {"outcome": "not_queried"}}

    monkeypatch.setattr(module, "_examples", lambda *_args: [])
    monkeypatch.setattr(module, "run_agent", contract_run)
    script = (
        "import streamlit as st\nfrom pathlib import Path\n"
        "from enterprise_agent.config import ModelConfig\n"
        "from enterprise_agent.verification_ui import display_verification_workspace\n"
        "from types import SimpleNamespace\n"
        "st.session_state.setdefault('ui_session_id','ui-contract-session')\n"
        f"root=Path({str(tmp_path)!r})\n"
        "documents=[{'doc_id':'fixture','company':'Example','report_period':'2024','is_synthetic':True}]\n"
        "display_verification_workspace(root,documents,None,SimpleNamespace(events=lambda task:[]),"
        "ModelConfig(model_name='UI-contract-not-a-model'),[],{},None,lambda x:None,lambda x:None)\n"
    )
    at = AppTest.from_string(script, default_timeout=20).run()
    at.text_area(key="verification_statement").set_value("Example研发投入100万元。")
    at.text_input(key="verification_company").set_value("Example")
    at.text_input(key="verification_report_period").set_value("2024")
    at.text_input(key="verification_row_label").set_value("研发投入")
    at.multiselect(key="verification_documents").set_value(["fixture"]).run()
    return at, calls


def test_editable_claim_defaults_to_v_without_managed_options(tmp_path, monkeypatch):
    at, calls = _verification_page(tmp_path, monkeypatch)
    assert not at.exception
    assert at.selectbox(key="verification_variant").value == "V"
    at.button(key="run_verification_agent").click().run()
    assert not at.exception
    options = calls[-1]["kwargs"]
    assert options["variant"] == "V" and options["knowledge_options"] is None
    assert options["claims"][0]["statement"] == "Example研发投入100万元。"


def test_editable_k_uses_trusted_program_settings_and_reports_changes(tmp_path, monkeypatch):
    at, calls = _verification_page(tmp_path, monkeypatch)
    at.selectbox(key="verification_variant").set_value("K").run()
    at.text_input(key="verification_knowledge_available").set_value("2025-03-01").run()
    at.button(key="run_verification_agent").click().run()
    assert not at.exception
    options = calls[-1]["kwargs"]
    assert options["variant"] == "K"
    assert options["knowledge_options"] == {"actor_id": "local_student", "delivery_version": "managed_delivery_v1",
                                             "calling_mode": "program_prefetch", "representation": "compact_v1"}
    assert options["knowledge_context"]["companies"] == ["Example"]
    assert "doc_ids" not in options["knowledge_context"]
    assert options["retrieval_options"] == {"available_on": "2025-03-01"}
    assert options["claims"][0]["statement"] == "Example研发投入100万元。"
    at.selectbox(key="verification_knowledge_mode").set_value("autonomous").run()
    assert any("这是上一次输入的结果" in warning.value for warning in at.warning)
    assert any("not_queried" in value.value for value in at.json)


def test_invalid_k_cutoff_prevents_run(tmp_path, monkeypatch):
    at, calls = _verification_page(tmp_path, monkeypatch)
    at.selectbox(key="verification_variant").set_value("K").run()
    at.text_input(key="verification_knowledge_available").set_value("tomorrow").run()
    assert not at.exception
    assert at.button(key="run_verification_agent").disabled
    assert calls == []


def test_workflow_does_not_run_health_check_on_load(tmp_path, monkeypatch):
    calls = []
    fake = SimpleNamespace(inspect_knowledge_base=lambda root: calls.append(root) or {"status": "fixture_check"})
    monkeypatch.setitem(sys.modules, "enterprise_agent.kb_health", fake)
    script = ("from pathlib import Path\nfrom enterprise_agent.integration_ui import render_integration_workspace\n"
              f"render_integration_workspace(Path({str(tmp_path)!r}),[])\n")
    at = AppTest.from_string(script).run()
    assert not at.exception and calls == []
    assert not (tmp_path / "runtime").exists()
    assert any("尚未运行" in value.value for value in at.info)
    at.button(key="integration_inspect_kb").click().run()
    assert not at.exception and calls == [tmp_path]
    assert any("fixture_check" in value.value for value in at.json)


def test_changed_evidence_scope_hides_old_content(tmp_path, monkeypatch):
    fake = SimpleNamespace(inspect_knowledge_evidence=lambda *_args: {"raw_text": "PRIOR_EVIDENCE_SENTINEL"})
    monkeypatch.setitem(sys.modules, "enterprise_agent.kb_health", fake)
    script = ("from pathlib import Path\nfrom enterprise_agent.integration_ui import render_integration_workspace\n"
              f"render_integration_workspace(Path({str(tmp_path)!r}),[{{'doc_id':'fixture'}}])\n")
    at = AppTest.from_string(script).run()
    at.text_input(key="integration_evidence_id").set_value("fixture:p1:L1-2")
    at.multiselect(key="integration_evidence_documents").set_value(["fixture"]).run()
    at.button(key="integration_inspect_evidence").click().run()
    assert any("PRIOR_EVIDENCE_SENTINEL" in value.value for value in at.json)
    at.multiselect(key="integration_evidence_documents").set_value([]).run()
    assert not at.exception
    assert all("PRIOR_EVIDENCE_SENTINEL" not in value.value for value in at.json)


def test_validation_receipt_ui_keeps_pending_and_history_separate(monkeypatch):
    import enterprise_agent.knowledge_ui as module
    fake = SimpleNamespace(KnowledgeValidationReceipts=lambda _store: SimpleNamespace(
        summary_for_card=lambda *_args: {"current_version": 3, "counts": {"pass": 0, "fail": 1, "pending": 2},
                                        "counts_by_kind": {"program_source_integrity": {"pass": 0, "fail": 1, "pending": 0},
                                                           "program_observation": {"pass": 0, "fail": 0, "pending": 2}},
                                        "current_receipts": [{"state": "pending"}],
                                        "historical_receipts": [{"version": 1, "state": "pass"}],
                                        "effectiveness_proven": False}))
    monkeypatch.setitem(sys.modules, "enterprise_agent.knowledge_receipts", fake)
    assert module is not None
    at = AppTest.from_string(
        "from enterprise_agent.knowledge_ui import _validation_receipts\n"
        "_validation_receipts(None,{'knowledge_id':'fixture','version':3},'local_student')\n").run()
    assert not at.exception
    assert any("通过 0；失败 1；待核 2" in value.value for value in at.markdown)
    assert any("不是因果改善证明" in value.value for value in at.caption)
    assert list(at.dataframe[0].value["验证类型"]) == ["程序来源完整性", "程序执行观察"]
    assert not at.button


def test_snapshot_unrecognized_database_reports_error_without_overwriting(tmp_path):
    path = tmp_path / "runtime/audit.sqlite3"
    path.parent.mkdir()
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE unrelated (value TEXT)")
    script = ("from pathlib import Path\nfrom enterprise_agent.integration_ui import render_integration_workspace\n"
              f"render_integration_workspace(Path({str(tmp_path)!r}),[])\n")
    before = path.read_bytes()
    at = AppTest.from_string(script).run()
    assert not at.exception and before == path.read_bytes()
    assert any("读取失败" in value.value for value in at.warning)


def test_historical_entries_and_no_disabled_k_caption_remain_in_source():
    from enterprise_agent.workspace_ui import PAGE_GROUPS

    source = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
    pages = [page for group in PAGE_GROUPS.values() for page in group]
    assert len(pages) == len(set(pages))
    assert set(pages) == {
        "工作台", "知识核验", "RAG质量验收", "企业分析测试场景", "来源目录",
        "资料与工具演示", "运行记录", "数据评测规范", "知识沉淀", "研究结果与人工复核",
        "公开基准与版本对照", "公开基准增量优化", "经验形成与条件复用",
        "论文方法与知识演化", "知识库与经验流程", "十篇论文与经验研究",
    }
    assert "跨会话长期记忆：未启用" not in source


def test_validation_buttons_save_actual_receipts_without_publishing(knowledge_page):
    from enterprise_agent.audit import AuditStore
    from enterprise_agent.knowledge_receipts import KnowledgeValidationReceipts
    at, store, card, _, _ = knowledge_page
    at.button(key="knowledge_validation_sources").click().run()
    assert not at.exception
    rows = KnowledgeValidationReceipts(store).list_for_card(card["knowledge_id"], "local_student")
    assert rows[0]["kind"] == "program_source_integrity"
    assert rows[0]["semantic_status"] == "pending"
    audit = AuditStore(store.audit_db_path)
    run = audit.start_run("Explicit isolated UI contract, no live model", [], mode="contract_test")
    audit.finish_run(run["task_id"], status="completed", report=None,
                     termination_reason="ui_contract_finished", model_calls=0, tool_calls=0)
    at.text_input(key="knowledge_validation_task").set_value(run["task_id"]).run()
    at.button(key="knowledge_validation_attach").click().run()
    assert not at.exception
    rows = KnowledgeValidationReceipts(store).list_for_card(card["knowledge_id"], "local_student")
    assert rows[-1]["task_id"] == run["task_id"]
    assert rows[-1]["run_mode"] == "contract_test" and rows[-1]["outcome"] == "pending"
    assert rows[-1]["audit_snapshot"]["run"]["model_calls"] == 0
    current = store.get_card(card["knowledge_id"], "local_student")
    assert current["status"] == "draft" and current["version"] == 1 and current["reviewer"] is None


def test_manual_published_lookup_receives_task_documents(knowledge_page):
    at, store, card, texts, _ = knowledge_page
    store.review(card["knowledge_id"], "approve", "local_reviewer", "仅隔离界面契约检查，核对虚构单值来源。", 1,
                 validation={"source_checks": [{"evidence_id": "syn_ui_2024:p1:L1-7", "quote": texts["syn_ui_2024"],
                                                "assessment": "核对实际夹具公司、年度、指标与单位。"}],
                             "semantic_review": {"decision": "supports", "rationale": "原始虚构夹具完整支持单值说法，仅程序界面合同。"}})
    assert at.button(key="knowledge_lookup").disabled
    at.multiselect(key="knowledge_lookup_documents").set_value(["syn_ui_2024"])
    at.multiselect(key="knowledge_lookup_companies").set_value(["虚构测试企业"])
    at.multiselect(key="knowledge_lookup_periods").set_value(["2024"])
    at.text_input(key="knowledge_lookup_metrics").set_value("研发投入总额").run()
    at.button(key="knowledge_lookup").click().run()
    assert not at.exception
    found = at.session_state["knowledge_last_lookup"]
    assert found["context"]["doc_ids"] == ["syn_ui_2024"]
    assert card["knowledge_id"] in {row["knowledge_id"] for row in found["results"]}
    at.multiselect(key="knowledge_lookup_documents").set_value([]).run()
    assert at.button(key="knowledge_lookup").disabled
    assert any("之前结果不会显示为本次结果" in value.value for value in at.info)


def _smoke_fixture(tmp_path, stamp="20261012T010203123456Z"):
    directory = tmp_path / "artifacts/kb_integration/ki-v1/live" / stamp
    directory.mkdir(parents=True)
    case = {"input": {"doc_id": "fixture", "claim": {"statement": "Explicit synthetic UI contract only"}},
            "result": {"task_id": "fixture_case", "variant": "K", "mode": "contract_test", "status": "completed",
                       "model_calls": 0, "tool_calls": 0, "elapsed_seconds": 0,
                       "report": {"records": [{"status": "insufficient_evidence", "evidence": []}]},
                       "knowledge": {"delivery_v3": {"outcome": "no_applicable_after_query"}}},
            "audit": {"events": []}}
    raw = json.dumps(case).encode()
    (directory / "fixture-K.json").write_bytes(raw)
    summary = {"protocol": "ki-v1-engineering-smoke", "accuracy": None, "model_calls": 0,
               "reported_tokens": 0, "unknown_usage_calls": 0, "per_run": [{"task_id": "fixture_case"}],
               "files": [{"path": "fixture-K.json", "sha256": hashlib.sha256(raw).hexdigest()}]}
    (directory / "summary.public.json").write_text(json.dumps(summary), encoding="utf-8")
    return directory, summary


def test_smoke_replay_keeps_contract_mode_separate_from_live_and_score(tmp_path):
    _smoke_fixture(tmp_path)
    result = load_latest_smoke(tmp_path)
    assert result["status"] == "ready" and result["summary"]["accuracy"] is None
    script = ("from pathlib import Path\nfrom enterprise_agent.integration_ui import display_smoke_replay\n"
              f"display_smoke_replay(Path({str(tmp_path)!r}))\n")
    at = AppTest.from_string(script).run()
    assert not at.exception
    assert at.metric[0].value == "1 / 0"
    assert at.metric[1].value == "1" and at.metric[2].value == "未评分"
    assert any("契约测试" in value.value for value in at.warning)
    assert at.dataframe[0].value.iloc[0]["逐条核验状态"] == "insufficient_evidence"
    assert at.dataframe[0].value.iloc[0]["经验观察"] == "no_applicable_after_query"
    assert not at.button


def test_latest_incomplete_smoke_does_not_fallback_to_old_success(tmp_path):
    directory, _ = _smoke_fixture(tmp_path)
    (directory.parent / "20261012T020203123456Z").mkdir()
    result = load_latest_smoke(tmp_path)
    assert result["status"] == "incomplete" and result["cases"] == []


@pytest.mark.parametrize("failure", ["checksum", "traversal", "duplicate", "count"])
def test_smoke_public_manifest_rejects_invalid_files(tmp_path, failure):
    directory, summary = _smoke_fixture(tmp_path)
    if failure == "checksum":
        summary["files"][0]["sha256"] = "0" * 64
    elif failure == "traversal":
        summary["files"][0]["path"] = "../outside.json"
    elif failure == "duplicate":
        summary["files"].append(summary["files"][0])
    else:
        summary["per_run"] = []
    (directory / "summary.public.json").write_text(json.dumps(summary), encoding="utf-8")
    with pytest.raises(ValueError):
        load_latest_smoke(tmp_path)


def test_smoke_refuses_symbolic_path_before_read(tmp_path, monkeypatch):
    directory, _ = _smoke_fixture(tmp_path)
    original = Path.is_symlink
    # Deterministic metadata simulation tests the no-linked-path branch on
    # Windows without needing system privilege to create a symlink.
    monkeypatch.setattr(Path, "is_symlink", lambda path: path == directory or original(path))
    with pytest.raises(ValueError, match="Linked"):
        load_latest_smoke(tmp_path)


def test_explicit_smoke_batch_selection_preserves_incomplete_latest(tmp_path):
    old, _ = _smoke_fixture(tmp_path)
    latest = "20261012T020203123456Z"
    (old.parent / latest).mkdir()
    assert list_smoke_batches(tmp_path) == [latest, old.name]
    assert load_latest_smoke(tmp_path)["status"] == "incomplete"
    assert load_smoke_batch(tmp_path, old.name)["status"] == "ready"
    script = ("from pathlib import Path\nfrom enterprise_agent.integration_ui import display_smoke_replay\n"
              f"display_smoke_replay(Path({str(tmp_path)!r}))\n")
    at = AppTest.from_string(script).run()
    assert not at.exception and not at.metric
    assert at.selectbox(key="integration_smoke_batch").value == latest
    at.selectbox(key="integration_smoke_batch").set_value(old.name).run()
    assert not at.exception and at.metric[0].value == "1 / 0"
    assert any(old.name in value.value for value in at.caption)
    # Manual replay must not alter what the separate latest API returns.
    assert load_latest_smoke(tmp_path)["status"] == "incomplete"


@pytest.mark.parametrize("batch", ["../20261012T010203123456Z", "D:/outside", "20261012T999999000000Z", "", None])
def test_explicit_smoke_batch_refuses_paths_and_unknown_names(tmp_path, batch):
    _smoke_fixture(tmp_path)
    with pytest.raises(ValueError):
        load_smoke_batch(tmp_path, batch)


def test_selected_method_draft_keeps_failed_source_and_pending_review_visible(tmp_path):
    directory, summary = _smoke_fixture(tmp_path)
    draft = {"drafts": [], "model_method_drafts": [{"card": {"knowledge_id": "fixture_pending", "status": "draft"},
              "source_validation": {"outcome": "fail"}, "independent_development_validation": "not_run", "human_review": "pending"}],
             "published": 0, "human_review": "pending"}
    raw = json.dumps(draft).encode()
    (directory / "drafts-and-receipts.public.json").write_bytes(raw)
    summary["files"].append({"path": "drafts-and-receipts.public.json", "sha256": hashlib.sha256(raw).hexdigest()})
    (directory / "summary.public.json").write_text(json.dumps(summary), encoding="utf-8")
    script = ("from pathlib import Path\nfrom enterprise_agent.integration_ui import display_smoke_replay\n"
              f"display_smoke_replay(Path({str(tmp_path)!r}))\n")
    at = AppTest.from_string(script).run()
    assert not at.exception
    frame = at.dataframe[-1].value
    assert frame.iloc[0]["来源检查"] == "fail"
    assert frame.iloc[0]["独立开发验证"] == "not_run"
    assert frame.iloc[0]["人工审核"] == "pending" and frame.iloc[0]["发布状态"] == "draft"
