import pytest

from enterprise_agent.public_benchmark_ui import read_public_artifact
from ui_navigation import navigate_to


def test_public_result_allowlist_and_missing_artifact(tmp_path):
    assert read_public_artifact(tmp_path, "pb-v1", "freeze.public.json") is None
    with pytest.raises(ValueError):
        read_public_artifact(tmp_path, "pb-v1", "../../config/model.json")
    with pytest.raises(ValueError):
        read_public_artifact(tmp_path, "pb-v1", "evaluator/test.jsonl")


def test_existing_app_preserves_historical_entries_and_adds_public_page(monkeypatch):
    from pathlib import Path

    from streamlit.testing.v1 import AppTest
    monkeypatch.delenv("ENTERPRISE_AGENT_API_KEY", raising=False)
    app = Path(__file__).resolve().parents[1] / "app.py"
    result = AppTest.from_file(str(app), default_timeout=30).run()
    assert not result.exception
    navigate_to(result, "研究结果与人工复核")
    navigate_to(result, "公开基准与版本对照")
    assert any("公开基准与知识调用对照" in item.value for item in result.subheader)
    assert any("原始待核验说法" in item.value for item in result.markdown)
