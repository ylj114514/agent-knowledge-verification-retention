from decimal import Decimal

import pytest

from enterprise_agent.audit import AuditStore
from enterprise_agent.tools import ToolService, convert_amount, deterministic_calculate

pytest_plugins = ["test_catalog"]


def test_amounts_and_financial_formulas():
    assert convert_amount("14583311", "千元", "亿元") == "145.83311"
    assert deterministic_calculate("percentage", ["120", "1000"], "万元")["result"] == "12"
    assert deterministic_calculate("growth_rate", ["110", "100"])["result"] == "10"
    assert Decimal(deterministic_calculate("divide", ["1", "3"])["result"]) > Decimal("0.333")


def test_requested_rounding_is_deterministic_and_traceable():
    result = deterministic_calculate("percentage", ["14583311", "372037280"], "千元", 2)
    assert result["result"] == "3.92"
    assert result["unrounded_result"].startswith("3.919852")
    assert result["decimal_places"] == 2
    assert deterministic_calculate("divide", ["1.005", "1"], "数值", 2)["result"] == "1.01"
    for value in [True, -1, 100000, "2"]:
        with pytest.raises(ValueError):
            deterministic_calculate("divide", ["1", "3"], decimal_places=value)


@pytest.mark.parametrize("value", ["NaN", "Infinity", "1e999999", "1e-999999", "__import__('os')", "1,000", True])
def test_hostile_inputs_never_execute(value):
    with pytest.raises(ValueError):
        convert_amount(value, "万元", "元")


def test_calculator_rejects_zero_unsupported_ops_and_units():
    for args in [("divide", ["1", "0"]), ("exec", ["1", "2"]),
                 ("growth_rate", ["1", "-2"]), ("subtract", ["1", "2", "3"])]:
        with pytest.raises(ValueError):
            deterministic_calculate(*args)
    with pytest.raises(ValueError):
        convert_amount("1", "美元", "元")


def test_selected_materials_and_read_evidence_are_enforced(corpus, tmp_path):
    store = AuditStore(tmp_path / "audit.sqlite3")
    run = store.start_run("test", ["a"], mode="tool_demo")
    service = ToolService(corpus, ["a"], store, **run)
    assert not service.dispatch("read_document_fragment", {"doc_id": "other", "pdf_page": 1})["ok"]
    assert not service.dispatch("calculate", {"operation": "add", "operands": ["1", "2"],
                                              "evidence_ids": ["invented"]})["ok"]
    evidence = service.dispatch("read_document_fragment", {"doc_id": "a", "pdf_page": 1})
    result = service.dispatch("convert_unit", {"value": "120", "from_unit": "万元", "to_unit": "亿元",
                                              "evidence_ids": [evidence["evidence_id"]]})
    assert result["result"] == "0.012"
    assert result["calculation_id"] in service.calculations
    assert len([event for event in store.events(run["task_id"]) if event["event_type"] == "tool"]) == 4
