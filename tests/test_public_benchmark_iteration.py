"""Controlled engineering contracts only; not public benchmark ability scores."""
import json
import sqlite3

import pytest

from enterprise_agent.config import ModelConfig
from enterprise_agent.public_benchmark_iteration import (
    IterationBudgetLedger, IterationProfile, check_iteration_freeze,
    freeze_iteration, prepare_selection, run_iteration_round, selected_tasks,
)


def _public_fixture(root):
    for version, counts in (("pb-v1", (2, 4, 2)), ("pb-v2", (2, 8, 10))):
        base = root / "data/public_benchmark" / version
        (base / "tasks").mkdir(parents=True)
        (base / "manifest.json").write_text("{}", encoding="utf-8")
        for split, count in zip(("train", "dev", "test"), counts, strict=True):
            rows = [{"sample_id": f"controlled-{split}-{i}", "table_id": f"{split}-{i}.csv",
                     "statement": "Controlled fixture, not benchmark evidence", "split": split,
                     "official_split": "val" if split == "dev" else split, "language": "en",
                     "source_annotation_path": "controlled.json", "statement_index": i}
                    for i in range(count)]
            (base / "tasks" / f"{split}.jsonl").write_text(
                "\n".join(json.dumps(row) for row in rows), encoding="utf-8")
    prompts = root / "prompts"
    prompts.mkdir()
    (prompts / "system_public_verification.txt").write_text("Controlled prompt", encoding="utf-8")
    snapshot = root / "snapshot.sqlite3"
    with sqlite3.connect(snapshot) as db:
        db.execute("CREATE TABLE marker(value TEXT)")
    contracts = root / "contracts.json"
    contracts.write_text("{}", encoding="utf-8")
    return snapshot, contracts


def test_profiles_reject_unknown_or_coerced_flags():
    assert IterationProfile("compact_v1", "v2", True, True).public_dict()["tool_contract"] == "v2"
    for values in [("other", "v1", False, False), ("full", "v3", False, False),
                   ("full", "v1", 1, False)]:
        with pytest.raises(ValueError):
            IterationProfile(*values)


def test_new_phase_ledger_is_immutable_and_keeps_failed_allowance(tmp_path):
    path = tmp_path / "budget.sqlite3"
    ledger = IterationBudgetLedger(path)
    assert ledger.reserve("failed-first")
    ledger.finish("failed-first", 2, 900, "model_error")
    for i in range(47):
        assert ledger.reserve(f"remaining-{i}")
    assert not IterationBudgetLedger(path).reserve("retry-49")
    assert ledger.summary()["reserved"] == {"agent_runs": 48, "model_calls": 240, "tokens": 1200000}
    with sqlite3.connect(path) as db:
        db.execute("UPDATE phase SET limits='{}'")
    with pytest.raises(ValueError, match="budget differs"):
        IterationBudgetLedger(path)


def test_selection_excludes_historical_test_and_preserves_old_dev(tmp_path):
    _public_fixture(tmp_path)
    selection = prepare_selection(tmp_path)
    assert not selection["labels_read"]
    assert {key: len(value) for key, value in selection["subsets"].items()} == {
        "old_dev": 4, "new_dev": 4, "all_dev": 8, "new_test": 8}
    assert not set(selection["subsets"]["new_test"]) & set(selection["historical_test_excluded"])
    assert len(selected_tasks(tmp_path, "pb-v2", "test", "new_test")) == 8
    with pytest.raises(ValueError, match="Subset"):
        selected_tasks(tmp_path, "pb-v2", "test", "all_dev")
    with pytest.raises(FileExistsError):
        prepare_selection(tmp_path)


def test_freeze_binds_profile_actual_snapshot_contract_and_new_test_ids(tmp_path):
    snapshot, contracts = _public_fixture(tmp_path)
    prepare_selection(tmp_path)
    profile = IterationProfile("compact_v1", "v2", True, True)
    config = ModelConfig(model_name="controlled-contract-model")
    manifest = freeze_iteration(tmp_path, "pb-v2", snapshot, ["V", "K_P"], profile,
                                contracts=contracts, config=config)
    assert len(manifest["test_sample_ids"]) == 8
    assert manifest["per_run"]["max_total_tokens"] == 25000
    assert check_iteration_freeze(tmp_path, "pb-v2", snapshot, ["K_P", "V"], profile,
                                  contracts=contracts, config=config)["freeze_id"] == manifest["freeze_id"]
    with pytest.raises(ValueError, match="differ"):
        check_iteration_freeze(tmp_path, "pb-v2", snapshot, ["V", "K_P"], IterationProfile(),
                               contracts=contracts, config=config)
    contracts.write_text('{"controlled-change": true}', encoding="utf-8")
    with pytest.raises(ValueError, match="differ"):
        check_iteration_freeze(tmp_path, "pb-v2", snapshot, ["V", "K_P"], profile,
                               contracts=contracts, config=config)


def test_round_has_label_isolation_matching_profile_fresh_sessions_and_contract_marker(tmp_path, monkeypatch):
    from enterprise_agent import public_benchmark_data as data
    snapshot, contracts = _public_fixture(tmp_path)
    prepare_selection(tmp_path)
    monkeypatch.setattr(data, "load_evaluator_labels", lambda *args: {
        f"controlled-dev-{i}": {"label": 1} for i in range(8)})
    calls = []
    profile = IterationProfile("compact_v1", "v2", True, True)

    def controlled_runner(question, documents, **kwargs):
        calls.append(kwargs)
        options = kwargs["experiment_options"]
        assert "label" not in options["benchmark_task"]
        assert options["context_mode"] == "compact_v1"
        assert options["tool_contract"] == "v2"
        assert options["progress_feedback"] and options["finalize_last_call"]
        assert kwargs["config"].max_model_calls == 5
        return {"status": "completed", "mode": "live_agent", "model_calls": 1, "tool_calls": 0,
                "report": {"prediction": "entailed", "evidence_ids": []},
                "token_usage": {"total_tokens": 100, "unreported_calls": 0}}

    result = run_iteration_round(tmp_path, "pb-v2", "controlled-round", "dev", "old_dev",
        ["V", "K_P"], snapshot, profile, contracts_path=contracts,
        config=ModelConfig(model_name="controlled-contract-model"), runner=controlled_runner, max_samples=2)
    assert len(calls) == 4
    assert len({call["session_id"] for call in calls}) == 4
    assert [record["group"] for record in result["records"]] == ["V", "K_P", "K_P", "V"]
    assert result["by_group"]["V"]["live_runs"] == 0
    assert result["by_group"]["K_P"]["knowledge_states"] == {"not_queried": 2}
    assert all(record["result"]["mode"] == "contract_test" for record in result["records"])
    assert result["paired"]["counts"] == {"both_correct": 2}
    live_ledger = tmp_path / "runtime/public_benchmark/pb-v2/budget.sqlite3"
    assert not live_ledger.exists()
    with pytest.raises(FileExistsError):
        run_iteration_round(tmp_path, "pb-v2", "controlled-round", "dev", "old_dev",
            ["V"], snapshot, profile, contracts_path=contracts,
            config=ModelConfig(model_name="controlled-contract-model"), runner=controlled_runner)


def test_missing_interface_does_not_read_labels_or_manufacture_model_outcomes(tmp_path, monkeypatch):
    from enterprise_agent import public_benchmark_data as data
    from enterprise_agent import public_benchmark_iteration as iteration
    snapshot, contracts = _public_fixture(tmp_path)
    prepare_selection(tmp_path)
    monkeypatch.setattr(iteration, "missing_configuration", lambda _: ["controlled missing key"])
    monkeypatch.setattr(data, "load_evaluator_labels", lambda *args: pytest.fail("Labels read without execution"))
    result = run_iteration_round(tmp_path, "pb-v2", "offline-interface", "dev", "new_dev",
        ["V", "K_P"], snapshot, IterationProfile(), contracts_path=contracts,
        config=ModelConfig(model_name="controlled-contract-model"), max_samples=1)
    assert result["budget"]["reserved"]["agent_runs"] == 0
    assert result["by_group"]["K_P"]["knowledge_states"] == {"not_run": 1}
    assert result["by_group"]["V"]["official_accuracy_reportable"] is None
    assert all(record["score"]["original_label"] is None for record in result["records"])


def test_final_test_rejects_partial_subset_and_requires_freeze_before_loading_labels(tmp_path, monkeypatch):
    from enterprise_agent import public_benchmark_data as data
    snapshot, contracts = _public_fixture(tmp_path)
    prepare_selection(tmp_path)
    monkeypatch.setattr(data, "load_evaluator_labels", lambda *args: pytest.fail("Read before freeze"))
    kwargs = {"contracts_path": contracts, "config": ModelConfig(model_name="controlled-contract-model")}
    with pytest.raises(ValueError, match="all eight"):
        run_iteration_round(tmp_path, "pb-v2", "partial-test", "test", "new_test",
            ["V", "K_P"], snapshot, IterationProfile(), max_samples=1, **kwargs)
    with pytest.raises(FileNotFoundError):
        run_iteration_round(tmp_path, "pb-v2", "unfrozen-test", "test", "new_test",
            ["V", "K_P"], snapshot, IterationProfile(), **kwargs)


def test_early_finalization_is_explicit_validated_and_recorded():
    profile = IterationProfile("compact_v2", "v1", False, True, 2)
    assert profile.public_dict()["finalize_after_calls"] == 2
    for closing in (True, -1, 5, "2"):
        with pytest.raises(ValueError):
            IterationProfile("compact_v2", "v1", False, True, closing)
    with pytest.raises(ValueError):
        IterationProfile("compact_v2", "v1", False, False, 2)


def test_fixed_development_extension_cannot_enlarge_or_relabel_base_budget(tmp_path):
    base_path = tmp_path / "budget.sqlite3"
    base = IterationBudgetLedger(base_path)
    assert base.reserve("base-existing")
    base.finish("base-existing", 2, 500, "completed")
    original_base = base_path.read_bytes()
    extension_path = tmp_path / "budget-extension8.sqlite3"
    extension = IterationBudgetLedger(extension_path, "dev_extension_8")
    for position in range(8):
        assert extension.reserve(f"dev-{position}")
        extension.finish(f"dev-{position}", 1, 100, "execution_error")
    assert not IterationBudgetLedger(extension_path, "dev_extension_8").reserve("ninth")
    assert extension.summary()["limits"] == {"agent_runs": 8, "model_calls": 40, "tokens": 200000}
    assert extension.summary()["reserved"] == {"agent_runs": 8, "model_calls": 40, "tokens": 200000}
    assert base_path.read_bytes() == original_base
    with pytest.raises(ValueError, match="budget differs"):
        IterationBudgetLedger(extension_path, "base")
    with pytest.raises(ValueError, match="budget differs"):
        IterationBudgetLedger(base_path, "dev_extension_8")
    with pytest.raises(ValueError, match="Only fixed"):
        IterationBudgetLedger(tmp_path / "arbitrary.sqlite3", "dev_extension_100")


def test_extension_round_records_fixed_allocation_and_contract_runner_uses_separate_ledger(tmp_path, monkeypatch):
    from enterprise_agent import public_benchmark_data as data
    snapshot, contracts = _public_fixture(tmp_path)
    prepare_selection(tmp_path)
    monkeypatch.setattr(data, "load_evaluator_labels", lambda *args: {
        f"controlled-dev-{i}": {"label": 1} for i in range(8)})

    def controlled_runner(*args, **kwargs):
        return {"status": "completed", "mode": "contract_test", "model_calls": 1,
                "tool_calls": 0, "report": {"prediction": "entailed", "evidence_ids": []},
                "token_usage": {"total_tokens": 100, "unreported_calls": 0}}

    result = run_iteration_round(tmp_path, "pb-v2", "controlled-extension", "dev", "new_dev",
        ["V", "K_P"], snapshot, IterationProfile("compact_v2", "v2", False, True, 2),
        contracts_path=contracts, config=ModelConfig(model_name="controlled-contract-model"),
        runner=controlled_runner, budget_allocation="dev_extension_8")
    assert result["configuration"]["budget_allocation"] == "dev_extension_8"
    assert result["configuration"]["budget_limits"]["agent_runs"] == 8
    assert result["budget"]["allocation"] == "dev_extension_8"
    assert result["budget"]["reserved"]["agent_runs"] == 8
    runtime = tmp_path / "runtime/public_benchmark/pb-v2"
    assert (runtime / "contract-budget-extension8.sqlite3").exists()
    assert not (runtime / "budget-extension8.sqlite3").exists()
    assert not (runtime / "budget.sqlite3").exists()
    assert result["by_group"]["V"]["live_runs"] == 0


def test_test_rejects_extension_before_freeze_or_label_read(tmp_path, monkeypatch):
    from enterprise_agent import public_benchmark_data as data
    snapshot, contracts = _public_fixture(tmp_path)
    prepare_selection(tmp_path)
    monkeypatch.setattr(data, "load_evaluator_labels", lambda *args: pytest.fail("Extension reached test labels"))
    with pytest.raises(ValueError, match="original base"):
        run_iteration_round(tmp_path, "pb-v2", "invalid-test-extension", "test", "new_test",
            ["V", "K_P"], snapshot, IterationProfile(), contracts_path=contracts,
            config=ModelConfig(model_name="controlled-contract-model"), budget_allocation="dev_extension_8")
    assert not (tmp_path / "runtime/public_benchmark/pb-v2/budget-extension8.sqlite3").exists()


def test_frozen_entry_script_cannot_change_after_freeze(tmp_path):
    snapshot, contracts = _public_fixture(tmp_path)
    prepare_selection(tmp_path)
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    entry = scripts / "run_public_iteration.py"
    entry.write_text("# controlled fixture, not actual benchmark code", encoding="utf-8")
    profile = IterationProfile("compact_v2", "v2", False, True, 2)
    config = ModelConfig(model_name="controlled-contract-model")
    freeze_iteration(tmp_path, "pb-v2", snapshot, ["V", "K_P"], profile, contracts=contracts, config=config)
    entry.write_text("# changed fixture", encoding="utf-8")
    with pytest.raises(ValueError, match="Frozen artifact changed"):
        check_iteration_freeze(tmp_path, "pb-v2", snapshot, ["V", "K_P"], profile, contracts=contracts, config=config)
