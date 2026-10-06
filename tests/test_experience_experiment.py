"""Controlled execution protocols; these checks do not measure benchmark ability."""

import copy
import hashlib
import json
import sqlite3
from types import SimpleNamespace

import pytest

from enterprise_agent import experience_experiment as experiment
from enterprise_agent.config import ModelConfig


def experience():
    return {"valid": True, "audit": {"passed": True},
        "formation_sample_id": "controlled-formation-task",
        "reflection": {"raw_reflection": "Read the current full table before comparing its rows.",
            "trigger_types": ["comparison"],
            "steps": [{"action": "read_full_table", "instruction": "Read the current full table.",
                       "exceptions": ["Truncated evidence needs a complete source read."]}],
            "exceptions": ["Unclear meaning needs review."]},
        "card": {"knowledge_id": "controlled-method", "version": 1, "status": "draft",
            "title": "Conditional method", "body": "Bind current rows before comparisons.",
            "exceptions": ["Unclear meaning needs review."],
            "dependencies": [{"doc_id": "formation.csv", "dependency_kind": "illustrative",
                              "source_version": "controlled-commit"}]},
        "development_validation": {"official_binary_correct": True, "original_label": 1},
        "generation": {"answer": "THIS MUST NOT ENTER THE PACKET"}}


def test_new_budget_is_immutable_and_never_reuses_old_phase(tmp_path, monkeypatch):
    budget = experiment.ledger(tmp_path)
    assert budget.path == tmp_path / "runtime/public_benchmark/ev-v1/budget.sqlite3"
    assert budget.summary()["limits"] == {"agent_runs": 320, "model_calls": 1800, "tokens": 7000000}
    assert not (tmp_path / "runtime/public_benchmark/pb-v2/budget.sqlite3").exists()
    monkeypatch.setattr(experiment, "LIMITS", {"agent_runs": 321, "model_calls": 1800,
                                               "tokens": 7000000})
    with pytest.raises(ValueError, match="immutable"):
        experiment.ExperienceBudget(budget.path)


def test_formation_requests_cost_calls_and_tokens_without_counting_as_agent_tasks(tmp_path):
    budget = experiment.ExperienceBudget(tmp_path / "budget.sqlite3")
    assert budget.reserve("reflect", "reflection")
    assert budget.reserve("structure", "structure")
    budget.finish("reflect", 1, 345, "completed")
    budget.finish("structure", 1, None, "timeout", unknown=True)
    result = budget.summary()
    assert result["reserved"] == {"agent_runs": 0, "model_calls": 2, "tokens": 24000}
    assert result["actual_calls"] == 2 and result["reported_tokens"] == 345
    assert result["conservatively_charged_tokens"] == 12345
    assert result["failure_reservations_released"] is False


def test_failed_agent_reservation_is_not_released_and_finish_cannot_repeat(tmp_path):
    budget = experiment.ExperienceBudget(tmp_path / "budget.sqlite3")
    assert budget.reserve("failed")
    budget.finish("failed", 2, 500, "timeout", unknown=True)
    result = budget.summary()
    assert result["reserved"] == {"agent_runs": 1, "model_calls": 5, "tokens": 20000}
    assert result["conservatively_charged_tokens"] == 20000
    with pytest.raises(ValueError, match="completed"):
        budget.finish("failed", 2, 500, "completed")
    with pytest.raises(sqlite3.IntegrityError):
        budget.reserve("failed")


def test_agent_run_limit_preserves_formation_budget_and_unknown_kind_rejected(tmp_path):
    budget = experiment.ExperienceBudget(tmp_path / "budget.sqlite3")
    # Controlled ledger state at the fixed ceiling; no project model requests.
    with sqlite3.connect(budget.path) as db:
        db.execute("INSERT INTO reservations VALUES(?,?,?,?,?,?,?,?,?)",
                   ("ceiling", "agent", 320, 1600, 6400000, 0, 0, 0, "controlled_fixture"))
    assert not budget.reserve("another-agent")
    assert budget.reserve("allowed-formation", "reflection")
    with pytest.raises(ValueError, match="Unknown"):
        budget.reserve("unbounded", "anything")


def test_requests_and_token_cap_cannot_be_bypassed(tmp_path):
    budget = experiment.ExperienceBudget(tmp_path / "budget.sqlite3")
    with sqlite3.connect(budget.path) as db:
        db.execute("INSERT INTO reservations VALUES(?,?,?,?,?,?,?,?,?)",
                   ("ceiling", "reflection", 0, 1800, 7000000, 0, 0, 0, "controlled_fixture"))
    assert not budget.reserve("agent")
    assert not budget.reserve("reflection", "reflection")


def test_observed_usage_overrun_cannot_be_hidden(tmp_path):
    budget = experiment.ExperienceBudget(tmp_path / "budget.sqlite3")
    assert budget.reserve("generation", "reflection")
    with pytest.raises(ValueError, match="overrun"):
        budget.finish("generation", 2, 10, "completed")
    with pytest.raises(ValueError, match="overrun"):
        budget.finish("generation", 1, 12001, "completed")
    assert budget.summary()["statuses"]["reserved"] == 1


def test_g1_packet_preserves_actual_raw_text_without_steps_or_development_scores():
    item = experience()
    packet = experiment._packet({"selected": [item]}, "G1", "dev")
    provided = packet["experiences"][0]
    assert provided["representation"] == "reflection_text"
    assert provided["text"] == item["reflection"]["raw_reflection"]
    assert "steps" not in provided and "trigger_types" not in provided
    assert "original_label" not in json.dumps(packet)
    assert "official_binary_correct" not in json.dumps(packet)
    assert "THIS MUST NOT" not in json.dumps(packet)
    assert packet["review_state"] == "experimental_draft"
    assert "UNPUBLISHED" in packet["boundary"]


def test_g2_and_selector_ablation_preserve_same_step_representation():
    selected = {"selected": [experience()]}
    g2 = experiment._packet(selected, "G2", "dev")
    ablated = experiment._packet(selected, "A_NOSELECT", "dev")
    assert g2 == ablated
    assert g2["experiences"][0]["steps"] == selected["selected"][0]["reflection"]["steps"]
    assert g2["experiences"][0]["representation"] == "conditional_steps"
    assert "development_validation" not in json.dumps(g2)


def test_selector_ablation_matches_g2_quantity_and_keeps_scope_switches(tmp_path, monkeypatch):
    from enterprise_agent import experience_methods, knowledge_store

    first, second = experience(), experience()
    second["card"] = {**second["card"], "knowledge_id": "conditional-match"}
    monkeypatch.setattr(knowledge_store, "KnowledgeStore", lambda *args, **kwargs: SimpleNamespace())
    requests = []

    def controlled_selector(pool, **kwargs):
        requests.append(kwargs)
        return {"selected": [copy.deepcopy(pool[0] if kwargs.get("disable_task_selector", False)
                                            else pool[1])]}

    monkeypatch.setattr(experience_methods, "select_experiences", controlled_selector)
    task = {"sample_id": "controlled", "statement": "One item has more points.",
            "table_id": "controlled.csv"}
    g2 = experiment._select(tmp_path, tmp_path / "g2", task, {"headers": ["name"]},
                             "G2", [first, second], [], "dev")
    ablated = experiment._select(tmp_path, tmp_path / "a", task, {"headers": ["name"]},
                                 "A_NOSELECT", [first, second], [], "dev")
    assert len(g2["selected"]) == len(ablated["selected"]) == 1
    assert g2["selected"][0]["card"]["knowledge_id"] != ablated["selected"][0]["card"]["knowledge_id"]
    assert ablated["quantity_control"] == 1
    assert all(item["actor_id"] == "local_student" and item["limit"] == 1 for item in requests)
    assert all(item["context"]["doc_ids"] == ["controlled.csv"] for item in requests)
    assert all(item["context"]["task_types"] == ["tabfact_verification"] for item in requests)


def run_fixture(root, monkeypatch, count=12):
    from enterprise_agent import public_benchmark_data
    directory = root / "data/public_benchmark/ev-v1"
    directory.mkdir(parents=True)
    (directory / "manifest.json").write_text("{}", encoding="utf-8")
    tasks = [{"sample_id": f"controlled-{i}", "statement": f"Controlled protocol item {i}.",
              "table_id": f"controlled-{i}.csv", "language": "en", "split": "dev",
              "label": "EVALUATOR_ONLY_SENTINEL", "gold_inds": "SECRET_SUPPORT_MARKER"}
             for i in range(count)]
    monkeypatch.setattr(experiment, "load_tasks", lambda *args: tasks)
    monkeypatch.setattr(experiment, "load_table", lambda *args: {
        "table_id": args[-1], "headers": ["name"], "rows": [["controlled"]]})
    monkeypatch.setattr(experiment, "ensure_configured_environment", lambda _: ModelConfig(
        model_name="controlled-engineering-model", api_key_env="EXPERIENCE_TEST_UNCONFIGURED"))
    monkeypatch.setattr(public_benchmark_data, "load_evaluator_labels", lambda *args: {
        item["sample_id"]: {"label": 1} for item in tasks})
    monkeypatch.setattr(experiment, "_select", lambda *args: {"selected": []})
    return tasks


def test_paired_runner_retains_fixed_denominator_failures_sessions_and_contract_marker(tmp_path, monkeypatch):
    tasks = run_fixture(tmp_path, monkeypatch)
    calls = []

    def controlled_runner(question, documents, **kwargs):
        calls.append(kwargs)
        task = kwargs["experiment_options"]["benchmark_task"]
        assert "label" not in task and "gold_inds" not in task
        assert "SECRET_SUPPORT_MARKER" not in json.dumps(task)
        assert kwargs["variant"] == "V"
        assert kwargs["config"].max_model_calls == 5
        index = int(task["sample_id"].rsplit("-", 1)[1])
        return {"status": "timeout" if index == 10 else "completed", "mode": "live_agent",
                "model_calls": 1, "tool_calls": 0,
                "report": None if index == 10 else {"prediction": "insufficient_evidence" if index == 11
                                                     else "entailed", "evidence_ids": []},
                "token_usage": {"reported_calls": 1, "total_tokens": 100, "unreported_calls": 0}}

    result = experiment.run_phase(tmp_path, "controlled-protocol", "dev", ["G0", "G1"],
                                   runner=controlled_runner)
    assert len(calls) == len(tasks) * 2 == len(result["records"])
    assert len({item["session_id"] for item in calls}) == 24
    assert [item["group"] for item in result["records"][:4]] == ["G0", "G1", "G1", "G0"]
    for group in ("G0", "G1"):
        stats = result["by_group"][group]
        assert stats["denominator"] == 12 and stats["correct"] == 10
        assert stats["prediction_coverage"] == 10 and stats["unanswered_or_failed"] == 2
        assert stats["live_runs"] == 0 and stats["official_accuracy_reportable"] is None
    assert all(item["result"]["mode"] == "contract_test" for item in result["records"])
    assert not (tmp_path / "runtime/public_benchmark/ev-v1/budget.sqlite3").exists()
    assert (tmp_path / "runtime/public_benchmark/ev-v1/contract-budget.sqlite3").exists()
    with pytest.raises(FileExistsError):
        experiment.run_phase(tmp_path, "controlled-protocol", "dev", ["G0"], runner=controlled_runner)


def test_fixed_task_count_is_checked_before_any_execution(tmp_path, monkeypatch):
    run_fixture(tmp_path, monkeypatch, count=11)
    with pytest.raises(ValueError, match="pre-registration"):
        experiment.run_phase(tmp_path, "controlled-invalid", "dev", ["G0"],
                              runner=lambda *args, **kwargs: pytest.fail("Must not execute"))


def feedback_record():
    table = {"table_id": "controlled.csv", "caption": "Controlled protocol table",
             "headers": ["name", "points"], "rows": [["alpha", "13"], ["beta", "2"]],
             "source_version": "controlled-source", "original_csv_sha256": "controlled-hash"}
    record = {"public_task": {"sample_id": "controlled", "statement": "The first row has more points.",
                               "table_id": table["table_id"], "language": "en",
                               "label": "FORBIDDEN_PUBLIC_LABEL"},
        "score": {"label": "FORBIDDEN_SCORE_LABEL", "original_label": "FORBIDDEN_ORIGINAL_LABEL",
                  "gold_inds": "FORBIDDEN_GOLD_SUPPORT", "official_binary_correct": True},
        "result": {"status": "completed", "report": {"answer": "FORBIDDEN_RESULT_ANSWER"}},
        "actual_events": [
            {"event_id": 1, "event_type": "model_input", "name": "must_not_copy",
             "result": {"answer": "FORBIDDEN_EVENT_ANSWER"}},
            {"event_id": 2, "event_type": "tool", "name": "read_table",
             "arguments": {"table_id": table["table_id"]},
             "result": {"ok": True, **table, "row_ids": [1, 2]}},
            {"event_id": 3, "event_type": "tool", "name": "table_operation",
             "arguments": {"operation": "compare", "column": "points"},
             "result": {"ok": True, "result": {"left": "13", "right": "2", "relation": "gt"}}},
            {"event_id": 4, "event_type": "model_response", "name": "final_report",
             "result": {"content": '{"prediction":"entailed","explanation":"Recorded model response."}'}},
            {"event_id": 5, "event_type": "run_error", "name": "tool_call_failed",
             "error": {"code": "bounded_operation_error"}},
        ]}
    return record, table


def test_feedback_keeps_original_values_and_actual_events_without_evaluator_scores():
    record, table = feedback_record()
    feedback = experiment.build_feedback(record, table)
    encoded = json.dumps(feedback)
    assert "FORBIDDEN" not in encoded
    assert feedback["original_table"] == table
    assert feedback["original_table"]["rows"][0][1] == "13"
    assert [event["event_id"] for event in feedback["actual_observations"]] == [2, 3, 4, 5]
    assert feedback["actual_observations"][1]["result"]["result"]["left"] == "13"
    assert "Recorded model response" in encoded
    assert feedback["observed_execution_status"] == "completed"


@pytest.mark.parametrize("field", ["label", "gold_inds", "original_label", "official_binary_correct",
                                   "scorer_version", "standard_answer"])
def test_feedback_rejects_scoring_metadata_hidden_in_tool_outputs(field):
    record, table = feedback_record()
    record["actual_events"][2]["result"]["nested"] = {field: "FORBIDDEN_NESTED_METADATA"}
    with pytest.raises(ValueError, match="evaluator|scoring|Feedback"):
        experiment.build_feedback(record, table)


def test_final_packet_cannot_turn_draft_or_unreviewed_card_into_published_input():
    item = experience()
    with pytest.raises(ValueError, match="published|reviewed"):
        experiment._packet({"selected": [item]}, "G2", "test")
    item["card"]["status"] = "published"
    with pytest.raises(ValueError, match="published|reviewed"):
        experiment._packet({"selected": [item]}, "G1", "test")


def test_no_actual_human_action_cannot_start_approval(tmp_path):
    with pytest.raises(ValueError, match="human|authorization"):
        experiment.approve_experiences(tmp_path, ["controlled-method"],
            reviewer_display="controlled test", reason="Controlled interface check only",
            authorization_basis="", human_confirmed=False)
    assert not (tmp_path / "runtime").exists()


def test_missing_or_pending_approval_cannot_write_final_freeze(tmp_path):
    with pytest.raises(ValueError, match="approval|pending"):
        experiment.freeze_experiment(tmp_path)
    path = experiment.base(tmp_path) / "approval.public.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"actual_user_authorization": "", "approved_ids": ["draft"]}),
                    encoding="utf-8")
    with pytest.raises(ValueError, match="authorization|approval"):
        experiment.freeze_experiment(tmp_path)
    assert not (path.parent / "freeze.public.json").exists()


def controlled_freeze_files(root, monkeypatch):
    """Artifact binding fixture only; never a real human approval or benchmark run."""
    source = {
        "src/enterprise_agent/controlled.py": "# controlled frozen code\n",
        "prompts/system_public_verification.txt": "Controlled shared prompt",
        "data/public_benchmark/ev-v1/manifest.json": "{}",
        "artifacts/public_benchmark/ev-v1/data-selection.public.json": "{}",
        "artifacts/public_benchmark/ev-v1/formation/experiences.public.json": "{}",
        "artifacts/public_benchmark/ev-v1/development-selection.public.json": "{}",
        "SPEC-experience-ev1.md": "Controlled specification",
        "app.py": "# controlled app\n",
        "scripts/run_experience_experiment.py": "# controlled entrypoint\n",
    }
    for relative, content in source.items():
        destination = root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(content, encoding="utf-8")
    monkeypatch.setattr(experiment, "load_tasks", lambda *args: [
        {"sample_id": f"controlled-final-{i}"} for i in range(50)])
    monkeypatch.setattr(experiment, "final_group_task_ids", lambda _: {
        group: [f"controlled-final-{i}" for i in range(50 if group in {"G0", "G1", "G2"}
                                                        else experiment.FINAL_ABLATION_SIZE)]
        for group in experiment.GROUPS})
    monkeypatch.setattr(experiment, "ensure_configured_environment", lambda _: ModelConfig(
        model_name="controlled-engineering-model", api_key_env="EXPERIENCE_TEST_UNCONFIGURED"))
    snapshot = experiment.empty_snapshot(root)
    approval = {"actual_user_authorization": "FORGED ENGINEERING FIXTURE, MUST BE REJECTED",
                "approved_ids": ["absent-card"], "retained_ids": ["absent-card"],
                "knowledge_snapshot_path": str(snapshot),
                "knowledge_snapshot_sha256": experiment.digest(snapshot), "experiences": []}
    path = experiment.base(root) / "approval.public.json"
    path.write_text(json.dumps(approval), encoding="utf-8")
    return path, snapshot


def test_receipt_string_and_empty_snapshot_cannot_impersonate_actual_approved_card(tmp_path, monkeypatch):
    approval, _ = controlled_freeze_files(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="approval|approved|published|card|snapshot|review"):
        experiment.freeze_experiment(tmp_path)
    assert not (approval.parent / "freeze.public.json").exists()


def test_empty_groups_cannot_produce_completed_research_round(tmp_path):
    with pytest.raises(ValueError, match="group"):
        experiment.run_phase(tmp_path, "controlled-empty", "dev", [],
                              runner=lambda *args, **kwargs: pytest.fail("Must not execute"))


def test_unavailable_generation_does_not_create_model_calls_or_reservations(tmp_path, monkeypatch):
    monkeypatch.setattr(experiment, "ensure_configured_environment", lambda _: ModelConfig(
        model_name="controlled-engineering-model", api_key_env="EXPERIENCE_TEST_UNCONFIGURED"))
    monkeypatch.setattr(experiment, "missing_configuration", lambda _: ["controlled missing endpoint"])
    result, path = experiment._generate(tmp_path, "controlled-unavailable", "Method generation",
                                        {"public_feedback": "Read original sources."}, "reflection")
    assert result["mode"] == "not_run" and result["content"] is None
    assert path.exists()
    assert experiment.ledger(tmp_path).summary()["reserved"]["model_calls"] == 0


def test_oversized_generation_is_rejected_before_model_construction(tmp_path, monkeypatch):
    import langchain_openai

    monkeypatch.setattr(experiment, "ensure_configured_environment", lambda _: ModelConfig(
        model_name="controlled-engineering-model", api_key_env="EXPERIENCE_TEST_UNCONFIGURED"))
    monkeypatch.setattr(experiment, "missing_configuration", lambda _: [])
    monkeypatch.setattr(langchain_openai, "ChatOpenAI", lambda **kwargs:
                        pytest.fail("Oversized generation must not construct a model"))
    result, _ = experiment._generate(tmp_path, "controlled-oversize", "Controlled method generation",
                                     {"public_feedback": "x" * 20000}, "reflection")
    assert result["mode"] == "not_run" and result["content"] is None
    assert experiment.ledger(tmp_path).summary()["reserved"]["model_calls"] == 0


def frozen_artifact_fixture(root, monkeypatch):
    # This explicit double isolates artifact/config freezing from approval.
    # The separate empty-snapshot test checks real approval enforcement.
    controlled_freeze_files(root, monkeypatch)
    monkeypatch.setattr(experiment, "_validate_approved_snapshot", lambda *args: None, raising=False)
    return experiment.freeze_experiment(root)


def test_freeze_self_hash_and_existing_source_hash_are_enforced(tmp_path, monkeypatch):
    frozen = frozen_artifact_fixture(tmp_path, monkeypatch)
    assert experiment.verify_freeze(tmp_path)["freeze_id"] == frozen["freeze_id"]
    with pytest.raises(FileExistsError):
        experiment.freeze_experiment(tmp_path)
    source = tmp_path / "src/enterprise_agent/controlled.py"
    source.write_text("# changed controlled code\n", encoding="utf-8")
    with pytest.raises(ValueError, match="artifact|source|changed"):
        experiment.verify_freeze(tmp_path)


@pytest.mark.parametrize("component", ["model", "per_run", "profile", "budget", "scorer", "groups", "tasks",
                                       "schedule", "experience_encoding", "ablation_size"])
def test_frozen_runtime_configuration_and_task_identity_cannot_drift(tmp_path, monkeypatch, component):
    frozen_artifact_fixture(tmp_path, monkeypatch)
    if component == "model":
        monkeypatch.setattr(experiment, "ensure_configured_environment", lambda _: ModelConfig(
            model_name="changed-controlled-model", api_key_env="EXPERIENCE_TEST_UNCONFIGURED"))
    elif component == "per_run":
        monkeypatch.setattr(experiment, "PER_RUN", {**experiment.PER_RUN, "max_tool_calls": 19})
    elif component == "profile":
        monkeypatch.setattr(experiment, "PROFILE", {**experiment.PROFILE, "tool_contract": "v1"})
    elif component == "budget":
        monkeypatch.setattr(experiment, "LIMITS", {**experiment.LIMITS, "tokens": 7000001})
    elif component == "scorer":
        monkeypatch.setattr(experiment, "SCORER_VERSION", "controlled-changed-scorer")
    elif component == "groups":
        monkeypatch.setattr(experiment, "GROUPS", ("G0", "G1", "G2"))
    elif component == "tasks":
        monkeypatch.setattr(experiment, "load_tasks", lambda *args: [
            {"sample_id": f"changed-final-{i}"} for i in range(50)])
    elif component == "schedule":
        monkeypatch.setattr(experiment, "final_group_task_ids", lambda _: {
            group: [f"controlled-final-{i}" for i in range(50 if group in {"G0", "G1", "G2"}
                                                            else experiment.FINAL_ABLATION_SIZE - 1)]
            for group in experiment.GROUPS})
    elif component == "experience_encoding":
        monkeypatch.setattr(experiment, "EXPERIENCE_ENCODING", "controlled_changed_encoding")
    elif component == "ablation_size":
        monkeypatch.setattr(experiment, "FINAL_ABLATION_SIZE", 32)
    with pytest.raises(ValueError, match="Frozen|frozen|configuration|changed|task"):
        experiment.verify_freeze(tmp_path)


def test_freeze_manifest_content_cannot_be_changed_without_hash_failure(tmp_path, monkeypatch):
    frozen_artifact_fixture(tmp_path, monkeypatch)
    path = experiment.base(tmp_path) / "freeze.public.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["task_ids"].append("not-originally-frozen")
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="manifest|Freeze"):
        experiment.verify_freeze(tmp_path)


@pytest.mark.parametrize("defect", ["contract_generation", "not_run_generation", "raw_rewritten",
                                   "human_pending", "empty_source_checks", "semantic_pending",
                                   "outside_retained", "missing_approval_event"])
def test_snapshot_validator_rejects_forged_review_or_generation_bindings(tmp_path, defect):
    """Deliberately forged local fixture; no user review or model run is fabricated."""
    directory = experiment.base(tmp_path)
    directory.mkdir(parents=True)
    snapshot = experiment.empty_snapshot(tmp_path)
    original_text = "Read current evidence before deciding whether a comparison holds."
    card = {"knowledge_id": "controlled-forgery", "version": 2, "status": "published",
            "reviewer": "local_reviewer", "reviewed_at": "controlled-time-not-a-real-signature",
            "review_reason": "CONTROLLED FORGED METADATA, NOT REAL HUMAN REVIEW",
            "validation": {"executed": True, "source_hashes_checked": True,
                "review_mode": "human_review", "human_review_status": "reviewer_recorded",
                "semantic_review": {"decision": "supports"},
                "source_checks": [{"quote_matches_original": True}]}}
    if defect == "human_pending":
        card["validation"]["human_review_status"] = "pending"
    elif defect == "empty_source_checks":
        card["validation"]["source_checks"] = []
    elif defect == "semantic_pending":
        card["validation"]["semantic_review"]["decision"] = "pending"
    payload = json.dumps(card, ensure_ascii=False)
    event = json.dumps({"boundary": "Controlled forged audit fixture"})
    with sqlite3.connect(snapshot) as db:
        db.execute("INSERT INTO knowledge_cards VALUES(?,?,?,?,?)",
                   (card["knowledge_id"], 2, "published", "local_student", "controlled-time"))
        db.execute("INSERT INTO knowledge_revisions VALUES(?,?,?,?,?,?)",
                   (card["knowledge_id"], 2, "published", "controlled-time", payload,
                    hashlib.sha256(payload.encode()).hexdigest()))
        if defect != "missing_approval_event":
            db.execute("INSERT INTO knowledge_events VALUES(?,?,?,?,?,?,?,?)",
                       ("controlled-event", card["knowledge_id"], 2, "local_reviewer", "approve",
                        "controlled-time", event, hashlib.sha256(event.encode()).hexdigest()))
    raw = {"mode": "contract_test" if defect == "contract_generation" else "live_auxiliary_model",
           "status": "not_run" if defect == "not_run_generation" else "completed",
           "content": original_text, "boundary": "Controlled forged metadata, no real model call"}
    structured = {"mode": "live_auxiliary_model", "status": "completed",
                  "content": "Controlled forged generation marker"}
    proof = {"mode": "actual_model_generated", "program_validation": {"valid": True}}
    for prefix, value in (("raw_generation", raw), ("structured_generation", structured)):
        path = directory / f"{prefix}.json"
        path.write_text(json.dumps(value), encoding="utf-8")
        proof[prefix + "_path"] = str(path)
        proof[prefix + "_sha256"] = experiment.digest(path)
    proof_path = directory / "forged-proof.json"
    proof_path.write_text(json.dumps(proof), encoding="utf-8")
    entry = {"card": card, "actual_human_approval": True,
             "reflection": {"raw_reflection": "Handwritten replacement" if defect == "raw_rewritten"
                            else original_text}, "actual_generation_record": str(proof_path)}
    approval = {"approved_ids": [card["knowledge_id"]],
                "retained_ids": ["unapproved"] if defect == "outside_retained" else [],
                "experiences": [entry], "knowledge_snapshot_path": str(snapshot),
                "knowledge_snapshot_sha256": experiment.digest(snapshot)}
    with pytest.raises(ValueError, match="review|checks|generation|model|reflection|approval|subset"):
        experiment._validate_approved_snapshot(tmp_path, approval)


@pytest.mark.parametrize("kind", ["reflection", "structure"])
def test_larger_auxiliary_reservation_counts_real_calls_but_no_agent_runs(tmp_path, kind):
    budget = experiment.ExperienceBudget(tmp_path / "bounded-auxiliary.sqlite3")
    assert budget.reserve("larger-auxiliary", kind, token_reservation=40000)
    budget.finish("larger-auxiliary", 1, None, "timeout", unknown=True)
    result = budget.summary()
    assert result["limits"] == {"agent_runs": 320, "model_calls": 1800, "tokens": 7000000}
    assert result["reserved"] == {"agent_runs": 0, "model_calls": 1, "tokens": 40000}
    assert result["actual_calls"] == 1 and result["conservatively_charged_tokens"] == 40000
    assert result["failure_reservations_released"] is False


@pytest.mark.parametrize("kind,amount", [("agent", 40000), ("agent", 20000),
    ("reflection", 40001), ("structure", 20000), ("reflection", 40000.0),
    ("structure", "40000"), ("reflection", True)])
def test_auxiliary_budget_override_is_bounded_and_never_changes_agent_budget(tmp_path, kind, amount):
    budget = experiment.ExperienceBudget(tmp_path / "bounded-only.sqlite3")
    with pytest.raises(ValueError, match="bounded|auxiliary"):
        budget.reserve("invalid-override", kind, token_reservation=amount)
    assert budget.summary()["reserved"] == {"agent_runs": 0, "model_calls": 0, "tokens": 0}


def test_larger_auxiliary_reservation_cannot_raise_global_token_ceiling(tmp_path):
    budget = experiment.ExperienceBudget(tmp_path / "global-cap.sqlite3")
    with sqlite3.connect(budget.path) as db:
        db.execute("INSERT INTO reservations VALUES(?,?,?,?,?,?,?,?,?)",
                   ("controlled-at-ceiling", "reflection", 0, 1, 6990000, 0, 0, 0, "controlled_fixture"))
    assert not budget.reserve("larger-auxiliary", "reflection", token_reservation=40000)
    assert budget.summary()["limits"]["tokens"] == 7000000
    assert budget.summary()["reserved"]["tokens"] == 6990000


@pytest.mark.parametrize("folder", ["formation", "formation-v2", "formation-v3"])
def test_registry_reads_only_explicit_formation_revisions(tmp_path, folder):
    directory = experiment.base(tmp_path)
    directory.mkdir(parents=True)
    if folder != "formation":
        (directory / "formation-registry.public.json").write_text(json.dumps({"folder": folder}), encoding="utf-8")
    assert experiment.formation_registry(tmp_path) == directory / folder


@pytest.mark.parametrize("folder", ["../pb-v2", "outside", "D:/outside", "formation-v999"])
def test_registry_rejects_paths_and_unregistered_revisions(tmp_path, folder):
    directory = experiment.base(tmp_path)
    directory.mkdir(parents=True)
    pointer = directory / "formation-registry.public.json"
    pointer.write_text(json.dumps({"folder": folder}), encoding="utf-8")
    with pytest.raises(ValueError, match="revision"):
        experiment.formation_registry(tmp_path)


def test_auxiliary_generation_refuses_existing_output_without_releasing_or_replacing_it(tmp_path, monkeypatch):
    import langchain_openai

    monkeypatch.setattr(experiment, "ensure_configured_environment", lambda _: ModelConfig(
        model_name="controlled-engineering-model", api_key_env="EXPERIENCE_TEST_UNCONFIGURED"))
    monkeypatch.setattr(langchain_openai, "ChatOpenAI", lambda **kwargs:
                        pytest.fail("Existing output must prevent model construction"))
    output = experiment.base(tmp_path) / "formation-v2/generation-controlled-old.public.json"
    output.parent.mkdir(parents=True)
    preserved = b'{"boundary":"controlled old result; never a live model receipt"}'
    output.write_bytes(preserved)
    with pytest.raises(FileExistsError, match="overwrite|exists"):
        experiment._generate(tmp_path, "controlled-old", "Controlled generation",
                             {"public_feedback": "Read current original evidence."}, "reflection",
                             formation_version="formation-v2", token_limit=40000)
    assert output.read_bytes() == preserved
    assert not (tmp_path / "runtime/public_benchmark/ev-v1/budget.sqlite3").exists()


@pytest.mark.parametrize("folder", ["formation", "formation-v2"])
def test_formation_does_not_replace_previous_experience_output(tmp_path, folder):
    output = experiment.base(tmp_path) / folder / "experiences.public.json"
    output.parent.mkdir(parents=True)
    preserved = b'{"boundary":"controlled prior formation output"}'
    output.write_bytes(preserved)
    with pytest.raises(FileExistsError, match="Preserve"):
        experiment.form_experiences(tmp_path, formation_version=folder)
    assert output.read_bytes() == preserved
    assert not (tmp_path / "runtime/public_benchmark/ev-v1/budget.sqlite3").exists()


@pytest.mark.parametrize("amount", [40000.0, "40000", 40001, True])
def test_generation_cannot_use_arbitrary_auxiliary_budget_before_model_construction(tmp_path, monkeypatch, amount):
    import langchain_openai

    monkeypatch.setattr(experiment, "ensure_configured_environment", lambda _: ModelConfig(
        model_name="controlled-engineering-model", api_key_env="EXPERIENCE_TEST_UNCONFIGURED"))
    monkeypatch.setattr(langchain_openai, "ChatOpenAI", lambda **kwargs:
                        pytest.fail("Invalid reservation must not construct a model"))
    with pytest.raises(ValueError, match="bounded"):
        experiment._generate(tmp_path, "invalid-reservation", "Controlled generation",
            {"public_feedback": "Read current original evidence."}, "reflection",
            formation_version="formation-v2", token_limit=amount)
    assert not (experiment.base(tmp_path) / "formation-v2/generation-invalid-reservation.public.json").exists()
    assert not (tmp_path / "runtime/public_benchmark/ev-v1/budget.sqlite3").exists()


def test_program_revalidation_refuses_existing_new_version_without_mutating_it(tmp_path):
    directory = experiment.base(tmp_path) / "formation-v3"
    directory.mkdir(parents=True)
    output = directory / "experiences.public.json"
    preserved = b'{"boundary":"controlled previous audit result"}'
    output.write_bytes(preserved)
    with pytest.raises(FileExistsError):
        experiment.revalidate_experiences(tmp_path)
    assert output.read_bytes() == preserved
    assert not (tmp_path / "runtime/public_benchmark/ev-v1/budget.sqlite3").exists()


@pytest.mark.parametrize("group", ["G2", "A_NOSELECT", "B_NOVAL"])
def test_structured_packet_encodes_steps_and_exceptions_once_without_changing_content(group):
    item = experience()
    packet = experiment._packet({"selected": [item]}, group, "dev")
    provided = packet["experiences"][0]
    assert json.loads(provided["text"]) == {"title": item["card"]["title"], "body": item["card"]["body"]}
    assert provided["steps"] == item["reflection"]["steps"]
    assert provided["trigger_types"] == item["reflection"]["trigger_types"]
    assert provided["exceptions"] == item["reflection"]["exceptions"]
    encoded = json.dumps(provided)
    assert encoded.count(item["reflection"]["steps"][0]["instruction"]) == 1
    assert encoded.count(item["reflection"]["steps"][0]["exceptions"][0]) == 1
    assert encoded.count(item["reflection"]["exceptions"][0]) == 1
    assert "original_label" not in encoded and "official_binary_correct" not in encoded


def scheduled_tasks(monkeypatch):
    """Controlled evaluator scheduling data; not public ability samples or scores."""
    from enterprise_agent import public_benchmark_data

    tasks = [{"sample_id": f"controlled-final-{i}", "statement": "An unchanged controlled claim."}
             for i in range(50)]
    labels = {task["sample_id"]: {"label": index % 2,
               "official_answer": "SCORING_METADATA_MUST_STAY_IN_EVALUATOR"}
              for index, task in enumerate(tasks)}
    monkeypatch.setattr(experiment, "load_tasks", lambda *args: tasks)
    monkeypatch.setattr(public_benchmark_data, "load_evaluator_labels", lambda *args: labels)
    return tasks, labels


def test_final_schedule_is_fixed_full_main_groups_and_balanced_common_ablation_subset(tmp_path, monkeypatch):
    tasks, labels = scheduled_tasks(monkeypatch)
    schedule = experiment.final_group_task_ids(tmp_path)
    all_ids = [task["sample_id"] for task in tasks]
    for group in ("G0", "G1", "G2"):
        assert schedule[group] == all_ids
    size = experiment.FINAL_ABLATION_SIZE
    assert size == 28  # Revised pre-test protocol, not changed after observing final performance.
    assert schedule["A_NOSELECT"] == schedule["B_NOVAL"] == all_ids[:size]
    for group in ("A_NOSELECT", "B_NOVAL"):
        assert len(schedule[group]) == size
        assert sum(labels[identifier]["label"] == 0 for identifier in schedule[group]) == size // 2
        assert sum(labels[identifier]["label"] == 1 for identifier in schedule[group]) == size // 2
    assert sum(map(len, schedule.values())) == 150 + 2 * size
    assert 12 + 48 + 48 + 6 + sum(map(len, schedule.values())) == experiment.LIMITS["agent_runs"]
    assert "SCORING_METADATA_MUST" not in json.dumps(schedule)
    assert experiment.final_group_task_ids(tmp_path) == schedule


def test_final_schedule_refuses_insufficient_label_coverage_without_dropping_tasks(tmp_path, monkeypatch):
    _, labels = scheduled_tasks(monkeypatch)
    for row in labels.values():
        row["label"] = 0
    with pytest.raises(ValueError, match="balanced|size"):
        experiment.final_group_task_ids(tmp_path)


def test_final_runner_keeps_each_scheduled_denominator_and_never_supplies_labels(tmp_path, monkeypatch):
    tasks = run_fixture(tmp_path, monkeypatch, count=50)
    size = experiment.FINAL_ABLATION_SIZE
    schedule = {group: [task["sample_id"] for task in tasks[:50 if group in {"G0", "G1", "G2"} else size]]
                for group in experiment.GROUPS}
    # Explicit verifier double isolates runner scheduling, not actual publication/freeze acceptance.
    monkeypatch.setattr(experiment, "verify_freeze", lambda _: {"group_task_ids": schedule})
    observed = []

    def controlled_runner(question, documents, **kwargs):
        task = kwargs["experiment_options"]["benchmark_task"]
        assert "label" not in task and "gold_inds" not in task
        assert "EVALUATOR_ONLY_SENTINEL" not in json.dumps(kwargs["experiment_options"], default=str)
        assert "SECRET_SUPPORT_MARKER" not in json.dumps(kwargs["experiment_options"], default=str)
        observed.append((task["sample_id"], kwargs["session_id"]))
        failed = task["sample_id"].endswith("-0")
        return {"status": "timeout" if failed else "completed", "mode": "live_agent",
                "model_calls": 1, "tool_calls": 0,
                "report": None if failed else {"prediction": "entailed", "evidence_ids": []},
                "token_usage": {"reported_calls": 1, "total_tokens": 100, "unreported_calls": 0}}

    result = experiment.run_phase(tmp_path, "controlled-final-schedule", "test", ["G0", "A_NOSELECT"],
                                   runner=controlled_runner)
    assert len(observed) == len(result["records"]) == 50 + size
    assert len({session for _, session in observed}) == 50 + size
    for group, count in (("G0", 50), ("A_NOSELECT", size)):
        stats = result["by_group"][group]
        assert stats["denominator"] == count and stats["unanswered_or_failed"] == 1
        assert stats["prediction_coverage"] == count - 1
        assert stats["live_runs"] == 0 and stats["official_accuracy_reportable"] is None
    assert result["paired"]["G0_vs_A_NOSELECT"]["denominator"] == size
    assert result["configuration"]["group_task_ids"] == schedule
    assert not (tmp_path / "runtime/public_benchmark/ev-v1/budget.sqlite3").exists()


@pytest.mark.parametrize("plan", [{"G2": []}, {"G2": ["controlled-0", "controlled-0"]},
    {"G2": ["outside-fixed-development"]}, {"G0": ["controlled-0"]}, {}])
def test_candidate_plan_rejects_empty_duplicate_unknown_or_wrong_group_before_execution(tmp_path, monkeypatch, plan):
    run_fixture(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="dev|subset|group|plan"):
        experiment.run_phase(tmp_path, "controlled-invalid-plan", "dev", ["G2"],
            planned_group_tasks=plan, runner=lambda *args, **kwargs: pytest.fail("Must not execute"))
    assert not (experiment.base(tmp_path) / "controlled-invalid-plan").exists()
    assert not (tmp_path / "runtime/public_benchmark/ev-v1/contract-budget.sqlite3").exists()


@pytest.mark.parametrize("split,count", [("train", 12), ("test", 50)])
def test_candidate_plan_is_dev_only_and_cannot_override_final_schedule(tmp_path, monkeypatch, split, count):
    run_fixture(tmp_path, monkeypatch, count=count)
    monkeypatch.setattr(experiment, "verify_freeze", lambda _: {"group_task_ids": {
        group: [f"controlled-{i}" for i in range(count)] for group in experiment.GROUPS}})
    with pytest.raises(ValueError, match="dev-only"):
        experiment.run_phase(tmp_path, "controlled-wrong-split", split, ["G2"],
            planned_group_tasks={"G2": ["controlled-0"]},
            runner=lambda *args, **kwargs: pytest.fail("Must not execute"))
    assert not (experiment.base(tmp_path) / "controlled-wrong-split").exists()


def test_candidate_plan_runs_only_registered_subset_and_keeps_full_task_registry(tmp_path, monkeypatch):
    tasks = run_fixture(tmp_path, monkeypatch)
    ids = [tasks[index]["sample_id"] for index in (0, 4)]
    observed = []

    def controlled_runner(question, documents, **kwargs):
        task = kwargs["experiment_options"]["benchmark_task"]
        assert "label" not in task and "gold_inds" not in task
        observed.append(task["sample_id"])
        return {"status": "completed", "report": {"prediction": "entailed", "evidence_ids": []},
            "mode": "contract_test", "model_calls": 1, "tool_calls": 0,
            "token_usage": {"reported_calls": 1, "total_tokens": 100, "unreported_calls": 0}}

    result = experiment.run_phase(tmp_path, "controlled-candidate-plan", "dev", ["G2"],
        planned_group_tasks={"G2": ids}, runner=controlled_runner)
    assert observed == ids
    assert len(result["configuration"]["task_ids"]) == 12
    assert result["configuration"]["group_task_ids"] == {"G2": ids}
    assert result["by_group"]["G2"]["denominator"] == 2
    assert result["by_group"]["G2"]["official_accuracy_reportable"] is None
    assert experiment.ledger(tmp_path, contract_test=True).summary()["reserved"]["agent_runs"] == 2


def development_decision_fixture(root, *, original_failure=False):
    """Controlled evaluator records, never real model logs or benchmark claims."""
    directory = experiment.base(root)
    formation = directory / "formation/experiences.public.json"
    formation.parent.mkdir(parents=True)
    item = experience()
    formation.write_text(json.dumps({"experiences": [item]}), encoding="utf-8")
    record_dir = directory / "development-v2/records"
    record_dir.mkdir(parents=True)
    for index in range(12):
        for group in ("G0", "G1", "G2", "A_NOSELECT"):
            selected = [item] if group == "G2" and index in (0, 1) else []
            row = {"sample_id": f"controlled-{index}", "group": group,
                "score": {"official_binary_correct": not (original_failure and group == "G2" and index == 0)},
                "selection": {"selected": selected}, "experience_execution": [{"matched_steps": 2}],
                "result": {"mode": "contract_test", "boundary": "Engineering decision fixture"}}
            (record_dir / f"{index}-{group}.json").write_text(json.dumps(row), encoding="utf-8")
    return item, directory


def write_development_repeat(directory, item, *, correct=True):
    record_dir = directory / "candidate-validation-1/records"
    record_dir.mkdir(parents=True)
    row = {"sample_id": "controlled-0", "group": "G2", "score": {"official_binary_correct": correct},
           "selection": {"selected": [item]}, "experience_execution": [{"matched_steps": 2}],
           "result": {"mode": "contract_test", "boundary": "Controlled repeated development trial"}}
    (record_dir / "0-G2.json").write_text(json.dumps(row), encoding="utf-8")


@pytest.mark.parametrize("original_failure,repeat_correct", [(True, True), (False, False)])
def test_any_paired_failure_in_repeated_task_remains_reject_and_does_not_increase_independent_count(
        tmp_path, original_failure, repeat_correct):
    item, directory = development_decision_fixture(tmp_path, original_failure=original_failure)
    write_development_repeat(directory, item, correct=repeat_correct)
    result = experiment.development_decision(tmp_path, phase="development-v2")
    decision = result["decisions"][0]
    assert decision["decision"] == "reject_observed_harm"
    assert decision["applicable_development_tasks"] == 2
    assert decision["correct_to_wrong"] == 1
    assert result["retained_ids"] == [] and result["candidate_validation_runs"] == 1


def test_candidate_decision_preserves_zero_retained_history_and_updates_only_traced_active_pointer(tmp_path):
    item, directory = development_decision_fixture(tmp_path)
    active = directory / "development-selection.public.json"
    preserved = b'{"retained_ids":[],"boundary":"controlled previous zero-retained selection"}'
    active.write_bytes(preserved)
    historical = directory / "development-v2-selection.public.json"
    historical.write_bytes(preserved)
    write_development_repeat(directory, item)
    result = experiment.development_decision(tmp_path, phase="development-v2")
    assert result["retained_ids"] == [item["card"]["knowledge_id"]]
    assert json.loads((directory / "development-selection-before-candidates.public.json").read_text()) == json.loads(preserved)
    assert historical.read_bytes() == preserved
    assert json.loads(active.read_text()) == result
    candidate_path = directory / "development-v2-candidate-selection.public.json"
    before = candidate_path.read_bytes()
    with pytest.raises(FileExistsError):
        experiment.development_decision(tmp_path, phase="development-v2")
    assert candidate_path.read_bytes() == before
    assert json.loads(active.read_text()) == result


def test_candidate_trials_pick_first_applicable_distinct_tables_without_evaluator_feedback(tmp_path, monkeypatch):
    from enterprise_agent import public_benchmark_data

    formation = experiment.base(tmp_path) / "formation/experiences.public.json"
    formation.parent.mkdir(parents=True)
    pool = []
    for index in range(4):
        item = experience()
        item["card"]["knowledge_id"] = f"controlled-candidate-{index}"
        item["reflection"]["trigger_types"] = ["count"]
        pool.append(item)
    formation.write_text(json.dumps({"experiences": pool}), encoding="utf-8")
    tasks = [{"sample_id": f"controlled-dev-{index}", "table_id": table,
              "statement": "Exactly enough listed rows have the stated property."}
             for index, table in enumerate(("same-original.csv", "same-original.csv", "other-original.csv"))]
    monkeypatch.setattr(experiment, "load_tasks", lambda *args: tasks)
    monkeypatch.setattr(experiment, "load_table", lambda *args: {"headers": ["name", "count"]})
    monkeypatch.setattr(public_benchmark_data, "load_evaluator_labels", lambda *args:
                        pytest.fail("Candidate task eligibility must never inspect official labels"))
    calls = []

    def controlled_phase(root, phase, split, groups, **kwargs):
        calls.append({"phase": phase, "split": split, "groups": groups, **kwargs})
        return {"by_group": {}, "boundary": "Scheduling double, no model run"}

    monkeypatch.setattr(experiment, "run_phase", controlled_phase)
    experiment.validate_unexposed_candidates(tmp_path)
    assert len(calls) == 3
    assert all(call["split"] == "dev" and call["groups"] == ["G2"] for call in calls)
    assert all(call["planned_group_tasks"] == {"G2": ["controlled-dev-0", "controlled-dev-2"]} for call in calls)
    assert all(len(call["experiences"]) == 1 for call in calls)
    plan = json.loads((experiment.base(tmp_path) / "candidate-validation-plan.public.json").read_text())
    assert plan["uses_official_scores"] is False
    assert all(entry["task_ids"] == ["controlled-dev-0", "controlled-dev-2"] for entry in plan["plan"])
    with pytest.raises(FileExistsError):
        experiment.validate_unexposed_candidates(tmp_path)
    assert len(calls) == 3
