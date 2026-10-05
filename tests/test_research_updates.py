import pytest

from enterprise_agent.research_updates import _context, run_update_experiments


def test_update_output_existing_is_never_overwritten(tmp_path):
    old = tmp_path / "old-output"
    old.mkdir()
    marker = old / "result.public.json"
    marker.write_text("original", encoding="utf-8")
    with pytest.raises(ValueError):
        run_update_experiments(tmp_path, old)
    assert marker.read_text(encoding="utf-8") == "original"


def test_context_keeps_source_period_and_explicit_cutoff():
    class Catalog:
        def list_documents(self, docs):
            return [{"company": "虚构企业", "report_period": "2023"}]
    context = _context(Catalog(), "old", "2024-03-01")
    assert context["doc_ids"] == ["old"]
    assert context["report_periods"] == ["2023"]
    assert context["available_on"] == "2024-03-01"
