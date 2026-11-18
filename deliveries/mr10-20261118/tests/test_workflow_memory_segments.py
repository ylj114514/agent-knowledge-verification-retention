"""Original-source and byte-budget contracts, with no reader/model execution."""

import copy
import json

import pytest

from enterprise_agent.workflow_memory_segments import (
    MAX_USER_BYTES,
    SegmentRetrieval,
    render_json,
    segment_ranges,
    tokens,
    validate_packet,
)


def _trajectory(identifier="t1", text="alpha original text", *, url="https://example.test"):
    return {"trajectory_id": identifier, "states": [
        {"state_index": 0, "url": url, "action": None, "accessibility_tree": text},
    ]}


def _index(trajectories, **kwargs):
    allowed = [trajectory["trajectory_id"] for trajectory in trajectories]
    hashes = {identifier: "a" * 64 for identifier in allowed}
    return SegmentRetrieval(trajectories, allowed_trajectory_ids=allowed, source_hashes=hashes, **kwargs)


@pytest.mark.parametrize("text", ["", "x" * 12000, "一😀\n" * 2000, "\n" * 12000],
                         ids=["empty", "unbroken", "unicode_lines", "empty_lines"])
def test_segment_ranges_cover_exact_source_and_always_advance(text):
    ranges = segment_ranges(text)
    assert ranges[0][0] == 0 and ranges[-1][1] == len(text)
    assert all(0 <= start <= end <= len(text) and end - start <= 1600 for start, end in ranges)
    assert all(left[0] < right[0] <= left[1] for left, right in zip(ranges, ranges[1:]))
    assert len(ranges) <= max(1, len(text))


def test_segments_prefer_line_boundaries_and_approximately_200_characters_overlap():
    text = ("x" * 99 + "\n") * 60
    ranges = segment_ranges(text)
    assert all(end == len(text) or text[end - 1] == "\n" for _, end in ranges)
    assert all(start == 0 or text[start - 1] == "\n" for start, _ in ranges)
    assert all(100 <= left[1] - right[0] <= 300 for left, right in zip(ranges, ranges[1:]))


def test_tail_after_old_prefix_limit_is_retrievable_as_exact_original_slice():
    text = "irrelevant prefix\n" * 700 + "TAILNEEDLE original late evidence\n"
    trajectories = [_trajectory(text=text)]
    packet = _index(trajectories).pack("TAILNEEDLE")
    evidence = json.loads(packet["body"])["evidence"]
    assert evidence
    fragment = next(fragment for block in evidence for fragment in block["fragments"]
                    if "TAILNEEDLE" in fragment["text"])
    assert fragment["char_start"] > 6000
    assert fragment["text"] == text[fragment["char_start"]:fragment["char_end"]]
    assert packet["retrieval_counts"]["positive_fragments"] > 0
    checked = validate_packet(packet["body"], trajectories,
                              allowed_trajectory_ids={"t1"}, source_hashes={"t1": "a" * 64})
    assert checked["fragments"] == packet["fragments"]


def test_multibyte_packet_budget_includes_question_metadata_and_full_state_context():
    trajectories = [_trajectory(text="needle 汉字😀\n" * 1800)]
    question = "needle " + "问题😀" * 60
    packet = _index(trajectories).pack(question, max_bytes=5000)
    assert packet["packet_bytes"] == len(packet["body"].encode("utf-8")) <= 5000
    assert packet["packet_bytes"] > len(packet["body"])
    assert packet["retrieval_counts"]["overflow_fragments"] > 0
    data = json.loads(packet["body"])
    assert data["question"] == question
    assert data["evidence"]
    assert data["evidence"][0]["url"] == trajectories[0]["states"][0]["url"]
    validate_packet(packet["body"], trajectories, allowed_trajectory_ids={"t1"},
                    source_hashes={"t1": "a" * 64}, max_bytes=5000)
    with pytest.raises(ValueError, match="question JSON"):
        _index(trajectories).pack("界" * MAX_USER_BYTES)
    with pytest.raises(ValueError):
        _index(trajectories).pack("needle", max_bytes=MAX_USER_BYTES + 1)


def test_oversized_context_is_not_silently_truncated_to_fit():
    trajectory = _trajectory(text="needle", url="https://example.test/" + "长" * 9000)
    packet = _index([trajectory]).pack("needle")
    assert json.loads(packet["body"])["evidence"] == []
    assert packet["retrieval_counts"]["overflow_fragments"] == 1


def test_allowlist_is_required_and_unallowed_state_content_is_never_inspected():
    class ForbiddenTrajectory(dict):
        def __getitem__(self, key):
            if key != "trajectory_id":
                raise AssertionError("Unauthorized source content accessed")
            return super().__getitem__(key)

    denied = ForbiddenTrajectory(trajectory_id="denied", states="PRIVATE_SENTINEL")
    permitted = _trajectory(text="alpha")
    with pytest.raises(TypeError):
        SegmentRetrieval([permitted], source_hashes={"t1": "a" * 64})
    index = SegmentRetrieval([denied, permitted], allowed_trajectory_ids={"t1"},
                             source_hashes={"t1": "a" * 64})
    packet = index.pack("alpha PRIVATE_SENTINEL")
    assert packet["source_state_ids"] == [("t1", 0)]
    assert all(locator["trajectory_id"] == "t1" for locator in packet["fragments"])
    empty = SegmentRetrieval([denied], allowed_trajectory_ids=set(), source_hashes={}).pack("alpha")
    assert empty["source_state_ids"] == []
    with pytest.raises(PermissionError):
        validate_packet(packet["body"], [denied, permitted], allowed_trajectory_ids=set(), source_hashes={})


def test_stable_ties_and_overlapping_candidates_do_not_duplicate_source_text():
    trajectories = [_trajectory("b", "needle\n" * 900), _trajectory("a", "needle\n" * 900)]
    index = _index(trajectories)
    first, second = index.pack("needle"), index.pack("needle")
    assert first == second
    blocks = json.loads(first["body"])["evidence"]
    assert [block["trajectory_id"] for block in blocks] == ["b", "a"]
    assert len(blocks) == len({(block["trajectory_id"], block["state_index"]) for block in blocks})
    for block in blocks:
        fragments = block["fragments"]
        assert all(left["char_end"] < right["char_start"] for left, right in zip(fragments, fragments[1:]))
        assert sum(len(fragment["text"]) for fragment in fragments) <= 6300
    repeated = _index([trajectories[0], copy.deepcopy(trajectories[0])]).pack("needle")
    assert repeated["retrieval_counts"]["duplicate_trajectories"] == 1
    assert repeated["source_state_ids"] == [("b", 0)]


@pytest.mark.parametrize("tamper", ["text", "range", "hash", "url", "action", "duplicate", "field"])
def test_source_bound_validation_rejects_tampering(tamper):
    trajectories = [_trajectory()]
    data = json.loads(_index(trajectories).pack("alpha")["body"])
    block = data["evidence"][0]
    if tamper == "text":
        block["fragments"][0]["text"] = "invented content"
    elif tamper == "range":
        block["fragments"][0]["char_end"] -= 1
    elif tamper == "hash":
        block["source_hash"] = "b" * 64
    elif tamper in {"url", "action"}:
        block[tamper] = "replacement"
    elif tamper == "duplicate":
        data["evidence"].append(copy.deepcopy(block))
    else:
        block["fragments"][0]["field"] = "answer"
    with pytest.raises(ValueError):
        validate_packet(render_json(data), trajectories, allowed_trajectory_ids={"t1"},
                        source_hashes={"t1": "a" * 64})


def test_input_is_immutable_and_index_retains_its_original_snapshot():
    trajectories = [_trajectory()]
    trajectories[0]["states"].append({
        "state_index": 1, "url": "https://example.test/next", "action": "click('7')",
        "accessibility_tree": "alpha original second state",
    })
    before = copy.deepcopy(trajectories)
    index = _index(trajectories)
    packet = index.pack("alpha")
    validate_packet(packet["body"], trajectories, allowed_trajectory_ids={"t1"},
                    source_hashes={"t1": "a" * 64})
    assert trajectories == before
    trajectories[0]["states"][0]["accessibility_tree"] = "changed after construction"
    assert index.pack("alpha") == packet


@pytest.mark.parametrize("bad_field", ["answer", "expected_answer", "action_withheld"])
def test_index_rejects_extra_state_fields(bad_field):
    trajectory = _trajectory()
    trajectory["states"][0][bad_field] = "not source text"
    with pytest.raises(ValueError, match="four fields"):
        _index([trajectory])


def test_query_token_rules_match_baseline_and_only_positive_matches_are_packed():
    assert tokens("ＡＢＣ abc_１２ Straße") == ["abc", "abc", "12", "strasse"]
    packet = _index([_trajectory()]).pack("unmatchedterm")
    assert packet["source_state_ids"] == []
    assert packet["retrieval_counts"]["positive_fragments"] == 0


def test_duplicate_json_fields_and_noninteger_offsets_are_rejected():
    trajectories = [_trajectory()]
    with pytest.raises(ValueError, match="Duplicate JSON"):
        validate_packet('{"question":"a","question":"b","evidence":[]}', trajectories,
                        allowed_trajectory_ids={"t1"}, source_hashes={"t1": "a" * 64})
    data = json.loads(_index(trajectories).pack("alpha")["body"])
    data["evidence"][0]["fragments"][0]["char_start"] = False
    with pytest.raises(ValueError):
        validate_packet(render_json(data), trajectories, allowed_trajectory_ids={"t1"},
                        source_hashes={"t1": "a" * 64})


def _simple_full_serialization_packet(index, question, budget):
    """Slow reference: serialize the entire candidate packet at every admission."""
    ranges_by_state, blocks = {}, {}
    for candidate in index._ranked(question):
        key = (candidate.trajectory_id, candidate.state_index)
        ordered = sorted([*ranges_by_state.get(key, []), (candidate.char_start, candidate.char_end)])
        merged = []
        for start, end in ordered:
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
            else:
                merged.append((start, end))
        possible = dict(blocks)
        possible[key] = index._block(*key, merged)
        body = render_json({"question": question, "evidence": list(possible.values())})
        if len(body.encode("utf-8")) <= budget:
            blocks, ranges_by_state[key] = possible, merged
    return render_json({"question": question, "evidence": list(blocks.values())})


@pytest.mark.parametrize("budget", [300, 1000, 4000, 7000, MAX_USER_BYTES])
def test_incremental_byte_accounting_matches_full_serialization_reference(budget):
    trajectories = [_trajectory("b", "needle 原始😀\n" * 190),
                    _trajectory("a", "needle more original\n" * 160)]
    index = _index(trajectories, target_chars=160, overlap_chars=20)
    packet = index.pack("needle 问题😀", max_bytes=budget)
    assert packet["body"] == _simple_full_serialization_packet(index, "needle 问题😀", budget)
    assert packet["packet_bytes"] == len(packet["body"].encode("utf-8")) <= budget


def test_pack_serializes_complete_packet_only_for_base_and_final(monkeypatch):
    import enterprise_agent.workflow_memory_segments as module

    original = module.render_json
    whole_packet_calls = []

    def record(value):
        if "question" in value:
            whole_packet_calls.append(value)
        return original(value)

    index = _index([_trajectory(text="needle original\n" * 900)], target_chars=160, overlap_chars=20)
    monkeypatch.setattr(module, "render_json", record)
    packet = index.pack("needle", max_bytes=4000)
    assert packet["retrieval_counts"]["positive_fragments"] > 50
    assert len(whole_packet_calls) == 2
