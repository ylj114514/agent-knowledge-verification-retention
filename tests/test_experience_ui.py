"""Controlled fixtures verify UI contracts only, never research capability."""
import hashlib
import json
from pathlib import Path

import pytest

from enterprise_agent import experience_ui as page


def configuration(mode="live_agent", size=2):
    return {"phase": "development-v1", "split": "dev", "execution_mode": mode,
            "task_ids": [f"sample-{i}" for i in range(size)], "groups": ["G0", "G1"]}


def record(sample="sample-0", group="G0", *, correct=True, mode="live_agent",
           status="completed", coverage=1):
    return {"sample_id": sample, "group": group,
            "public_task": {"sample_id": sample, "statement": "Engineering UI fixture only.",
                            "table_id": "fixture.csv", "official_split": "val"},
            "result": {"mode": mode, "status": status, "model_calls": 2, "tool_calls": 3,
                       "report": {"prediction": "entailed"}},
            "score": {"official_binary_correct": correct, "prediction_coverage": coverage,
                      "actual_live_execution": mode == "live_agent"},
            "selection": {"state": "not_queried"}, "actual_events": []}


def write_artifact(root, relative, value):
    path = root / "artifacts/public_benchmark/ev-v1" / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


@pytest.mark.parametrize("name", [
    None, "../../../config/model.json", "config/model.json", "baseline-db/knowledge.sqlite3",
    "../pb-v2/freeze.public.json", "source-baseline.zip", "papers/2303.11366v4_reflexion.pdf",
    "formation/evaluator.json", "development-v3/summary.public.json",
    "formation-v3/generation-0-raw.public.json",
    "development-v1/records/../configuration.public.json", "evaluator/test.jsonl",
])
def test_public_reader_rejects_private_unregistered_and_traversal_names(tmp_path, name):
    with pytest.raises(ValueError):
        page.read_experience_public(tmp_path, name)


def test_missing_public_results_are_none_not_success(tmp_path):
    assert page.read_experience_public(tmp_path, "approval.public.json") is None
    assert page.read_experience_public(tmp_path, "data-selection.public.json") is None
    assert page.artifact_names(tmp_path, "formation") == []


def test_formation_registry_accepts_only_explicit_versions_and_preserves_old(tmp_path):
    write_artifact(tmp_path, "formation-registry.public.json", {"folder": "../config"})
    with pytest.raises(ValueError, match="formation version"):
        page.read_experience_public(tmp_path, "formation-registry.public.json")
    write_artifact(tmp_path, "formation-registry.public.json", {"folder": "formation-v2"})
    write_artifact(tmp_path, "formation/experiences.public.json", {"experiences": [], "version": "old"})
    write_artifact(tmp_path, "formation-v2/experiences.public.json", {"experiences": [], "version": "new"})
    assert page.read_experience_public(tmp_path, "formation/experiences.public.json")["version"] == "old"
    assert page.read_experience_public(tmp_path, "formation-v2/experiences.public.json")["version"] == "new"
    write_artifact(tmp_path, "formation-registry-v3.public.json", {"folder": "formation-v3", "new_model_calls": 0})
    write_artifact(tmp_path, "formation-v3/experiences.public.json", {"experiences": [], "model_output_changed": False})
    assert page.read_experience_public(tmp_path, "formation-registry-v3.public.json")["new_model_calls"] == 0
    assert page.read_experience_public(tmp_path, "formation-v3/experiences.public.json")["model_output_changed"] is False


def test_v3_program_reassessment_cannot_invent_v3_generation(tmp_path):
    write_artifact(tmp_path, "formation-v3/proposal-0.public.json", {"new_model_calls": 0})
    assert page.artifact_names(tmp_path, "formation-v3") == ["formation-v3/proposal-0.public.json"]
    with pytest.raises(ValueError, match="Unregistered"):
        page.read_experience_public(tmp_path, "formation-v3/generation-0-raw.public.json")


def test_generation_proof_uses_only_bound_actual_receipts(tmp_path):
    proposal = {"mode": "actual_model_generated", "proposal": {"raw_reflection": "Actual engineering fixture text."}}
    for prefix, suffix in (("raw_generation", "raw"), ("structured_generation", "structured")):
        receipt = {"mode": "live_auxiliary_model", "status": "completed", "model_calls": 1,
                   "actual_input": [{"role": "human", "content": "Engineering fixture only"}],
                   "content": "Actual engineering fixture text."}
        path = write_artifact(tmp_path, f"formation-v2/generation-0-{suffix}.public.json", receipt)
        proposal[prefix + "_path"] = str(path.resolve())
        proposal[prefix + "_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    assert page.generation_proof(tmp_path, proposal)["status"] == "actual_request_hash_and_raw_content_observed"
    proposal["proposal"]["raw_reflection"] = "Edited content"
    assert page.generation_proof(tmp_path, proposal)["status"] == "raw_reflection_content_changed"
    proposal["raw_generation_path"] = str(tmp_path / "private.json")
    with pytest.raises(ValueError, match="escapes"):
        page.generation_proof(tmp_path, proposal)


def test_phase_results_require_matching_registration(tmp_path):
    write_artifact(tmp_path, "development-v1/summary.public.json", {})
    with pytest.raises(ValueError, match="configuration"):
        page.read_experience_public(tmp_path, "development-v1/summary.public.json")
    config = configuration()
    config["phase"] = "final-v1"
    write_artifact(tmp_path, "development-v1/configuration.public.json", config)
    with pytest.raises(ValueError, match="registration"):
        page.read_experience_public(tmp_path, "development-v1/summary.public.json")
    write_artifact(tmp_path, "development-v1/configuration.public.json", configuration())
    assert page.read_experience_public(tmp_path, "development-v1/summary.public.json") == {}


def test_development_v2_registered_results_and_selection_are_public(tmp_path):
    cfg = configuration()
    cfg["phase"] = "development-v2"
    write_artifact(tmp_path, "development-v2/configuration.public.json", cfg)
    write_artifact(tmp_path, "development-v2/summary.public.json", {"records": []})
    write_artifact(tmp_path, "development-v2-selection.public.json", {"publication": "pending"})
    assert page.read_experience_public(tmp_path, "development-v2/summary.public.json") == {"records": []}
    assert page.read_experience_public(tmp_path, "development-v2-selection.public.json")["publication"] == "pending"


def test_candidate_coverage_phase_has_fixed_subset_without_invented_baseline(tmp_path):
    cfg = configuration(size=12)
    cfg.update(phase="candidate-validation-1", groups=["G2"],
               group_task_ids={"G2": ["sample-0", "sample-1"]})
    write_artifact(tmp_path, "candidate-validation-1/configuration.public.json", cfg)
    rows = [record("sample-0", group="G2"), record("sample-1", group="G2")]
    write_artifact(tmp_path, "candidate-validation-1/summary.public.json", {"records": rows})
    assert page.read_experience_public(tmp_path, "candidate-validation-1/summary.public.json")["records"] == rows
    outcome = page.outcome_rows(cfg, {"records": rows})[0]
    assert outcome["denominator"] == 2 and outcome["missing_records"] == 0
    pairs = page.paired_rows(cfg, {"records": rows})
    assert pairs["status"] == "baseline_not_in_phase" and pairs["group_denominators"] == {"G2": 2}
    with pytest.raises(ValueError):
        page.read_experience_public(tmp_path, "candidate-validation-4/summary.public.json")


def test_candidate_decisions_do_not_convert_compatibility_into_gain_or_review():
    fixture = {"decisions": [{"knowledge_id": "engineering-fixture", "applicable_development_tasks": 2,
                              "wrong_to_correct": 0, "correct_to_wrong": 0,
                              "decision": "retain_dev_compatible", "semantic_review": "pending"}]}
    row = page.candidate_decision_rows(fixture)[0]
    assert row["wrong_to_correct"] == 0 and row["semantic_review"] == "pending"
    assert row["tasks_with_two_observed_method_steps"] is None
    assert page.candidate_decision_rows(None) == []


def test_reader_rejects_unregistered_or_duplicate_group_task_lists(tmp_path):
    cfg = configuration()
    cfg["group_task_ids"] = {"G0": ["sample-0"], "G1": ["not-registered"]}
    write_artifact(tmp_path, "development-v1/configuration.public.json", cfg)
    with pytest.raises(ValueError, match="group task"):
        page.read_experience_public(tmp_path, "development-v1/configuration.public.json")
    cfg["group_task_ids"]["G1"] = ["sample-0", "sample-0"]
    write_artifact(tmp_path, "development-v1/configuration.public.json", cfg)
    with pytest.raises(ValueError, match="group task"):
        page.read_experience_public(tmp_path, "development-v1/configuration.public.json")


def test_symbolic_link_cannot_escape_public_directory(tmp_path):
    public = tmp_path / "artifacts/public_benchmark/ev-v1"
    public.mkdir(parents=True)
    outside = tmp_path / "private.json"
    outside.write_text("{}", encoding="utf-8")
    try:
        (public / "approval.public.json").symlink_to(outside)
    except OSError:
        pytest.skip("Windows policy does not allow a test symbolic link")
    with pytest.raises(ValueError, match="escapes"):
        page.read_experience_public(tmp_path, "approval.public.json")


def test_public_view_removes_sensitive_nested_fields_without_mutation():
    original = {"api_key_env": "ENTERPRISE_AGENT_API_KEY", "api_key": "secret",
                "events": [{"reasoning_content": "private", "result": {"password": "x", "value": 3}}]}
    assert page.public_view(original) == {"api_key_env": "ENTERPRISE_AGENT_API_KEY",
                                         "events": [{"result": {"value": 3}}]}
    assert original["events"][0]["reasoning_content"] == "private"


def test_fixed_denominator_preserves_missing_failures_and_unknown_costs():
    summary = {"records": [record()]}
    row = page.outcome_rows(configuration(), summary)[0]
    assert row["correct"] == 1 and row["accuracy"] == .5 and row["denominator"] == 2
    assert row["missing_records"] == 1 and row["without_valid_live_prediction"] == 1
    assert row["known_reported_tokens"] is None and row["token_usage_unknown_runs"] == 1
    assert row["monetary_cost"] is None
    failed = record("sample-1", correct=False, status="execution_error", coverage=0)
    row = page.outcome_rows(configuration(), {"records": [record(), failed]})[0]
    assert row["accuracy"] == .5 and row["without_valid_live_prediction"] == 1


def test_smaller_planned_ablation_uses_its_own_denominator_and_pair_subset():
    cfg = configuration(size=3)
    cfg["groups"] = ["G0", "G1", "G2", "A_NOSELECT", "B_NOVAL"]
    cfg["group_task_ids"] = {group: list(cfg["task_ids"]) for group in ("G0", "G1", "G2")}
    cfg["group_task_ids"].update(A_NOSELECT=["sample-0"], B_NOVAL=["sample-0"])
    rows = [record(sample, group=group) for group in ("G0", "G1", "G2") for sample in cfg["task_ids"]]
    rows += [record(group="A_NOSELECT"), record(group="B_NOVAL")]
    summary = {"records": rows}
    outcomes = {row["group"]: row for row in page.outcome_rows(cfg, summary)}
    assert outcomes["G2"]["denominator"] == 3 and outcomes["G2"]["correct"] == 3
    assert outcomes["A_NOSELECT"]["denominator"] == 1
    assert outcomes["A_NOSELECT"]["accuracy"] == 1 and outcomes["A_NOSELECT"]["missing_records"] == 0
    pairs = page.paired_rows(cfg, summary)["groups"]
    assert pairs["A_NOSELECT"]["denominator"] == 1
    assert pairs["A_NOSELECT"]["counts"] == {"both_correct": 1}
    assert len(page.ablation_input_rows(cfg, summary)) == 2


def test_injected_completed_records_cannot_be_reported_as_live_scores():
    rows = [record(mode="contract_test"), record(group="G1", mode="contract_test")]
    outcomes = page.outcome_rows(configuration("contract_test"), {"records": rows})
    assert all(row["correct"] is None and row["accuracy"] is None for row in outcomes)
    pair = page.paired_rows(configuration("contract_test"), {"records": rows})
    assert pair["groups"]["G1"]["counts"] == {"not_live_pair": 1, "missing_pair": 1}


def test_duplicates_block_accuracy_and_pair_counts():
    summary = {"records": [record(), record()]}
    row = page.outcome_rows(configuration(), summary)[0]
    assert row["duplicate_records"] == 1 and row["accuracy"] is None
    assert page.paired_rows(configuration(), summary)["status"] == "invalid_duplicate_records"


def test_pairs_preserve_regression_and_missing_pair():
    summary = {"records": [record(), record(group="G1", correct=False)]}
    pair = page.paired_rows(configuration(), summary)["groups"]["G1"]
    assert pair["denominator"] == 2
    assert pair["counts"] == {"correct_to_wrong": 1, "missing_pair": 1}


def with_actual_packet(row, text="Read the current full table."):
    packet = {"experiences": [{"experience_id": "method", "version": 1, "text": text}]}
    sha256 = hashlib.sha256(json.dumps(packet, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    row["result"]["experience"] = {"provision_event_id": 10, "packet_sha256": sha256,
                                   "provided_to_invocation": True}
    row["actual_events"] = [
        {"event_id": 10, "event_type": "experience_provision", "result": {"packet": packet}},
        {"event_id": 11, "event_type": "model_input", "result": {
            "messages": [{"role": "human", "content": json.dumps(packet)}]}}]
    return row


def test_prepared_or_claimed_packet_does_not_prove_actual_input():
    row = record(group="G2")
    row["experience_packet"] = {"experiences": ["prepared only"]}
    assert page.observed_experience_input(row)["state"] == "no_verified_provision"
    with_actual_packet(row)
    row["actual_events"] = row["actual_events"][:1]
    assert page.observed_experience_input(row)["state"] == "provided_but_input_not_observed"


def test_actual_packet_requires_hash_and_later_model_input():
    row = with_actual_packet(record(group="G2"))
    assert page.observed_experience_input(row)["state"] == "actual_model_input_observed"
    row["result"]["experience"]["packet_sha256"] = "mismatch"
    assert page.observed_experience_input(row)["state"] == "provision_hash_mismatch"


def test_ablation_reports_no_intervention_when_actual_input_is_unchanged():
    cfg = configuration(size=1)
    cfg["groups"] = ["G2", "A_NOSELECT", "B_NOVAL"]
    rows = [with_actual_packet(record(group=group)) for group in cfg["groups"]]
    summary = {"records": rows}
    comparisons = page.ablation_input_rows(cfg, summary)
    assert all(row["status"] == "no_effective_input_change" for row in comparisons)
    with_actual_packet(rows[2], "Bind each condition to its own column.")
    comparisons = page.ablation_input_rows(cfg, summary)
    assert comparisons[1]["status"] == "input_changed" and comparisons[1]["same_quantity"]


def app_script(root):
    return (
        "import importlib.util\n"
        f"spec = importlib.util.spec_from_file_location('ev_page_under_test', {str(Path(page.__file__).resolve())!r})\n"
        "page = importlib.util.module_from_spec(spec)\n"
        "spec.loader.exec_module(page)\n"
        f"page.render_experience_research({str(root)!r})\n"
    )


def test_empty_page_explicitly_reports_not_run_and_pending_review(tmp_path):
    from streamlit.testing.v1 import AppTest
    result = AppTest.from_string(app_script(tmp_path), default_timeout=30).run()
    assert not result.exception
    assert any("不展示预设成绩" in row.value for row in result.warning)
    assert any("正式 G1/G2" in row.value for row in result.warning)
    assert not result.dataframe and not result.metric


def test_engineering_page_paginates_and_never_opens_private_files(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest
    cfg = configuration("contract_test", size=25)
    cfg["groups"] = ["G0"]
    write_artifact(tmp_path, "development-v1/configuration.public.json", cfg)
    records = [record(f"sample-{i}", mode="contract_test") for i in range(25)]
    write_artifact(tmp_path, "development-v1/summary.public.json", {"records": records})
    for i, row in enumerate(records):
        write_artifact(tmp_path, f"development-v1/records/{i}-G0.json", row)
    original_text, original_bytes = Path.read_text, Path.read_bytes
    forbidden = []

    def ensure_public(path):
        if "evaluator" in path.parts or path.name == "model.json" or path.suffix == ".sqlite3":
            forbidden.append(str(path))
            raise AssertionError("Read-only page attempted a private read")

    def read_text(path, *args, **kwargs):
        ensure_public(path)
        return original_text(path, *args, **kwargs)

    def read_bytes(path, *args, **kwargs):
        ensure_public(path)
        return original_bytes(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)
    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    result = AppTest.from_string(app_script(tmp_path), default_timeout=30).run()
    assert not result.exception and not forbidden
    assert any("工程机制检查" in row.value for row in result.warning)
    assert len(result.selectbox(key="ev1_record").options) == 20
    result.selectbox(key="ev1_record_page").set_value(1).run()
    assert not result.exception and len(result.selectbox(key="ev1_record").options) == 5
    assert not forbidden


def test_actual_research_page_is_read_only(monkeypatch):
    from streamlit.testing.v1 import AppTest
    root = next((parent for parent in Path(__file__).resolve().parents
                 if (parent / "AGENTS.md").is_file()
                 and (parent / "artifacts/public_benchmark/ev-v1/baseline.public.json").is_file()), None)
    if root is None:
        pytest.skip("Actual ev-v1 replay artifacts are absent in this checkout")
    original_text, original_bytes = Path.read_text, Path.read_bytes
    forbidden = []

    def ensure_public(path):
        if "evaluator" in path.parts or path.name == "model.json" or path.suffix == ".sqlite3":
            forbidden.append(str(path))
            raise AssertionError("Research UI attempted private-file access")

    def read_text(path, *args, **kwargs):
        ensure_public(path)
        return original_text(path, *args, **kwargs)

    def read_bytes(path, *args, **kwargs):
        ensure_public(path)
        return original_bytes(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)
    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    result = AppTest.from_string(app_script(root), default_timeout=45).run()
    assert not result.exception and not forbidden
    assert any("ev-v1" in row.value for row in result.subheader)
