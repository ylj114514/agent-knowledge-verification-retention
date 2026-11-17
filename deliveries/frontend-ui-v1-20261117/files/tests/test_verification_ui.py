"""Verification UI contracts do not call a model or load benchmark labels."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

from ui_navigation import navigate_to

APP = Path(__file__).resolve().parents[1] / "app.py"


def _page(monkeypatch):
    monkeypatch.delenv("ENTERPRISE_AGENT_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    at = AppTest.from_file(str(APP), default_timeout=30).run()
    return navigate_to(at, "知识核验")


def test_verification_is_reachable_and_live_execution_is_not_faked(monkeypatch):
    at = _page(monkeypatch)
    assert not at.exception
    assert at.title[0].value == "知识核验"
    assert at.radio(key="workspace_page").value == "知识核验"
    assert at.button(key="run_verification_agent").disabled
    assert not at.button(key="run_verification_tool_demo").disabled
    assert any("模型调用为零" in caption.value for caption in at.caption)
    assert not any(button.label in {"发布长期记忆", "应用修订", "覆盖原文"} for button in at.button)


def test_simulated_claim_does_not_change_registered_evidence(monkeypatch):
    at = _page(monkeypatch)
    original_id = at.text_area(key="verification_evidence_ids").value
    original_version = at.text_input(key="verification_source_version").value
    at.selectbox(key="verification_example").set_value("wrong_unit").run()
    assert not at.exception
    assert at.text_input(key="verification_unit").value == "亿元"
    assert at.text_area(key="verification_evidence_ids").value == original_id
    assert at.text_input(key="verification_source_version").value == original_version
    assert any("人为模拟错误" in warning.value for warning in at.warning)
    at.selectbox(key="verification_example").set_value("wrong_period").run()
    assert at.text_input(key="verification_report_period").value == "2024"
    assert at.text_area(key="verification_evidence_ids").value == original_id


def test_invalid_numeric_input_prevents_checks(monkeypatch):
    at = _page(monkeypatch)
    at.text_input(key="verification_value").set_value("NaN").run()
    assert not at.exception
    assert at.button(key="run_verification_tool_demo").disabled
    assert at.button(key="run_verification_agent").disabled


def test_verification_statement_survives_leaving_and_returning(monkeypatch):
    at = _page(monkeypatch)
    statement = "页面间保留输入：仅用于 UI 契约，不执行工具。"
    at.text_area(key="verification_statement").set_value(statement).run()
    assert not at.exception
    navigate_to(at, "工作台")
    navigate_to(at, "知识核验")
    assert at.text_area(key="verification_statement").value == statement
    assert "last_verification_run" not in at.session_state


def test_changed_input_is_flagged_and_sample_switch_keeps_saved_history(monkeypatch):
    from enterprise_agent import PROJECT_ROOT
    from enterprise_agent.audit import AuditStore
    from enterprise_agent.verification_store import VerificationStore

    at = _page(monkeypatch)
    at.button(key="run_verification_tool_demo").click().run()
    assert not at.exception
    run = at.session_state["last_verification_run"]
    assert run["status"] == "completed" and run["mode"] == "tool_demo"
    assert run["model_calls"] == 0
    record = run["report"]["records"][0]
    candidates = VerificationStore(PROJECT_ROOT / "runtime/verification.sqlite3")
    audit = AuditStore(PROJECT_ROOT / "runtime/audit.sqlite3")
    saved_record = candidates.get_record(record["record_id"])
    saved_run = audit.export_run(run["task_id"])

    at.text_input(key="verification_unit").set_value("亿元").run()
    assert not at.exception
    assert at.session_state["last_verification_run"]["task_id"] == run["task_id"]
    assert any("这是上一次输入的结果" in warning.value for warning in at.warning)

    at.selectbox(key="verification_example").set_value("wrong_unit").run()
    assert not at.exception
    assert "last_verification_run" not in at.session_state
    assert "last_verification_input_fingerprint" not in at.session_state
    assert candidates.get_record(record["record_id"]) == saved_record
    assert audit.export_run(run["task_id"]) == saved_run
    assert record["record_id"] in at.selectbox(key="verification_history_record").options


def test_examples_are_public_inputs_not_answer_labels(monkeypatch):
    from enterprise_agent import PROJECT_ROOT
    from enterprise_agent.verification import VerificationClaim
    from enterprise_agent.verification_examples import load_verification_examples

    original_open = Path.open

    def deny_labels(path, *args, **kwargs):
        if "evaluation" in path.parts:
            raise PermissionError("UI examples may not load gold labels")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", deny_labels)
    examples = load_verification_examples(PROJECT_ROOT)
    assert len(examples) == 6
    for example in examples:
        assert set(example["doc_ids"]) <= {"syn_yunfan_2023", "syn_lumen_2024"}
        assert not {"gold_status", "expected_status", "answer"}.intersection(example)
        assert not {"gold_status", "expected_status", "answer"}.intersection(example["claim"])
        VerificationClaim.model_validate(example["claim"])
    omitted = next(item["claim"] for item in examples if item["id"] == "context_omission")
    assert "费用化和资本化部分" in omitted["required_context"]
    assert "费用化和资本化部分" not in omitted["submitted_text"]


def test_record_period_display_accepts_current_schema_and_older_records():
    base = {"claim_id": "display_contract", "statement": "仅用于页面契约测试的说法。",
            "status": "needs_human_review", "evidence": []}
    script = "from enterprise_agent.verification_ui import display_verification_record\n"
    legacy = AppTest.from_string(script + f"display_verification_record({base!r})").run()
    assert not legacy.exception
    legacy_with_value = {**base, "value_period": "2023"}
    at = AppTest.from_string(script + f"display_verification_record({legacy_with_value!r})").run()
    assert not at.exception
    assert any("引用资料覆盖期：未确认" in caption.value for caption in at.caption)
    current = {**base, "value_period": "2023", "source_cover_periods": [
        {"doc_id": "haier_2024", "source_cover_period": "2024"},
        {"doc_id": "syn_yunfan_2023", "source_cover_period": "2023"},
    ]}
    at = AppTest.from_string(script + f"display_verification_record({current!r})").run()
    assert not at.exception
    period_caption = next(caption.value for caption in at.caption if "待核验数值所属期" in caption.value)
    assert "待核验数值所属期：2023" in period_caption
    assert "haier_2024：2024" in period_caption
    assert "syn_yunfan_2023：2023" in period_caption
