"""Controlled tables/models test engineering contracts, never benchmark scores."""

import hashlib
import json
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

from enterprise_agent.agent import run_agent
from enterprise_agent.audit import AuditStore
from enterprise_agent.benchmark_tools import BenchmarkToolService, validate_benchmark_report
from enterprise_agent.config import ModelConfig
from enterprise_agent.report import ReportValidationError


class FixtureCatalog:
    def table(self, table_id):
        if table_id != "fixture.csv":
            raise ValueError("Unknown table")
        return {"table_id": table_id, "caption": "Controlled engineering table",
                "headers": ["Team", "Wins"], "rows": [["A", "2"], ["B", "5"], ["A", "3"]],
                "source_version": "fixture-v1", "source_url": "https://example.invalid/fixture.csv",
                "original_csv_sha256": hashlib.sha256(b"controlled fixture").hexdigest()}


@pytest.fixture
def service(tmp_path):
    audit = AuditStore(tmp_path / "audit.sqlite3")
    run = audit.start_run("engineering check", ["fixture.csv"], mode="contract_test")
    return BenchmarkToolService(FixtureCatalog(), "fixture.csv", audit, **run)


def test_original_rows_keep_headers_positions_and_source_version(service):
    result = service.dispatch("read_table", {"table_id": "fixture.csv", "max_rows": 2})
    assert result["ok"] is True
    assert result["headers"] == ["Team", "Wins"]
    assert result["row_ids"] == [1, 2] and result["next_start_row"] == 3
    assert result["has_more"] is True and result["source_version"] == "fixture-v1"
    assert result["original_position"]["csv_row_lines"] == [2, 3]
    assert "company" not in result and "report_period" not in result
    last = service.dispatch("read_table", {"table_id": "fixture.csv", "start_row": 3})
    assert last["rows"] == [["A", "3"]] and last["has_more"] is False


def test_search_navigation_is_not_read_evidence_until_explicit_read(service):
    result = service.dispatch("search_evidence", {"query": "team B wins", "top_k": 2})
    assert result["ok"] and result["ranking_is_not_truth"]
    assert service.evidence == {}
    eid = result["results"][0]["evidence_id"]
    read = service.dispatch("read_evidence", {"evidence_id": eid})
    assert read["ok"] and eid in service.evidence
    assert read["headers"] == ["Team", "Wins"]


def test_named_operations_bind_original_headers_rows_and_filters(service):
    result = service.dispatch("table_operation", {"operation": "sum", "column": "Wins",
                                                 "filters": [{"column": "Team", "operator": "eq", "value": "A"}]})
    assert result["ok"] and result["result"] == "5"
    assert result["header_binding"] == {"column_index": 1, "header": "Wins"}
    assert result["selected_row_ids"] == [1, 3]
    assert result["filter_predicates"][0]["header"] == "Team"
    count = service.dispatch("table_operation", {"operation": "count"})
    assert count["result"] == "3" and count["candidate_row_ids"] == [1, 2, 3]
    compare = service.dispatch("table_operation", {"operation": "compare", "column": 1,
                                                   "compare_row_ids": [1, 2]})
    assert compare["result"]["relation"] == "lt" and compare["result"]["difference"] == "-3"


@pytest.mark.parametrize("name,args", [
    ("read_table", {"table_id": "other.csv"}),
    ("read_table", {"table_id": "fixture.csv", "max_rows": 1000}),
    ("table_operation", {"operation": "exec", "column": "Wins"}),
    ("table_operation", {"operation": "sum", "column": "Wins", "row_ids": [1, 1]}),
    ("table_operation", {"operation": "sum", "column": "Team"}),
    ("table_operation", {"operation": "count", "filters": {}}),
    ("read_evidence", {"evidence_id": "tabfact:other.csv:abc:r1"}),
    ("search_evidence", {"query": "A", "label": 1}),
])
def test_invalid_or_label_arguments_are_observable_refusals(service, name, args):
    result = service.dispatch(name, args)
    assert result["ok"] is False
    assert result["error"]["code"] == "invalid_tool_input"


def test_report_provenance_validation_does_not_claim_semantic_correctness(service):
    read = service.dispatch("read_table", {"table_id": "fixture.csv"})
    report = validate_benchmark_report(json.dumps({"prediction": "entailed",
        "evidence_ids": [read["evidence_ids"][0]], "explanation": "Engineering fixture only."}), service)
    assert "evaluator-only" in report["grounding_boundary"]
    with pytest.raises(ReportValidationError):
        validate_benchmark_report(json.dumps({"prediction": "entailed", "evidence_ids": ["invented"],
                                             "explanation": "Not sourced."}), service)


class ContractModel:
    def __init__(self, responses):
        self.responses, self.seen_messages = iter(responses), []

    def bind_tools(self, tools, **kwargs):
        self.bound_tools = tools
        return self

    def invoke(self, messages, **kwargs):
        self.seen_messages.append(list(messages))
        return next(self.responses)


def tool_call(name, args):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": "c1", "type": "tool_call"}])


@pytest.fixture
def benchmark_root(tmp_path, monkeypatch):
    import enterprise_agent.public_benchmark_data

    class Catalog(FixtureCatalog):
        def __init__(self, root, version):
            self.root = Path(root).resolve()

    monkeypatch.setattr(enterprise_agent.public_benchmark_data, "PublicBenchmarkCatalog", Catalog)
    # The reused Store still opens the historical catalog during construction;
    # an empty catalog is sufficient here, without fabricated financial records.
    (tmp_path / "data" / "corpus").mkdir(parents=True)
    (tmp_path / "data" / "corpus" / "catalog.json").write_text("[]", encoding="utf-8")
    (tmp_path / "prompts").mkdir()
    for name in ["system_public_verification.txt", "system_public_knowledge_addendum.txt"]:
        source = Path(__file__).resolve().parents[1] / "prompts" / name
        (tmp_path / "prompts" / name).write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    return tmp_path


def public_options(root, **extra):
    return {"runtime_dir": str(root / "isolated"), "prompt_profile": "public_benchmark_v1",
            "benchmark_version": "fixture", "benchmark_task": {"sample_id": "fixture-1", "table_id": "fixture.csv",
                "statement": "A has two wins.", "split": "dev", "official_split": "val", "language": "en"}, **extra}


def test_public_profile_reuses_bounded_graph_without_financial_claim_fields(benchmark_root):
    table = FixtureCatalog().table("fixture.csv")
    eid = f"tabfact:fixture.csv:{table['original_csv_sha256'][:16]}:r1"
    model = ContractModel([tool_call("read_table", {"table_id": "fixture.csv"}),
        AIMessage(content=json.dumps({"prediction": "entailed", "evidence_ids": [eid], "explanation": "Row one says A, 2."}))])
    result = run_agent("A has two wins.", ["fixture.csv"], ModelConfig(max_model_calls=5),
                       root=benchmark_root, model=model, variant="V", experiment_options=public_options(benchmark_root))
    assert result["status"] == "completed" and result["mode"] == "contract_test"
    assert result["model_calls"] == 2 and result["tool_calls"] == 1
    assert result["report"]["prediction"] == "entailed"
    task_payload = json.loads(model.seen_messages[0][1].content)
    assert "claims" not in task_payload and "company" not in str(task_payload)


def test_public_profile_rejects_evaluator_labels_before_model(benchmark_root):
    options = public_options(benchmark_root)
    options["benchmark_task"]["label"] = 1
    model = ContractModel([])
    result = run_agent("fixture", ["fixture.csv"], ModelConfig(), root=benchmark_root,
                       model=model, variant="V", experiment_options=options)
    assert result["status"] == "invalid_task" and result["model_calls"] == 0


def test_public_profile_preserves_insufficiency_instead_of_preset_answer(benchmark_root):
    model = ContractModel([tool_call("read_table", {"table_id": "fixture.csv"}),
        AIMessage(content=json.dumps({"prediction": "insufficient_evidence", "evidence_ids": [],
                                     "explanation": "This table lacks the requested detail."}))])
    result = run_agent("unknown fixture fact", ["fixture.csv"], ModelConfig(), root=benchmark_root,
                       model=model, variant="V", experiment_options=public_options(benchmark_root))
    assert result["status"] == "completed" and result["report"]["prediction"] == "insufficient_evidence"


def test_public_k_autonomous_no_query_is_not_empty_search(benchmark_root):
    model = ContractModel([tool_call("read_table", {"table_id": "fixture.csv"}),
        AIMessage(content=json.dumps({"prediction": "insufficient_evidence", "evidence_ids": [],
                                     "explanation": "Controlled no-query contract."}))])
    result = run_agent("fixture", ["fixture.csv"], ModelConfig(), root=benchmark_root,
                       model=model, variant="K", experiment_options=public_options(benchmark_root))
    assert result["status"] == "completed"
    assert result["knowledge"]["outcome"] == "not_queried"


def test_public_k_program_prefetch_is_auxiliary_and_records_actual_mode(benchmark_root):
    model = ContractModel([tool_call("read_table", {"table_id": "fixture.csv"}),
        AIMessage(content=json.dumps({"prediction": "insufficient_evidence", "evidence_ids": [],
                                     "explanation": "Controlled empty-store contract."}))])
    result = run_agent("fixture", ["fixture.csv"], ModelConfig(), root=benchmark_root,
                       model=model, variant="K", experiment_options=public_options(
                           benchmark_root, knowledge_mode="program_prefetch"))
    assert result["status"] == "completed"
    first_input = model.seen_messages[0]
    assert len(first_input) == 3 and first_input[2].type == "human"
    auxiliary = json.loads(first_input[2].content)
    assert auxiliary["calling_mode"] == "program_prefetch"
    assert auxiliary["auxiliary_knowledge"] == []
    assert result["knowledge"]["outcome"] == "no_applicable_after_query"
    audit = AuditStore(benchmark_root / "isolated" / "audit.sqlite3")
    events = audit.events(result["task_id"])
    assert any(row["event_type"] == "knowledge_provision" for row in events)


def test_public_prefetch_budget_denial_logs_query_without_fake_provision(benchmark_root):
    model = ContractModel([])
    result = run_agent("fixture", ["fixture.csv"], ModelConfig(), root=benchmark_root,
                       model=model, variant="K", experiment_options=public_options(
                           benchmark_root, knowledge_mode="program_prefetch", max_total_tokens=128))
    assert result["status"] == "budget_exhausted" and result["model_calls"] == 0
    events = AuditStore(benchmark_root / "isolated" / "audit.sqlite3").events(result["task_id"])
    assert any(row["event_type"] == "knowledge_query" for row in events)
    assert not any(row["event_type"] == "knowledge_provision" for row in events)


def test_public_autonomous_query_denied_next_request_is_not_provided(benchmark_root):
    model = ContractModel([tool_call("search_knowledge", {"query": "table verification headers"})])
    result = run_agent("fixture", ["fixture.csv"], ModelConfig(max_model_calls=1), root=benchmark_root,
                       model=model, variant="K", experiment_options=public_options(benchmark_root))
    assert result["status"] == "budget_exhausted" and result["model_calls"] == 1
    events = AuditStore(benchmark_root / "isolated" / "audit.sqlite3").events(result["task_id"])
    assert any(row["event_type"] == "knowledge_query" for row in events)
    assert not any(row["event_type"] == "knowledge_provision" for row in events)


def test_public_autonomous_query_content_reaches_next_model_request(benchmark_root):
    model = ContractModel([tool_call("search_knowledge", {"query": "table verification headers"}),
        tool_call("read_table", {"table_id": "fixture.csv"}),
        AIMessage(content=json.dumps({"prediction": "insufficient_evidence", "evidence_ids": [],
                                     "explanation": "Controlled search contract."}))])
    result = run_agent("fixture", ["fixture.csv"], ModelConfig(max_model_calls=5), root=benchmark_root,
                       model=model, variant="K", experiment_options=public_options(benchmark_root))
    assert result["status"] == "completed"
    delivered = json.loads(model.seen_messages[1][-1].content)
    assert delivered["calling_mode"] == "autonomous" and "auxiliary_knowledge" in delivered
    assert model.seen_messages[1][-1].type == "tool"


def test_public_k_default_knowledge_db_stays_inside_isolated_runtime(benchmark_root):
    model = ContractModel([tool_call("read_table", {"table_id": "fixture.csv"}),
        AIMessage(content=json.dumps({"prediction": "insufficient_evidence", "evidence_ids": [],
                                     "explanation": "Controlled isolation contract."}))])
    result = run_agent("fixture", ["fixture.csv"], ModelConfig(), root=benchmark_root,
                       model=model, variant="K", experiment_options=public_options(benchmark_root))
    assert result["status"] == "completed"
    assert (benchmark_root / "isolated" / "knowledge.sqlite3").is_file()
    assert not (benchmark_root / "runtime" / "knowledge.sqlite3").exists()


def test_public_profile_freezes_retrieval_top_k_and_records_requested_value(benchmark_root):
    model = ContractModel([tool_call("search_evidence", {"query": "Wins", "top_k": 1}),
        tool_call("read_table", {"table_id": "fixture.csv"}),
        AIMessage(content=json.dumps({"prediction": "insufficient_evidence", "evidence_ids": [],
                                     "explanation": "Controlled fixed-config contract."}))])
    result = run_agent("fixture", ["fixture.csv"], ModelConfig(), root=benchmark_root,
                       model=model, variant="V", experiment_options=public_options(benchmark_root))
    assert result["status"] == "completed"
    searched = json.loads(model.seen_messages[1][-1].content)
    assert searched["requested_top_k"] == 1 and searched["effective_top_k"] == 5
    assert searched["retrieval_configuration"]["top_k"] == 5
    assert len(searched["results"]) == 3
