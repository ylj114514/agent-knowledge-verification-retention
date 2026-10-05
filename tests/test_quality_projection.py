"""Public projection must retain raw results and refuse private label fields."""

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("quality_projection", ROOT / "scripts/publish_quality_projection.py")
PROJECTOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PROJECTOR)


def test_labels_are_rejected_at_any_depth():
    with pytest.raises(ValueError, match="labels"):
        PROJECTOR.validate_public({"cases": [{"capabilities": {"standard_answer": "hidden"}}]})


def make_reports(root):
    for version in ("qa-v1", "qa-v2"):
        directory = root / "artifacts/rag_quality" / version
        directory.mkdir(parents=True)
        for name in ("summary.public.json", "cases.public.json"):
            value = {"experiment_version": "QA-v2-calculation-interface-correction" if version == "qa-v2" else "QA-v1",
                     "limitations": [], "cases": [], "original_marker": version}
            (directory / name).write_text(json.dumps(value), encoding="utf-8")


def test_projection_preserves_original_bytes_and_marks_version(tmp_path):
    make_reports(tmp_path)
    old = (tmp_path / "artifacts/rag_quality/qa-v1/summary.public.json").read_bytes()
    result = PROJECTOR.publish(tmp_path)
    archived = tmp_path / result["records"][0]["old_archived"]
    assert archived.read_bytes() == old
    current = json.loads((tmp_path / "artifacts/rag_quality/qa-v1/summary.public.json").read_text(encoding="utf-8"))
    assert "QA-v2" in current["annotation_review_status"]
    assert result["private_labels_published"] is False
    with pytest.raises(FileExistsError):
        PROJECTOR.publish(tmp_path)


def test_wrong_version_does_not_overwrite_current_report(tmp_path):
    make_reports(tmp_path)
    current = tmp_path / "artifacts/rag_quality/qa-v1/summary.public.json"
    old = current.read_bytes()
    (tmp_path / "artifacts/rag_quality/qa-v2/summary.public.json").write_text('{"experiment_version":"wrong"}', encoding="utf-8")
    with pytest.raises(ValueError, match="version"):
        PROJECTOR.publish(tmp_path)
    assert current.read_bytes() == old


def test_second_revision_adapts_real_qa2_pair_without_score_changes(tmp_path):
    make_reports(tmp_path)
    file = tmp_path / "artifacts/rag_quality/qa-v2/summary.public.json"
    value = json.loads(file.read_text(encoding="utf-8"))
    aggregate = {"status": "completed", "metrics": [{"support_complete": 22, "evidence_denominator": 32}]}
    value["retrieval"] = [aggregate, [{"id": "actual_public_question"}]]
    file.write_text(json.dumps(value), encoding="utf-8")
    PROJECTOR.publish(tmp_path, revision=2)
    current = json.loads((tmp_path / "artifacts/rag_quality/qa-v1/summary.public.json").read_text(encoding="utf-8"))
    assert current["retrieval"] == aggregate
    assert current["public_projection_revision"] == 2
    assert file.read_text(encoding="utf-8") == json.dumps(value)


def test_malformed_retrieval_does_not_enter_page():
    with pytest.raises(ValueError, match="aggregate"):
        PROJECTOR.normalize_retrieval(["pretend", []])
