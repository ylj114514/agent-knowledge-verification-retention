"""Engineering UI/reader checks; injected fixtures are never benchmark scores."""
import importlib.util
import json
from pathlib import Path

import pytest

try:
    from enterprise_agent import public_iteration_ui as page
except ImportError:
    location = Path(__file__).with_name("public_iteration_ui.py")
    spec = importlib.util.spec_from_file_location("staged_public_iteration_ui", location)
    page = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(page)


def configuration(mode="live_agent"):
    return {"schema_version": "public-iteration-round-v1", "version": "pb-v2",
            "round_id": "dev-contract-fixture", "execution_mode": mode,
            "task_ids": ["one", "two"], "groups": ["V", "K_P"], "split": "dev"}


def record(sample="one", group="V", *, correct=True, mode="live_agent", status="completed"):
    return {"sample_id": sample, "group": group,
            "result": {"mode": mode, "status": status, "model_calls": 2, "tool_calls": 3},
            "score": {"official_binary_correct": correct, "prediction_coverage": 1,
                      "actual_live_execution": mode == "live_agent"},
            "knowledge_usage_v3": {"outcome": "needs_human_review"}}


def test_reader_rejects_private_and_unregistered_paths(tmp_path):
    for name in ["../../../config/model.json", "training/initial-knowledge.sqlite3",
                 "../pb-v1/freeze.public.json", "records/result.json", "config/model.json", None]:
        with pytest.raises(ValueError):
            page.read_iteration_public(tmp_path, name)


def test_round_results_need_matching_registered_configuration(tmp_path):
    target = tmp_path / "artifacts/public_benchmark/pb-v2/dev-contract-fixture"
    target.mkdir(parents=True)
    (target / "summary.public.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError):
        page.read_iteration_public(tmp_path, "dev-contract-fixture/summary.public.json")
    cfg = configuration()
    cfg["version"] = "pb-v1"
    (target / "configuration.public.json").write_text(json.dumps(cfg), encoding="utf-8")
    with pytest.raises(ValueError):
        page.read_iteration_public(tmp_path, "dev-contract-fixture/summary.public.json")
    cfg["version"] = "pb-v2"
    (target / "configuration.public.json").write_text(json.dumps(cfg), encoding="utf-8")
    assert page.read_iteration_public(tmp_path, "dev-contract-fixture/summary.public.json") == {}


def test_private_fields_removed_but_public_key_environment_name_preserved():
    value = {"api_key_env": "ENTERPRISE_AGENT_API_KEY", "api_key": "forbidden",
             "events": [{"reasoning_content": "not_displayed", "headers": ["amount"]}]}
    shown = page.public_view(value)
    assert shown == {"api_key_env": "ENTERPRISE_AGENT_API_KEY", "events": [{"headers": ["amount"]}]}
    assert value["api_key"] == "forbidden"


def test_accuracy_keeps_missing_and_failed_planned_tasks_in_denominator():
    rows = page.outcome_rows(configuration(), {"records": [record()]})
    v = rows[0]
    assert v["correct"] == 1 and v["denominator"] == 2 and v["accuracy"] == .5
    assert v["missing_records"] == 1 and v["without_valid_prediction"] == 1
    assert rows[1]["accuracy"] is None


def test_injected_completed_results_never_become_live_accuracy():
    summary = {"records": [record(mode="contract_test")]}
    v = page.outcome_rows(configuration("contract_test"), summary)[0]
    assert v["correct"] is None and v["accuracy"] is None and v["live_runs"] == 0
    assert page.paired_outcomes(configuration("contract_test"), summary)["status"] == "not_live"


def test_duplicate_results_block_counts_instead_of_inflating_accuracy():
    summary = {"records": [record(), record()]}
    v = page.outcome_rows(configuration(), summary)[0]
    assert v["duplicate_records"] == 1 and v["accuracy"] is None
    assert page.paired_outcomes(configuration(), summary)["status"] == "invalid_duplicate_records"


def test_paired_counts_preserve_completed_wrong_and_missing_pair():
    summary = {"records": [record(), record(group="K_P", correct=False)]}
    result = page.paired_outcomes(configuration(), summary)
    assert result["denominator"] == 2
    assert result["counts"] == {"correct_to_wrong": 1, "missing_pair": 1}
    assert result["records"][0]["candidate_status"] == "completed"


def _app_script(root):
    return (
        "import importlib.util\n"
        f"spec = importlib.util.spec_from_file_location('page_under_test', {str(Path(page.__file__).resolve())!r})\n"
        "page = importlib.util.module_from_spec(spec)\n"
        "spec.loader.exec_module(page)\n"
        f"page.display_public_iteration({str(root)!r})\n"
    )


def test_page_missing_data_has_no_fabricated_score(tmp_path):
    from streamlit.testing.v1 import AppTest
    result = AppTest.from_string(_app_script(tmp_path), default_timeout=30).run()
    assert not result.exception
    assert any("不展示预设成绩" in row.value for row in result.warning)
    assert not result.dataframe


def test_actual_public_page_never_reads_private_config_or_evaluator_files(monkeypatch):
    from streamlit.testing.v1 import AppTest
    root = next((parent for parent in Path(__file__).resolve().parents
                 if (parent / "AGENTS.md").is_file() and (parent / "data/public_benchmark/pb-v2/manifest.json").is_file()), None)
    if root is None:
        pytest.skip("Actual registered public artifact replay is unavailable in this checkout")
    original_text, original_bytes = Path.read_text, Path.read_bytes
    forbidden = []

    def ensure_public(path):
        if "evaluator" in path.parts or path.name == "model.json":
            forbidden.append(str(path))
            raise AssertionError("Page attempted to read private configuration or evaluator labels")

    def text_only(path, *args, **kwargs):
        ensure_public(path)
        return original_text(path, *args, **kwargs)

    def bytes_only(path, *args, **kwargs):
        ensure_public(path)
        return original_bytes(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", text_only)
    monkeypatch.setattr(Path, "read_bytes", bytes_only)
    result = AppTest.from_string(_app_script(root), default_timeout=45).run()
    assert not result.exception
    assert not forbidden
    assert any("历史实际记录回放" in row.value for row in result.info)
    assert any("pb-v2" in row.value for row in result.subheader)
    result.selectbox(key="pb2_round").set_value(0).run()
    assert not result.exception
    result.selectbox(key="pb2_record").set_value(1).run()
    assert not result.exception
    assert any("语义采用仍待复核" in row.value for row in result.markdown)
