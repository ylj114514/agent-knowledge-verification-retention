import json
from pathlib import Path

import pytest

from enterprise_agent.agent import run_agent
from enterprise_agent.config import ModelConfig
from enterprise_agent.research_experiment import (
    _dataset_split_checks, _fixed_run_budgets, _method_task_observation, _pair_fits,
    _knowledge_usage_v2, snapshot_database,
)
from enterprise_agent.verification_tools import VerificationToolService

from test_verification_agent import (
    DOC_ID, FixtureIndex, ReactiveVerificationModel, claim,
    verification_root as verification_fixture,
)

verification_root = verification_fixture


def prepare_prompts(root):
    source = Path(__file__).resolve().parents[1] / "prompts"
    for name in ("system_verification_experiment.txt", "system_knowledge_experiment_addendum.txt"):
        (root / "prompts" / name).write_text((source / name).read_text(encoding="utf-8"), encoding="utf-8")


def test_experiment_runtime_leaves_original_runtime_untouched(verification_root, tmp_path):
    root = verification_root
    prepare_prompts(root)
    original = root / "runtime"
    original.mkdir()
    marker = original / "existing.txt"
    marker.write_text("preserve", encoding="utf-8")
    isolated = tmp_path / "experiment-run"
    model = ReactiveVerificationModel()
    result = run_agent("中性核验任务", [DOC_ID], ModelConfig(), root=root,
        model=model, variant="V", claims=[claim()],
        experiment_options={"prompt_profile": "research_v1", "runtime_dir": isolated})
    assert result["status"] == "completed", result
    assert marker.read_text(encoding="utf-8") == "preserve"
    assert not (original / "audit.sqlite3").exists()
    assert not (original / "verification.sqlite3").exists()
    assert (isolated / "audit.sqlite3").exists()
    assert (isolated / "verification.sqlite3").exists()
    first = model.seen_messages[0]
    assert "长期记忆" not in first[0].content
    assert "标准答案" in first[0].content and "search_knowledge" not in first[0].content


def test_experiment_invalid_profile_and_default_runtime_blocked(verification_root):
    for options in ({"prompt_profile": "secret"},
                    {"prompt_profile": "research_v1", "runtime_dir": verification_root / "runtime"}):
        with pytest.raises(ValueError):
            run_agent("q", [DOC_ID], root=verification_root, variant="V", experiment_options=options)


def test_token_reservation_stops_before_model_call(verification_root, tmp_path):
    prepare_prompts(verification_root)
    model = ReactiveVerificationModel()
    result = run_agent("中性任务", [DOC_ID], ModelConfig(), root=verification_root,
        model=model, variant="V", claims=[claim()], experiment_options={
            "prompt_profile": "research_v1", "runtime_dir": tmp_path / "tokens", "max_total_tokens": 128})
    assert result["status"] == "budget_exhausted"
    assert result["model_calls"] == 0


def test_snapshot_is_new_and_existing_db_preserved(tmp_path):
    import sqlite3
    source, target = tmp_path / "source.sqlite3", tmp_path / "snapshot.sqlite3"
    with sqlite3.connect(source) as db:
        db.execute("CREATE TABLE old(x)")
        db.execute("INSERT INTO old VALUES(42)")
    original = source.read_bytes()
    snapshot_database(source, target)
    assert source.read_bytes() == original
    with sqlite3.connect(target) as db:
        assert db.execute("SELECT x FROM old").fetchone()[0] == 42
    with pytest.raises(ValueError):
        snapshot_database(source, target)


def test_group_overlap_rejected_including_plural_paraphrases():
    tasks = [{"split": "train", "group_id": "f1", "paraphrase_group_ids": ["p1"]},
             {"split": "test", "group_id": "f2", "paraphrase_group_ids": ["p1"]}]
    with pytest.raises(ValueError):
        _dataset_split_checks(tasks)


def test_verification_ctor_isolated_db(verification_root, tmp_path):
    from enterprise_agent.audit import AuditStore
    from enterprise_agent.catalog import DataCatalog
    audit = AuditStore(tmp_path / "isolated/audit.sqlite3")
    run = audit.start_run("q", [DOC_ID], mode="tool_demo")
    service = VerificationToolService(DataCatalog(verification_root), [DOC_ID], audit,
        run["task_id"], run["session_id"], FixtureIndex(verification_root), [claim()],
        runtime_dir=tmp_path / "isolated")
    assert service.verification_store.db_path == tmp_path / "isolated/verification.sqlite3"
    assert not (verification_root / "runtime/verification.sqlite3").exists()


def test_public_prompt_k_addendum_is_only_optional_knowledge_capability():
    root = Path(__file__).resolve().parents[1]
    prompt = (root / "prompts/system_knowledge_experiment_addendum.txt").read_text(encoding="utf-8")
    assert "自行决定" in prompt
    assert "先调用" not in prompt
    assert "此实验只读" in prompt
    assert "正确答案" not in prompt


def test_gold_fields_not_in_agent_input(verification_root, tmp_path):
    prepare_prompts(verification_root)
    model = ReactiveVerificationModel()
    run_agent("核验", [DOC_ID], ModelConfig(), root=verification_root, model=model,
              variant="V", claims=[claim()], experiment_options={
                  "prompt_profile": "research_v1", "runtime_dir": tmp_path / "gold-isolation"})
    serialized = json.dumps(model.initial_input)
    assert "expected_status" not in serialized
    assert "supporting_evidence" not in serialized
    assert "scoring" not in serialized


def test_full_paired_contract_freezes_sessions_tokens_and_database(verification_root, tmp_path, monkeypatch):
    import sys
    import enterprise_agent.research_experiment as experiment
    from enterprise_agent.knowledge_store import KnowledgeStore

    root = verification_root
    prepare_prompts(root)
    KnowledgeStore(root)  # Empty formal memory is still a valid controlled condition.
    source_bytes = (root / "runtime/knowledge.sqlite3").read_bytes()
    retrieval = {"retrieval": {"default_mode": "bm25", "top_k": 5,
                               "candidate_k": 20, "rrf_k": 60}}

    class CompatibleIndex(FixtureIndex):
        def __init__(self, root, config=None):
            super().__init__(root)

    class UsageModel(ReactiveVerificationModel):
        def invoke(self, messages, **kwargs):
            response = super().invoke(messages, **kwargs)
            response.usage_metadata = {"input_tokens": 20, "output_tokens": 5, "total_tokens": 25}
            return response

    monkeypatch.setattr(experiment, "EvidenceIndex", CompatibleIndex)
    monkeypatch.setattr(experiment, "load_retrieval_config", lambda *args: retrieval)
    monkeypatch.setattr(sys.modules["enterprise_agent.retrieval"], "EvidenceIndex", CompatibleIndex)
    tasks_path, labels_path = tmp_path / "tasks.json", tmp_path / "labels.json"
    tasks_path.write_text(json.dumps({"dataset_version": "contract-only", "tasks": [{
        "task_id": "t1", "split": "test", "group_id": "f1", "doc_ids": [DOC_ID],
        "claims": [claim()], "question": "核验待验证说法。", "is_synthetic": True,
        "context": {"companies": ["虚构甲企业"], "report_periods": ["2024"],
                    "available_on": "2026-10-05"}}]}, ensure_ascii=False), encoding="utf-8")
    labels_path.write_text(json.dumps({"labels": [{"task_id": "t1", "expected_status": "supported",
        "independent_human_review": {"status": "pending"}}]}), encoding="utf-8")
    result = experiment.run_paired_experiment(root, tasks_path, labels_path, tmp_path / "paired",
        config=ModelConfig(), model_factory=lambda *_: UsageModel(), max_model_calls_total=10)
    pair = result["pairs"][0]
    assert set(pair["variants"]) == {"V", "K"}
    assert result["actual_budget_usage"]["model_calls"] == 10
    assert result["actual_budget_usage"]["charged_tokens"] == 250
    public = json.loads((tmp_path / "paired/pairs.public.json").read_text(encoding="utf-8"))
    rows = public["records"]
    assert len({row["actual_result"]["session_id"] for row in rows}) == 2
    assert all(row["actual_result"]["mode"] == "contract_test" for row in rows)
    assert all(row["score"]["accepted_status"] == "pending" for row in rows)
    assert all("expected_status" not in row["score"] for row in rows)
    assert (root / "runtime/knowledge.sqlite3").read_bytes() == source_bytes
    initial_payloads = [row["actual_events"][0] for row in rows]
    assert all(row is not None for row in initial_payloads)
    for row in rows:
        run_dir = Path(row["actual_result"]["runtime_directory"])
        private = json.loads((run_dir / "result.evaluation-only.json").read_text(encoding="utf-8"))
        assert private["audit"]["run"]["model_info"]["max_model_calls"] == 5
    assert rows[1]["score"]["method_task_observation"]["retrieval_status"] == "not_queried"
    tiny = experiment.run_paired_experiment(root, tasks_path, labels_path, tmp_path / "tiny-budget",
        config=ModelConfig(), model_factory=lambda *_: UsageModel(), max_tokens_total=127)
    assert all(row["status"] == "not_run" for row in tiny["pairs"][0]["variants"].values())
    assert tiny["by_variant"]["V"]["planned_task_denominator"] == 1
    assert tiny["by_variant"]["V"]["executed_tasks"] == 0
    assert (tmp_path / "tiny-budget/summary.public.json").exists()
    with pytest.raises(ValueError):
        experiment.run_paired_experiment(root, tasks_path, labels_path, tmp_path / "paired")


def test_pair_requires_full_identical_allowances_without_tail_clipping():
    fixed = _fixed_run_budgets(ModelConfig(), 4, 32, 72, 300, 250000)
    assert fixed["max_model_calls"] == 8
    assert fixed["max_total_tokens"] == 62500
    assert _pair_fits(fixed, 16, 36, 148, 125000)
    assert not _pair_fits(fixed, 15, 36, 148, 125000)
    assert not _pair_fits(fixed, 16, 35, 148, 125000)
    assert not _pair_fits(fixed, 16, 36, 147, 125000)
    assert not _pair_fits(fixed, 16, 36, 148, 124999)


def test_method_no_query_differs_from_query_no_match_without_claiming_absence():
    first = _method_task_observation([], [], "K")
    second = _method_task_observation([], [{"event_type": "tool", "name": "search_knowledge",
                                            "result": {"ok": True, "results": []}}], "K")
    assert first["retrieval_status"] == "not_queried"
    assert second["retrieval_status"] == "queried_no_method_found"
    assert first["outcome"] == second["outcome"] == "no_applicable_knowledge_found"
    assert first["task_denominator"] == second["task_denominator"] == 1
    assert _method_task_observation([], [], "V")["task_denominator"] == 0


def test_method_return_requires_same_task_session_version_actual_read_event():
    task = {"doc_ids": ["d1"], "claims": [claim()], "context": {}}
    search = {"event_type": "tool", "event_id": 1, "name": "search_knowledge",
              "task_id": "t1", "session_id": "s1", "result": {"ok": True, "results": [{
                  "kind": "method", "knowledge_id": "k1", "version": 2}]}}
    rows = _knowledge_usage_v2([search], task, {})
    assert rows[0]["actual_read_verified"] is False
    assert rows[0]["assessment"]["outcome"] == "needs_human_review"
    assert _method_task_observation(rows, [search], "K")["retrieval_status"] == "returned_read_not_logged"
    read = {"event_type": "knowledge_read", "event_id": 2, "name": "record_read",
            "task_id": "t1", "session_id": "s1", "result": {"knowledge_id": "k1", "version": 2,
                "read_id": "r1", "task_id": "t1", "session_id": "s1", "event_id": 1}}
    matched = _knowledge_usage_v2([search, read], task, {})
    assert matched[0]["actual_read_verified"] is True
    assert matched[0]["read_event_id"] == 2
    read["result"]["session_id"] = "another_session"
    assert _knowledge_usage_v2([search, read], task, {})[0]["actual_read_verified"] is False
    read["result"]["session_id"] = "s1"
    read["result"]["version"] = 1
    assert _knowledge_usage_v2([search, read], task, {})[0]["actual_read_verified"] is False
