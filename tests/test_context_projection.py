"""Engineering checks, not benchmark capability scores."""
import copy

from enterprise_agent.context_projection import ObservationProjection


def test_structured_cells_qualifiers_and_positions_preserved():
    original = {"ok": True, "table_id": "x.csv", "doc_id": "x.csv", "caption": "Only final results",
                "headers": ["Period", "Amount (USD)"], "rows": [["not 2024", "15 meters"]],
                "row_ids": [7], "text": "Only final results\nPeriod # Amount (USD)\nnot 2024 # 15 meters",
                "original_position": {"csv_row_lines": [8]}, "source_version": "v1",
                "original_csv_sha256": "a" * 64, "evidence_ids": ["original-r7"], "event_id": 1}
    unchanged = copy.deepcopy(original)
    _, info = ObservationProjection().project("read_table", original)
    supplied = info["supplied_model_content"]
    assert supplied["headers"] == original["headers"] and supplied["rows"] == original["rows"]
    assert supplied["original_position"] == original["original_position"]
    assert supplied["source_version"] == "v1" and supplied["evidence_ids"] == ["original-r7"]
    assert "text" not in supplied and original == unchanged


def test_additional_text_context_not_discarded():
    raw = {"ok": True, "caption": "c", "headers": ["h"], "rows": [["1"]], "row_ids": [1],
           "text": "c\nh\n1\nNote: only provisional values"}
    supplied = ObservationProjection().project("read_table", raw)[1]["supplied_model_content"]
    assert supplied["text"] == raw["text"]


def test_free_text_never_removed_and_repeat_links_to_previous_observation():
    projection = ObservationProjection()
    raw = {"ok": True, "text": "Not applicable before correction", "event_id": 3, "evidence_ids": ["e1"]}
    _, first = projection.project("read_evidence", raw)
    _, second = projection.project("read_evidence", {**raw, "event_id": 4})
    assert first["supplied_model_content"]["text"] == raw["text"]
    assert second["identical_repeat"] and second["supplied_model_content"]["identical_to_observation"] == 1
    _, changed = projection.project("read_evidence", {**raw, "text": "Applicable", "event_id": 5})
    assert not changed["identical_repeat"]


def test_source_changes_and_knowledge_provisions_not_deduplicated():
    projection = ObservationProjection()
    raw = {"ok": True, "text": "same text", "source_version": "v1"}
    projection.project("read_evidence", raw)
    assert not projection.project("read_evidence", {**raw, "source_version": "v2"})[1]["identical_repeat"]
    projection.project("search_knowledge", raw)
    assert not projection.project("search_knowledge", raw)[1]["identical_repeat"]


def test_v2_source_dictionary_and_evidence_encoding_reconstruct_exactly():
    projection = ObservationProjection("compact_v2")
    raw = {"ok": True, "table_id": "x.csv", "source_version": "fixed", "original_csv_sha256": "a" * 64,
           "headers": ["unit"], "caption": "original", "row_ids": [1], "rows": [["not 15 meters"]],
           "evidence_ids": ["tabfact:x.csv:aaaaaaaaaaaaaaaa:r0", "tabfact:x.csv:aaaaaaaaaaaaaaaa:r1"]}
    first = projection.project("read_table", raw)[1]["supplied_model_content"]
    changed = {**raw, "row_ids": [2], "rows": [["only 18 meters"]],
               "evidence_ids": ["tabfact:x.csv:aaaaaaaaaaaaaaaa:r2"]}
    second = projection.project("read_evidence", changed)[1]["supplied_model_content"]
    restored = copy.deepcopy(second)
    for field in restored.pop("source_ref")["metadata_keys"]:
        restored[field] = first[field]
    refs = restored.pop("evidence_ref")
    restored["evidence_ids"] = [refs["prefix"] + str(i) for i in refs["row_ids"]]
    restored.pop("observation_ref")
    assert restored == changed
    assert second["rows"] == [["only 18 meters"]]


def test_v2_does_not_reference_metadata_missing_from_first_observation():
    projection = ObservationProjection("compact_v2")
    source = {"table_id": "x.csv", "source_version": "fixed", "original_csv_sha256": "a" * 64}
    projection.project("table_operation", {**source, "result": "1"})
    raw = {**source, "headers": ["Amount (USD)"], "rows": [["15"]], "row_ids": [1]}
    projection.project("read_table", raw)
    last = projection.project("read_evidence", {**raw, "rows": [["18"]], "row_ids": [2]})[1]["supplied_model_content"]
    assert last["headers"] == ["Amount (USD)"]
    assert "headers" not in last["source_ref"]["metadata_keys"]
