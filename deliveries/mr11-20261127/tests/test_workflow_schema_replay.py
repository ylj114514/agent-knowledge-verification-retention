"""Offline version routing checks, not model or task-effect scores."""
import json
from pathlib import Path

import pytest

from enterprise_agent.workflow_reference_ui import PUBLIC, SCHEMA_PUBLIC, _read_public


def test_new_version_never_falls_back_to_yesterday(tmp_path):
    old = tmp_path / PUBLIC
    old.parent.mkdir(parents=True)
    old.write_text('{"malformed":true}', encoding='utf-8')
    assert _read_public(tmp_path, public=SCHEMA_PUBLIC) is None
    with pytest.raises(ValueError):
        _read_public(tmp_path)


@pytest.mark.parametrize('path', [Path('data/test/answers.json'), Path('../formation.public.json'), Path('runtime/secret.json')])
def test_only_registered_versions_can_be_opened(tmp_path, path):
    with pytest.raises(ValueError, match='Unregistered'):
        _read_public(tmp_path, public=path)


def test_damaged_reviewed_export_does_not_fall_back(tmp_path):
    target = tmp_path / SCHEMA_PUBLIC
    target.parent.mkdir(parents=True)
    target.write_text('{}', encoding='utf-8')
    target.with_name('formation-reviewed.public.json').write_text('not json', encoding='utf-8')
    with pytest.raises(json.JSONDecodeError):
        _read_public(tmp_path, public=SCHEMA_PUBLIC)
