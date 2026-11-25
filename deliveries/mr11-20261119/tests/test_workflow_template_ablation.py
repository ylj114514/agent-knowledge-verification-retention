"""Offline engineering checks, not public benchmark ability scores."""
import importlib.util
from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def module():
    path = Path(__file__).resolve().parents[1] / "scripts/run_memory_research_v11_template_ablation.py"
    spec = importlib.util.spec_from_file_location("mr11_template_ablation", path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def test_only_concrete_example_is_removed(module):
    groups = module.systems()
    a = module.SYSTEM.index("Required shape:")
    b = module.SYSTEM.index("Keep the JSON concise", a)
    assert groups["WITH_EXAMPLE"] == module.SYSTEM
    assert groups["NO_EXAMPLE"] == module.SYSTEM[:a] + module.SYSTEM[b:]
    assert 'MUST each be arrays of plain JSON' in groups["NO_EXAMPLE"]
    assert 'condition uses the same structure, or null if no explicit condition exists.' in groups["NO_EXAMPLE"]
    assert 'Keep the JSON concise, within 1200 output tokens.' in groups["NO_EXAMPLE"]


def test_baseline_is_exactly_original_v3(module):
    path = Path(__file__).resolve().parents[1] / "scripts/run_memory_research_v11_formation_format.py"
    spec = importlib.util.spec_from_file_location("mr11_template_original", path)
    old = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(old)
    assert module.systems()["WITH_EXAMPLE"] == old.SYSTEM


def test_balanced_complete_pairs_with_identical_evidence(module):
    windows = {tid: [{"source_id": "fixture-source", "text": "Engineering source fixture"}]
               for tid in module.SELECTED}
    slots = module.make_slots(windows)
    assert len(slots) == 8 and len({row["slot_id"] for row in slots}) == 8
    for repeat in (1, 2):
        for tid in module.SELECTED:
            pair = [s for s in slots if s["repeat"] == repeat and s["source_id"] == tid]
            assert len(pair) == 2 and {s["group"] for s in pair} == set(module.systems())
            assert pair[0]["messages"][1] == pair[1]["messages"][1]
            assert set(__import__("json").loads(pair[0]["messages"][1]["content"])) == {"source_windows"}
    assert [s["group"] for s in slots[::2]].count("WITH_EXAMPLE") == 2
    assert module.LIMITS["model_requests"] >= len(slots) * 2


def test_all_paths_are_new_and_past_outputs_untouched(module, tmp_path):
    instance = module.Formation(tmp_path)
    for path in (instance.out, instance.runtime, instance.inputs, instance.archive, instance.ledger, instance.auth):
        assert module.VERSION in str(path)
        assert '20261118-formation' not in str(path)
    assert not list(tmp_path.iterdir())


def test_cannot_prepare_over_existing_frozen_inputs(module, tmp_path):
    instance = module.Formation(tmp_path)
    instance.inputs.parent.mkdir(parents=True)
    instance.inputs.write_text('[]',encoding='utf-8')
    with pytest.raises(FileExistsError):
        module.write_new(instance.inputs, [])


def test_closed_window_stops_before_transport(module, monkeypatch):
    runtime = object.__new__(module.DailyFormationRuntime)
    runtime.transport = None
    monkeypatch.setattr(module, "window_timeout", lambda _: 0.)
    def forbidden(*args, **kwargs):
        raise AssertionError("No network transport permitted")
    monkeypatch.setattr(module.PaperMethodsRuntime, "_send_text", forbidden)
    with pytest.raises(module.DailyWindowClosed):
        runtime._send_text({}, 45, "fixture-only")


def test_transport_timeout_rechecked_after_preparation(module, monkeypatch):
    runtime = object.__new__(module.DailyFormationRuntime)
    runtime.transport = None
    monkeypatch.setattr(module, "window_timeout", lambda _: 2.)
    monkeypatch.setattr(module.PaperMethodsRuntime, "_send_text", lambda self,p,t,s: {"timeout": t})
    assert runtime._send_text({},45,"fixture-only")["timeout"] == 2.


def test_denied_send_is_not_counted_as_actual_request(module, monkeypatch):
    runtime = object.__new__(module.DailyFormationRuntime)
    monkeypatch.setattr(module.PaperMethodsRuntime, "_complete", lambda self,result,*args,**kwargs: result)
    result = runtime._complete({"actual_model_requests":1},None,started=0,status="request_failed",
                               error_type="DailyWindowClosed")
    assert result["actual_model_requests"] == 0
