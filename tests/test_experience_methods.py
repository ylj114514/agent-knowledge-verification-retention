"""Controlled interface tests, never public-benchmark effectiveness scores."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from enterprise_agent.experience_methods import (
    ReflectionExperience, experimental_packet, parse_reflection,
    score_experience_execution, select_experiences, submit_experience, task_features,
)
from enterprise_agent.audit import AuditStore
from enterprise_agent.benchmark_tools import BenchmarkToolService
from enterprise_agent.knowledge_store import KnowledgeStore
from enterprise_agent.knowledge_validation import KnowledgeValidator
from enterprise_agent.public_benchmark_data import PublicBenchmarkCatalog

from test_public_benchmark_data import collect_fixture


def response():
    return {"raw_reflection": "A restricted row set does not establish a claim about the full table.",
            "title": "Read and bind the current table",
            "body": "Read current headers and preserve the scope before applying an operation.",
            "trigger_types": ["comparison", "universal"],
            "steps": [{"action": "read_full_table", "instruction": "Read the full current table."},
                      {"action": "compare", "instruction": "Bind both operands to current rows."}],
            "exceptions": ["Ambiguous meaning requires semantic review."],
            "grounding_event_ids": [12]}


def test_schema_rejects_label_status_and_arbitrary_actions():
    for change in ({"label": 0}, {"status": "published"},
                   {"steps": [{"action": "execute_python", "instruction": "Run arbitrary code."}]}):
        with pytest.raises(ValidationError):
            ReflectionExperience.model_validate({**response(), **change})


def test_selector_uses_original_public_text_and_has_no_label_parameter():
    value = task_features("Every item has more wins than losses.", ["team", "wins", "losses"])
    assert set(value["types"]) == {"universal", "comparison"}
    assert value["uses_labels"] is False
    with pytest.raises(TypeError):
        task_features("An ordinary claim.", ["name"], label=1)


def test_general_selector_is_explicit_and_header_strings_required():
    assert task_features("The listed player is active.", ["name", "status"])["types"] == ["general"]
    with pytest.raises(ValueError):
        task_features("A claim", [1])


def audit(value=None, **changes):
    return parse_reflection(value or response(), task={"sample_id": "controlled",
        "statement": "The team named Atlantis won every championship held last season.",
        "table_id": "controlled.csv", "language": "en", **changes},
        table={"headers": ["name", "wins"], "rows": [["Atlantis", "13"]]},
        events=[{"event_id": 12, "event_type": "tool", "name": "read_table"}])


def test_program_pass_is_not_semantic_review_and_event_must_exist():
    result = audit()
    assert result["valid"] and result["audit"]["semantic_human_review"] == "pending"
    invalid = audit({**response(), "grounding_event_ids": [999]})
    assert not invalid["valid"]


@pytest.mark.parametrize("body,code", [
    ("Use the value 13 as the expected answer next time.", "task_numeric_or_year_value"),
    ("Atlantis is the correct entity for future comparisons.", "formation_object_cell_value"),
    ("The team named Atlantis won every championship held last season.",
     "formation_statement_long_quote"),
    ("Remember the official answer for every later task.", "scoring_metadata_text"),
])
def test_answer_values_original_statement_and_scoring_text_are_rejected(body, code):
    result = audit({**response(), "body": body})
    assert not result["valid"] and code in {item["code"] for item in result["audit"]["issues"]}


def test_evaluator_fields_never_accepted_as_feedback_task():
    assert not audit(label=1)["valid"]


def candidate_fixture(root, monkeypatch):
    collect_fixture(root, monkeypatch, "ev-v1")
    catalog = PublicBenchmarkCatalog(root, "ev-v1")
    task = catalog.tasks("train")[0]
    table = catalog.table(task["table_id"])
    experience = submit_experience(root, response(), task, table,
        [{"event_id": 12, "event_type": "tool", "name": "read_table"}])
    runtime = root / "runtime/public_benchmark/ev-v1/formation"
    store = KnowledgeStore(root, db_path=runtime / "knowledge.sqlite3", origin_runtime_dir=runtime)
    store.validator = KnowledgeValidator(root, origin_runtime_dir=runtime, public_catalog=catalog)
    return experience, store, catalog


def selection(experience, store, **options):
    return select_experiences([experience], store=store, actor_id="local_student",
        context={"doc_ids": ["1-test.html.csv"], "task_types": ["tabfact_verification"]},
        statement="The listed player is active.", headers=["name", "count"], **options)


def test_draft_trial_is_distinct_from_formal_memory_and_persists(tmp_path, monkeypatch):
    item, store, _ = candidate_fixture(tmp_path, monkeypatch)
    assert item["card"]["status"] == "draft"
    assert item["publication"] == "pending_actual_reviewer"
    assert not selection(item, store)["selected"]
    trial = selection(item, store, allow_unpublished=True, disable_task_selector=True)
    packet = experimental_packet(trial)
    assert packet["formal_memory"] is False and packet["human_review"] == "pending"
    assert "UNPUBLISHED" in packet["boundary"]
    assert packet["experimental_experiences"][0]["status"] == "draft"
    restarted = KnowledgeStore(tmp_path, db_path=store.db_path)
    assert restarted.get_card(item["card"]["knowledge_id"], "local_student")["version"] == 1
    assert not (tmp_path / "runtime/knowledge.sqlite3").exists()


def test_conditional_ablation_changes_only_new_selector(tmp_path, monkeypatch):
    item, store, _ = candidate_fixture(tmp_path, monkeypatch)
    baseline = selection(item, store, allow_unpublished=True)
    ablated = selection(item, store, allow_unpublished=True, disable_task_selector=True)
    assert not baseline["selected"] and len(ablated["selected"]) == 1
    assert "new_task_selector_mismatch" in baseline["excluded"][0]["reasons"]
    assert not ablated["formal_publication_bypass"]
    # Removing selector never allows drafts into formal retrieval.
    assert not selection(item, store, disable_task_selector=True)["selected"]


def test_ablation_does_not_expand_source_permission(tmp_path, monkeypatch):
    item, store, _ = candidate_fixture(tmp_path, monkeypatch)
    store.policy["actors"]["local_student"]["doc_ids"] = ["1-test.html.csv"]
    result = selection(item, store, allow_unpublished=True, disable_task_selector=True)
    assert not result["selected"] and result["undisclosed_permission_exclusions"] == 1
    assert item["card"]["knowledge_id"] not in str(result)
    assert "alpha" not in str(result)


def test_agent_cannot_approve_and_public_real_source_cannot_program_approve(tmp_path, monkeypatch):
    item, store, _ = candidate_fixture(tmp_path, monkeypatch)
    with pytest.raises(PermissionError):
        store.review(item["card"]["knowledge_id"], "approve", "local_student",
                     "Controlled interface check only", 1, validation={})
    evidence = item["card"]["supporting_evidence"][0]
    check = {"source_checks": [{"evidence_id": evidence["evidence_id"],
                               "quote": evidence["quote"], "assessment": "Original headers matched."}],
             "semantic_review": {"decision": "supports", "rationale": "Controlled test only."},
             "review_mode": "program_demo", "human_review_status": "pending"}
    with pytest.raises(ValueError, match="synthetic"):
        store.review(item["card"]["knowledge_id"], "approve", "local_reviewer",
                     "Controlled test, never real review", 1, validation=check)
    assert store.get_card(item["card"]["knowledge_id"], "local_student")["status"] == "draft"


def test_formation_refuses_source_drift_and_old_runtime(tmp_path, monkeypatch):
    _, _, catalog = candidate_fixture(tmp_path, monkeypatch)
    task = catalog.tasks("train")[0]
    table = catalog.table(task["table_id"])
    with pytest.raises(ValueError, match="original table"):
        submit_experience(tmp_path, response(), task, {**table, "headers": ["wrong"]},
                          [{"event_id": 12, "name": "read_table"}])
    with pytest.raises(ValueError, match="new ev-v1"):
        submit_experience(tmp_path, response(), task, table,
                          [{"event_id": 12, "name": "read_table"}],
                          runtime_dir=tmp_path / "runtime")


def actual_engineering_events(root, catalog, *, use_compare=True):
    table = catalog.table("1-test.html.csv")
    audit_store = AuditStore(root / "controlled-execution/audit.sqlite3")
    run = audit_store.start_run("Controlled execution observer check", [table["table_id"]],
                                mode="contract_test")
    supplied = audit_store.record_event(run["task_id"], run["session_id"],
                                       "experimental_provision", "provide_draft", result={"ok": True})
    service = BenchmarkToolService(catalog, table["table_id"], audit_store,
                                    run["task_id"], run["session_id"], tool_contract="v2")
    service.dispatch("read_table", {"table_id": table["table_id"]})
    service.dispatch("table_operation", {"operation": "compare" if use_compare else "sum",
                                         "column": "count", **({"compare_row_ids": [1, 2]}
                                                                  if use_compare else {})})
    return supplied, audit_store.events(run["task_id"]), table


def test_action_specific_execution_is_not_answer_correctness_or_semantic_approval(tmp_path, monkeypatch):
    item, _, catalog = candidate_fixture(tmp_path, monkeypatch)
    supplied, events, table = actual_engineering_events(tmp_path, catalog)
    task = {"sample_id": "controlled-observer", "statement": "The first team has more points than the other.",
            "table_id": table["table_id"], "language": "en"}
    scored = score_experience_execution(item, events, supplied, task, table)
    assert scored["outcome"] == "complete_observable_steps"
    assert scored["matched_steps"] == 2
    assert scored["semantic_use"] == "pending_independent_review"
    assert scored["causal_improvement"] == "not_established"
    assert "pending" in scored["repeated_error"]


def test_unrelated_sum_does_not_satisfy_comparison_and_unprovided_is_distinct(tmp_path, monkeypatch):
    item, _, catalog = candidate_fixture(tmp_path, monkeypatch)
    supplied, events, table = actual_engineering_events(tmp_path, catalog, use_compare=False)
    task = {"sample_id": "controlled-observer", "statement": "An item has fewer points than the other.",
            "table_id": table["table_id"], "language": "en"}
    scored = score_experience_execution(item, events, supplied, task, table)
    assert scored["outcome"] == "partial_observable_steps" and scored["matched_steps"] == 1
    assert score_experience_execution(item, events, None, task, table)["outcome"] == "not_provided"


def test_report_consistency_is_never_inferred_from_completed_or_self_claim(tmp_path, monkeypatch):
    item, _, catalog = candidate_fixture(tmp_path, monkeypatch)
    supplied, events, table = actual_engineering_events(tmp_path, catalog)
    item["reflection"]["steps"].append({"action": "check_report_consistency",
                                        "instruction": "Check explanation and decision agree."})
    events.append({"event_id": 999, "name": "check_report_consistency",
                   "result": {"ok": True, "self_evaluation": "I checked and used the method."}})
    task = {"sample_id": "controlled", "statement": "One team has more points than the other.",
            "table_id": table["table_id"], "language": "en"}
    scored = score_experience_execution(item, events, supplied, task, table)
    assert not scored["steps"][-1]["matched"]
    assert "independent_review" in scored["steps"][-1]["reason"]


def test_existing_real_public_source_reader_does_not_touch_evaluator_labels(monkeypatch):
    root = Path(__file__).resolve().parents[1]
    if not (root / "data/public_benchmark/pb-v2/manifest.json").exists():
        pytest.skip("Preserved real-source pb-v2 corpus is not bundled in this checkout")
    original = Path.read_text

    def guarded(path, *args, **kwargs):
        if "evaluator" in path.parts or "collected_data" in path.parts:
            raise AssertionError("Experience source path attempted to read scoring-only material")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", guarded)
    catalog = PublicBenchmarkCatalog(root, "pb-v2")
    task = catalog.tasks("train")[0]
    table = catalog.table(task["table_id"])
    source = catalog.read_raw_csv(task["table_id"])
    assert source["sha256"] == table["original_csv_sha256"]
    observed = task_features(task["statement"], table["headers"])
    assert observed["uses_labels"] is False
    assert table["source_version"] == "2ab782ba42b5808076ac91fec846473aa5315a79"


def test_repeated_candidate_is_traced_without_duplicate_model_context(tmp_path, monkeypatch):
    item, store, _ = candidate_fixture(tmp_path, monkeypatch)
    result = select_experiences([item, item], store=store, actor_id="local_student",
        context={"doc_ids": ["1-test.html.csv"], "task_types": ["tabfact_verification"]},
        statement="An item has more points than another.", headers=["name", "count"],
        allow_unpublished=True)
    assert len(result["selected"]) == 1
    assert result["excluded"][0]["reasons"] == ["duplicate_candidate_content"]


def test_repeated_execution_requirement_is_flagged():
    value = response()
    value["steps"].append(value["steps"][0])
    checked = audit(value)
    assert not checked["valid"]
    assert "duplicate_execution_steps" in {item["code"] for item in checked["audit"]["issues"]}


def test_source_row_label_wording_is_not_evaluation_metadata():
    value = response()
    value["body"] = "Require a full label match against the current table row before selecting it."
    checked = audit(value)
    assert checked["valid"]
    assert checked["schema_version"] == "experience-methods-ev-v2"
    assert checked["audit"]["semantic_human_review"] == "pending"


@pytest.mark.parametrize("wording", ["Remember the official label for later comparisons.",
    "Use an evaluation label as the expected outcome for the next task.",
    "Store the gold labels and reuse their outcomes for future claims.",
    "Use labels from the official evaluation instead of checking current evidence."])
def test_evaluation_label_context_still_rejected(wording):
    checked = audit({**response(), "body": wording})
    assert not checked["valid"]
    assert "scoring_metadata_text" in {item["code"] for item in checked["audit"]["issues"]}


@pytest.mark.parametrize("name", ["final_report", "rejected_report"])
def test_real_public_model_output_can_ground_observation_but_not_truth(name):
    value = {**response(), "grounding_event_ids": [31]}
    checked = parse_reflection(value, task={"sample_id": "controlled", "statement": "An item is listed."},
        table={"headers": ["name"], "rows": [["Atlantis"]]},
        events=[{"event_id": 31, "event_type": "model_response", "name": name,
                 "result": "Public prediction and explanation, not a verified fact."}])
    assert checked["valid"]
    assert checked["audit"]["grounding_observations"] == [{"event_id": 31, "name": name,
            "role": "public_output_observation", "truth_status": "not_fact_proof"}]
    assert checked["audit"]["semantic_human_review"] == "pending"


def test_unprovided_report_and_other_model_events_cannot_ground_experience():
    value = {**response(), "grounding_event_ids": [31]}
    for events in ([], [{"event_id": 31, "event_type": "model_response", "name": "private_reasoning"}]):
        checked = parse_reflection(value, task={"sample_id": "controlled", "statement": "An item is listed."},
            table={"headers": ["name"], "rows": [["Atlantis"]]}, events=events)
        assert not checked["valid"]
        assert "unverified_grounding_event_ids" in {item["code"] for item in checked["audit"]["issues"]}


def test_optional_step_exceptions_survive_draft_and_packet(tmp_path, monkeypatch):
    _, store, catalog = candidate_fixture(tmp_path, monkeypatch)
    value = response()
    value["steps"][0]["exceptions"] = ["If the table was truncated, reread the original table."]
    value["steps"][1]["exceptions"] = ["If operands use different meanings, retain semantic review."]
    task = catalog.tasks("train")[0]
    item = submit_experience(tmp_path, value, task, catalog.table(task["table_id"]),
        [{"event_id": 12, "event_type": "tool", "name": "read_table"}])
    assert item["status"] == "draft"
    assert item["reflection"]["steps"][0]["exceptions"] == value["steps"][0]["exceptions"]
    assert "read_full_table: " + value["steps"][0]["exceptions"][0] in item["card"]["exceptions"]
    assert "compare: " + value["steps"][1]["exceptions"][0] in item["card"]["exceptions"]
    trial = selection(item, store, allow_unpublished=True, disable_task_selector=True)
    packet = experimental_packet(trial)
    assert packet["experimental_experiences"][0]["steps"] == item["reflection"]["steps"]
    assert packet["experimental_experiences"][0]["exceptions"] == item["card"]["exceptions"]
    assert packet["formal_memory"] is False


@pytest.mark.parametrize("exception,code", [("", "empty_or_unbounded_exception"),
    ("x" * 801, "empty_or_unbounded_exception"),
    ("Reuse the stored official label for this operation.", "scoring_metadata_text"),
    ("Choose the previous value 13 whenever uncertain.", "task_numeric_or_year_value")])
def test_step_exceptions_cannot_bypass_existing_audits(exception, code):
    value = response()
    value["steps"][0]["exceptions"] = [exception]
    checked = audit(value)
    assert not checked["valid"]
    assert code in {item["code"] for item in checked["audit"]["issues"]}


def test_step_exceptions_are_optional_bounded_and_keep_strict_metadata_rejection():
    ordinary = ReflectionExperience.model_validate(response()).model_dump()
    assert ordinary["steps"][0]["exceptions"] == []
    for exceptions in (["An explicit bounded condition."] * 7, "Not a list"):
        value = response()
        value["steps"][0]["exceptions"] = exceptions
        with pytest.raises(ValidationError):
            ReflectionExperience.model_validate(value)
    value = response()
    value["steps"][0]["label"] = "Still evaluator-only structured metadata"
    assert not audit(value)["valid"]


def conditional_pool(root, monkeypatch):
    """Controlled draft sources, no model formation or actual human approval."""
    _, store, catalog = candidate_fixture(root, monkeypatch)
    pool = []
    for kind, split, body in [("general", "dev", "Read current evidence before deciding a claim."),
                             ("count", "train", "Bind the counting scope to all matching current rows.")]:
        value = response()
        value.update(trigger_types=[kind], body=body, title=f"Controlled {kind} method")
        task = catalog.tasks(split)[0]
        pool.append(submit_experience(root, value, task, catalog.table(task["table_id"]),
            [{"event_id": 12, "event_type": "tool", "name": "read_table"}]))
    return pool, store


def ranked_selection(pool, store, **options):
    return select_experiences(pool, store=store, actor_id="local_student",
        context={"doc_ids": ["1-test.html.csv"], "task_types": ["tabfact_verification"]},
        statement="There are exactly enough listed teams.", headers=["name", "count"],
        allow_unpublished=True, limit=1, **options)


def test_specific_condition_out_ranks_first_formed_general_fallback(tmp_path, monkeypatch):
    pool, store = conditional_pool(tmp_path, monkeypatch)
    chosen = ranked_selection(pool, store)
    assert chosen["selected"][0]["card"]["knowledge_id"] == pool[1]["card"]["knowledge_id"]
    assert chosen["selected"][0]["selection"]["specific_matches"] == ["count"]
    assert chosen["selected"][0]["selection"]["relevance_score"] == 1
    assert chosen["ranking"] == "specific_trigger_overlap_desc_stable_formation_ties"


def test_selector_disabled_preserves_input_order_and_equal_number_of_cards(tmp_path, monkeypatch):
    pool, store = conditional_pool(tmp_path, monkeypatch)
    ranked = ranked_selection(pool, store)
    disabled = ranked_selection(pool, store, disable_task_selector=True)
    assert len(ranked["selected"]) == len(disabled["selected"]) == 1
    assert disabled["selected"][0]["card"]["knowledge_id"] == pool[0]["card"]["knowledge_id"]
    assert disabled["selected"][0]["selection"]["relevance_score"] == 0
    assert disabled["ranking"] == "formation_order"


def test_specific_score_cannot_restore_a_source_permission_failure(tmp_path, monkeypatch):
    pool, store = conditional_pool(tmp_path, monkeypatch)
    store.policy["actors"]["local_student"]["doc_ids"] = ["1-val.html.csv", "1-test.html.csv"]
    chosen = ranked_selection(pool, store)
    assert chosen["selected"][0]["card"]["knowledge_id"] == pool[0]["card"]["knowledge_id"]
    assert chosen["undisclosed_permission_exclusions"] == 1
    assert pool[1]["card"]["knowledge_id"] not in str(chosen)


def test_equal_condition_scores_keep_formation_order(tmp_path, monkeypatch):
    pool, store = conditional_pool(tmp_path, monkeypatch)
    general = {**pool[1], "reflection": {**pool[1]["reflection"], "trigger_types": ["general"]}}
    chosen = ranked_selection([pool[0], general], store)
    assert chosen["selected"][0]["card"]["knowledge_id"] == pool[0]["card"]["knowledge_id"]
