"""Controlled engineering samples, never public benchmark ability results."""
import pytest

from enterprise_agent.public_benchmark_experiment import (
    PublicBudgetLedger, paired_transitions, score_prediction, summarize_records,
)


def test_failed_or_abstaining_runs_stay_in_official_denominator():
    for status, prediction in [("completed", "insufficient_evidence"), ("not_run", None),
                               ("invalid_report", "entailed")]:
        score = score_prediction({"status": status, "report": {"prediction": prediction}}, 1)
        assert not score["official_binary_correct"]
        assert score["official_denominator"] == 1
        assert score["prediction_coverage"] == 0


def test_official_label_adapter_and_no_semantic_self_proof():
    score = score_prediction({"status": "completed", "mode": "contract_test", "model_calls": 1,
                              "report": {"prediction": "refuted"}}, 0)
    assert score["official_binary_correct"]
    assert not score["actual_live_execution"]
    assert score["citation_semantic_support"].startswith("not_scored")
    with pytest.raises(ValueError):
        score_prediction({}, True)


def test_misplaced_credential_is_not_echoed_by_config_validation():
    from enterprise_agent.config import ModelConfig
    secret = "sk-controlled-invalid-environment-name-only"
    with pytest.raises(ValueError) as error:
        ModelConfig(api_key_env=secret)
    assert secret not in str(error.value)


def test_phase_budget_survives_restart_and_failure(tmp_path):
    path = tmp_path / "budget.sqlite3"
    ledger = PublicBudgetLedger(path, max_runs=2, max_calls=10, max_tokens=50000)
    assert ledger.reserve("one")
    ledger.finish("one", 1, 100, "model_error")
    reopened = PublicBudgetLedger(path, max_runs=2, max_calls=10, max_tokens=50000)
    assert reopened.reserve("two")
    assert not reopened.reserve("retry")
    assert reopened.summary()["reserved"]["model_calls"] == 10
    with pytest.raises(ValueError):
        reopened.finish("two", 6, 100, "completed")


def test_paired_transition_requires_same_tasks_and_retains_regression():
    def row(identifier, correct):
        return {"sample_id": identifier, "score": {"official_binary_correct": correct},
                "result": {"status": "completed"}}
    paired = paired_transitions([row("a", True), row("b", False)],
                               [row("a", False), row("b", True)])
    assert paired["counts"] == {"correct_to_wrong": 1, "wrong_to_correct": 1}
    with pytest.raises(ValueError):
        paired_transitions([row("a", True)], [row("b", True)])


def test_not_run_is_not_a_scored_success():
    score = score_prediction({"status": "not_run"}, 0)
    summary = summarize_records([{"group": "V", "score": score, "result": {"status": "not_run"}}])
    assert summary["V"]["denominator"] == 1
    assert summary["V"]["accuracy"] == 0
    assert summary["V"]["official_accuracy_reportable"] is None
    assert summary["V"]["not_run"] == 1


def test_freeze_binds_actual_snapshot_and_rejects_changed_source(tmp_path):
    from enterprise_agent.config import ModelConfig
    from enterprise_agent.public_benchmark_experiment import check_freeze, freeze_experiment
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    for name in ("system_public_verification.txt", "system_public_knowledge_addendum.txt"):
        (prompts / name).write_text("controlled engineering prompt", encoding="utf-8")
    data = tmp_path / "data/public_benchmark/pb-v1"
    data.mkdir(parents=True)
    (data / "manifest.json").write_text("{}", encoding="utf-8")
    snapshot = tmp_path / "knowledge.sqlite3"
    snapshot.write_bytes(b"controlled-initial-snapshot")
    other = tmp_path / "other.sqlite3"
    other.write_bytes(b"different-snapshot")
    settings = ModelConfig(model_name="controlled-contract-model")
    frozen = freeze_experiment(tmp_path, "pb-v1", snapshot, "autonomous", settings)
    assert check_freeze(tmp_path, "pb-v1", "autonomous", settings, snapshot)["freeze_id"] == frozen["freeze_id"]
    with pytest.raises(ValueError, match="snapshot"):
        check_freeze(tmp_path, "pb-v1", "autonomous", settings, other)
    (prompts / "system_public_verification.txt").write_text("changed prompt", encoding="utf-8")
    with pytest.raises(ValueError, match="artifact"):
        check_freeze(tmp_path, "pb-v1", "autonomous", settings, snapshot)


def test_round_adapter_never_passes_labels_and_uses_new_sessions(tmp_path, monkeypatch):
    import sqlite3

    from enterprise_agent import public_benchmark_data as data
    from enterprise_agent.config import ModelConfig
    from enterprise_agent.public_benchmark_experiment import run_public_round
    task = {"sample_id": "controlled-engineering-sample", "table_id": "controlled.csv",
            "statement": "Original controlled test claim", "language": "en", "split": "dev"}
    monkeypatch.setattr(data, "load_tasks", lambda *args: [task])
    monkeypatch.setattr(data, "load_evaluator_labels", lambda *args: {task["sample_id"]: {"label": 1}})
    snapshot = tmp_path / "snapshot.sqlite3"
    with sqlite3.connect(snapshot) as db:
        db.execute("CREATE TABLE marker(value TEXT)")
    calls = []

    def controlled_runner(question, doc_ids, **kwargs):
        calls.append((question, doc_ids, kwargs))
        assert "label" not in kwargs["experiment_options"]["benchmark_task"]
        assert kwargs["experiment_options"]["readonly_knowledge"] is True
        return {"mode": "contract_test", "status": "completed", "model_calls": 1,
                "tool_calls": 0, "report": {"prediction": "entailed", "evidence_ids": []},
                "token_usage": {"total_tokens": 100, "unreported_calls": 0}}
    result = run_public_round(tmp_path, "pb-v1", "controlled-round", "dev", ["V", "K_A"],
                              snapshot, config=ModelConfig(model_name="contract-only"), runner=controlled_runner)
    assert len(calls) == 2
    assert calls[0][2]["session_id"] != calls[1][2]["session_id"]
    assert result["by_group"]["V"]["live_runs"] == 0
    assert result["by_group"]["K_A"]["knowledge_states"] == {"not_queried": 1}
    assert result["records"][0]["initial_knowledge_sha256"] == result["records"][1]["initial_knowledge_sha256"]
    with pytest.raises(FileExistsError):
        run_public_round(tmp_path, "pb-v1", "controlled-round", "dev", ["V"], snapshot,
                         config=ModelConfig(model_name="contract-only"), runner=controlled_runner)
