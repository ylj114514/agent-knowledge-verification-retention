"""Controlled engineering fixtures validate tool contracts, never benchmark ability."""

import hashlib
import json

import pytest

from enterprise_agent.audit import AuditStore
from enterprise_agent.benchmark_tools import BenchmarkToolService, validate_benchmark_report
from enterprise_agent.report import ReportValidationError


class TableCatalog:
    def table(self, table_id):
        assert table_id == "controlled.csv"
        return {
            "table_id": table_id, "caption": "Explicit engineering fixture",
            "headers": ["Team", "Year", "Wins"],
            "rows": [["A", "2005", "2"], ["B", "2006", "5"],
                     ["A", "2010", "3"], ["C", "2011", "7"],
                     ["D", "2007", "3.5"], ["E", "2008", "4*"]],
            "source_version": "controlled-v1",
            "source_url": "https://example.invalid/engineering-only.csv",
            "original_csv_sha256": hashlib.sha256(b"controlled table source").hexdigest(),
        }


@pytest.fixture
def make_service(tmp_path):
    def make(version="v2"):
        audit = AuditStore(tmp_path / f"audit-{version}.sqlite3")
        run = audit.start_run("Tool engineering check", ["controlled.csv"], mode="contract_test")
        return BenchmarkToolService(TableCatalog(), "controlled.csv", audit, **run,
                                    tool_contract=version)
    return make


def operation(service, **args):
    return service.dispatch("table_operation", args)


def test_v1_default_preserves_unbounded_schema_and_legacy_evidence(make_service):
    old = make_service("v1")
    default = BenchmarkToolService(TableCatalog(), "controlled.csv", old.store,
                                   old.task_id, old.session_id)
    assert default.tool_contract == "v1"
    schema = next(tool for tool in old.as_langchain_tools() if tool.name == "table_operation")
    default_schema = next(tool for tool in default.as_langchain_tools()
                          if tool.name == "table_operation")
    assert schema.args_schema.model_json_schema() == default_schema.args_schema.model_json_schema()
    properties = schema.args
    assert properties["operation"]["type"] == "string"
    assert "enum" not in properties["operation"] and "filter_groups" not in properties
    compared = operation(old, operation="compare", column="Wins", compare_row_ids=[1, 2])
    assert compared["ok"] and compared["result"]["difference"] == "-3"
    assert compared["evidence_ids"] == [old._eid(i) for i in range(1, 7)]
    assert "tool_contract" not in compared and "dependency_row_ids" not in compared
    invalid = operation(old, operation="compare_row_ids", column="Wins")
    assert set(invalid["error"]) == {"code", "message"}


def test_v2_compare_only_records_actual_two_rows_and_headers(make_service):
    service = make_service()
    result = operation(service, operation="compare", column="Wins", compare_row_ids=[1, 2])
    assert result["ok"] and result["result"]["difference"] == "-3"
    assert result["dependency_row_ids"] == [1, 2]
    assert result["selected_row_ids"] == list(range(1, 7))
    assert result["evidence_ids"] == [service._eid(i) for i in [0, 1, 2]]
    assert service._eid(3) not in service.evidence
    report = validate_benchmark_report(json.dumps({
        "prediction": "entailed", "evidence_ids": [service._eid(1), service._eid(2)],
        "explanation": "Arithmetic fixture, not benchmark evidence.",
        "calculation_ids": [result["calculation_id"]],
    }), service)
    assert report["calculation_records"][result["calculation_id"]]["dependency_row_ids"] == [1, 2]
    with pytest.raises(ReportValidationError):
        validate_benchmark_report(json.dumps({
            "prediction": "entailed", "evidence_ids": [service._eid(3)],
            "explanation": "This row was not read.",
        }), service)


def test_v2_unknown_operation_returns_recovery_without_execution(make_service):
    service = make_service()
    result = operation(service, operation="compare_row_ids", column="Wins", compare_row_ids=[1, 2])
    assert result["ok"] is False
    assert result["error"]["allowed_operations"] == ["count", "filter", "sum", "min", "max", "compare"]
    assert "not an operation" in result["error"]["recovery_rules"]["compare"]
    assert service.calculations == {} and service.evidence == {}


def test_v2_ambiguous_numeric_cells_are_refused(make_service):
    service = make_service()
    result = operation(service, operation="sum", column="Wins", row_ids=[1, 6])
    assert not result["ok"] and "unambiguous" in result["error"]["message"]
    assert service.calculations == {} and service.evidence == {}


def test_tool_contract_rejects_unknown_version(make_service):
    with pytest.raises(ValueError, match="tool_contract"):
        make_service("future")


def predicate(column, operator, value):
    return {"column": column, "operator": operator, "value": value}


def test_v2_schema_lists_only_named_operations_and_describes_boolean_rules(make_service):
    tool = next(tool for tool in make_service().as_langchain_tools()
                if tool.name == "table_operation")
    assert tool.args["operation"]["enum"] == ["count", "filter", "sum", "min", "max", "compare"]
    assert "filter_groups" in tool.args and "filters" in tool.args
    assert "ALL AND" in tool.description and "OR between" in tool.description
    assert "never an operation name" in tool.description and "zero-based" in tool.description
    with pytest.raises(ValueError):
        tool.invoke({"operation": "compare_row_ids", "compare_row_ids": [1, 2]})


def test_filters_are_conjunctions_and_or_groups_are_explicit(make_service):
    service = make_service()
    impossible = operation(service, operation="filter", filters=[
        predicate("Year", "eq", "2005"), predicate("Year", "eq", "2010")])
    assert impossible["ok"] and impossible["selected_row_ids"] == []
    assert impossible["filter_logic"] == "AND"
    disjunction = operation(service, operation="filter", filter_groups=[
        [predicate("Team", "eq", "A"), predicate("Year", "eq", "2005")],
        [predicate("Team", "eq", "A"), predicate("Year", "eq", "2010")]])
    assert disjunction["ok"] and disjunction["selected_row_ids"] == [1, 3]
    assert disjunction["filter_logic"] == "OR_OF_AND"
    assert len(disjunction["filter_groups"]) == 2
    assert disjunction["filter_groups"][0][1]["header"] == "Year"
    assert disjunction["result"]["rows"] == [["A", "2005", "2"], ["A", "2010", "3"]]


def test_or_groups_keep_source_order_and_do_not_double_count(make_service):
    service = make_service()
    result = operation(service, operation="count", row_ids=[3, 2, 1], filter_groups=[
        [predicate("Team", "eq", "A")], [predicate("Year", "eq", "2005")]])
    assert result["ok"] and result["result"] == "2"
    assert result["selected_row_ids"] == [3, 1]


def test_numeric_interval_requires_two_range_predicates_not_repeated_equalities(make_service):
    result = operation(make_service(), operation="filter", filters=[
        predicate("Year", "ge", "2005"), predicate("Year", "le", "2010")])
    assert result["ok"] and result["selected_row_ids"] == [1, 2, 3, 5, 6]


@pytest.mark.parametrize("args", [
    {"filters": [], "filter_groups": [[predicate("Team", "eq", "A")]]},
    {"filter_groups": []}, {"filter_groups": [[]]},
    {"filter_groups": "A"}, {"filter_groups": [{"Team": "A"}]},
    {"filter_groups": [[predicate("Team", "exec", "A")]]},
    {"filter_groups": [[predicate("Year", "ge", "2005")]] * 11},
])
def test_ambiguous_or_unbounded_filter_groups_are_rejected(make_service, args):
    service = make_service()
    result = operation(service, operation="filter", **args)
    assert not result["ok"] and result["error"]["code"] == "invalid_tool_input"
    assert service.calculations == {} and service.evidence == {}


@pytest.mark.parametrize("groups", [None, [], [[predicate("Team", "eq", "A")]]])
def test_v1_rejects_new_parameter_even_when_null(make_service, groups):
    old = make_service("v1")
    result = operation(old, operation="count", filter_groups=groups)
    assert not result["ok"] and "v1" in result["error"]["message"]


def test_v1_calculation_identity_and_result_shape_are_unchanged(make_service):
    old = make_service("v1")
    result = operation(old, operation="count", row_ids=[1, 3])
    expected_input = {
        "source": old.table["original_csv_sha256"], "operation": "count",
        "column": None, "selected": [1, 3], "filters": [], "compare_row_ids": None,
    }
    expected = "tablecalc_" + hashlib.sha256(json.dumps(
        expected_input, sort_keys=True).encode()).hexdigest()[:24]
    assert result["calculation_id"] == expected
    assert set(result) == {"ok", "table_id", "source_version", "source_hash_verified",
                          "original_csv_sha256", "row_count", "operation", "column",
                          "header_binding", "filter_predicates", "candidate_row_ids",
                          "selected_row_ids", "result", "evidence_ids", "calculation_id", "event_id"}


def test_v2_operation_records_full_audit_not_a_compact_model_projection(make_service):
    service = make_service()
    result = operation(service, operation="filter", filters=[predicate("Team", "eq", "A")])
    observed = service.observations[-1]
    assert observed["result"] == result
    assert observed["arguments"]["filters"][0]["value"] == "A"
    assert observed["result"]["candidate_row_ids"] == list(range(1, 7))
    assert observed["result"]["original_csv_sha256"] == service.table["original_csv_sha256"]
