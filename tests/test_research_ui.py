import json

import pytest

from enterprise_agent.research_ui import PUBLIC_FILES, read_research_public


def test_public_artifacts_allowlist_excludes_gold(tmp_path):
    assert all('evaluation-only' not in p for p in PUBLIC_FILES.values())
    with pytest.raises(ValueError):
        read_research_public(tmp_path, 'labels.evaluation-only.json')
    with pytest.raises(ValueError):
        read_research_public(tmp_path, '../runtime/knowledge.sqlite3')
    assert read_research_public(tmp_path, 'comparison') is None


def test_saved_public_report_is_shown_as_actual_not_fallback(tmp_path):
    out = tmp_path / 'artifacts/research_next/rn-v1/experiment-live-v1'
    out.mkdir(parents=True)
    (out / 'summary.public.json').write_text(json.dumps({'pairs': [], 'not_run': 2}), encoding='utf-8')
    assert read_research_public(tmp_path, 'comparison')['not_run'] == 2


def test_malformed_report_is_not_a_fabricated_result(tmp_path):
    out = tmp_path / 'artifacts/research_next/rn-v1/corpus'
    out.mkdir(parents=True)
    (out / 'facts.public.json').write_text('[]', encoding='utf-8')
    with pytest.raises(ValueError):
        read_research_public(tmp_path, 'facts')
