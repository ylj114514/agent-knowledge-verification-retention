import importlib.util
import json
from pathlib import Path

import pytest


def module():
    path = Path(__file__).resolve().parents[1] / 'scripts/run_memory_research_v11_multirule.py'
    spec = importlib.util.spec_from_file_location('mr11_multirule', path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_fixed_twenty_slots_source_equivalence_and_balanced_order():
    m = module()
    windows = {tid: [{'source_id': 'source-1', 'text': 'public fixture', 'extra_evaluator': 'must not travel'}]
               for tid in m.SELECTED}
    slots = m.make_slots(windows)
    assert len(slots) == 20 and len({s['slot_id'] for s in slots}) == 20
    for i in range(0, 20, 2):
        assert slots[i]['messages'][1] == slots[i+1]['messages'][1]
        assert set(json.loads(slots[i]['messages'][1]['content'])) == {'source_windows'}
        assert 'must not travel' not in slots[i]['messages'][1]['content']
        assert slots[i]['group'] != slots[i+10 if i < 10 else i-10]['group']
    assert m.MAX_OUTPUT_TOKENS == 3000
    assert all(p.startswith(m.COMMON) for p in m.systems().values())
    assert all('complete supplied guide' in p for p in m.systems().values())


def test_fixed_sources_no_replacement_by_result():
    m = module()
    assert m.SELECTED == ('t000018', 't000024', 't000061', 't000062', 't000091')
    assert m.LIMITS['model_requests'] == 40
    assert m.LIMITS['tokens'] == 1600000
    assert '20261125' in m.VERSION


def test_dispatch_rejects_unregistered_group():
    m = module()
    with pytest.raises(ValueError):
        m.parse_output('other', '{}')
    with pytest.raises(ValueError):
        m.bind_output('other', {}, [], lambda x: True, 'fixture')


def test_model_authority_cannot_enter_either_schema():
    m = module()
    for group in m.systems():
        with pytest.raises(ValueError):
            m.parse_output(group, '{"published":true}')


def test_extended_runtime_only_changes_explicit_cap_from_upstream():
    import inspect
    from enterprise_agent.paper_methods_runtime import PaperMethodsRuntime
    m = module()
    expected = inspect.getsource(PaperMethodsRuntime.text_request).replace('<= 1200', '<= 3000').replace('bounded by 1200', 'bounded by 3000').strip()
    assert inspect.getsource(m.DailyFormationRuntime.text_request).strip() == expected
    runtime = object.__new__(m.DailyFormationRuntime)
    for value in (0, 3001, True):
        with pytest.raises(ValueError, match='bounded by 3000'):
            runtime.text_request('fixture', 'reflection', [{'role': 'user', 'content': 'fixture'}], task_id='fixture', max_output_tokens=value)
