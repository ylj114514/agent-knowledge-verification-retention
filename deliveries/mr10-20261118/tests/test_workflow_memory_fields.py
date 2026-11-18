"""Offline field-ablation contracts; no model calls or original-source mutation."""

import copy
import json

import pytest

from enterprise_agent.workflow_memory_fields import ObservationRetrieval
from enterprise_agent.workflow_memory_segments import SegmentRetrieval, render_json, validate_packet


def _trajectory(action=None):
    return {"trajectory_id": "t1", "states": [
        {"state_index": 0, "url": "https://example.test/start", "action": None,
         "accessibility_tree": "home screen overview"},
        {"state_index": 1, "url": "https://example.test/visibleurltoken", "action": action,
         "accessibility_tree": "needle 原始😀\n" * 90},
    ]}


def _index(kind, trajectories, **kwargs):
    return kind(trajectories, allowed_trajectory_ids={"t1"},
                source_hashes={"t1": "a" * 64}, target_chars=120, overlap_chars=20, **kwargs)


@pytest.mark.parametrize("action", [None, ""])
def test_empty_actions_produce_exactly_the_original_packets(action):
    trajectories = [_trajectory(action)]
    original = _index(SegmentRetrieval, trajectories)
    observation = _index(ObservationRetrieval, trajectories)
    for query in ("needle", "visibleurltoken", "ＡＢＣ abc_１２", "home needle", "unmatched"):
        for budget in (600, 24000):
            assert observation.pack(query, max_bytes=budget) == original.pack(query, max_bytes=budget)


def test_action_only_query_cannot_create_a_match_but_url_still_can():
    trajectories = [_trajectory("send_msg_to_user('actiononlyneedle')")]
    original = _index(SegmentRetrieval, trajectories)
    observation = _index(ObservationRetrieval, trajectories)
    assert original.pack("actiononlyneedle")["source_state_ids"] == [("t1", 1)]
    excluded = observation.pack("actiononlyneedle")
    assert excluded["source_state_ids"] == []
    assert excluded["retrieval_counts"]["positive_fragments"] == 0
    assert json.loads(excluded["body"])["evidence"] == []
    assert observation.pack("visibleurltoken")["source_state_ids"] == [("t1", 1)]


def test_action_changes_do_not_change_bm25_statistics_or_fragment_rankings():
    trajectories = [_trajectory("needle " * 500 + "actionexclusive")]
    trajectories[0]["states"].append({
        "state_index": 2, "url": "https://example.test/details", "action": "overview " * 70,
        "accessibility_tree": "overview needle home details\n" * 30,
    })
    no_actions = copy.deepcopy(trajectories)
    for state in no_actions[0]["states"]:
        state["action"] = None
    reference = _index(SegmentRetrieval, no_actions)
    observation = _index(ObservationRetrieval, trajectories)
    assert observation._idf == reference._idf
    assert observation._average == reference._average
    for query in ("needle", "overview", "home details needle", "actionexclusive"):
        assert observation._ranked(query) == reference._ranked(query)


def test_matching_value_keeps_action_exact_source_and_utf8_budget():
    action = "send_msg_to_user('answer 原始完整动作 😀')"
    trajectories = [_trajectory(action)]
    before = copy.deepcopy(trajectories)
    observation = _index(ObservationRetrieval, trajectories)
    packet = observation.pack("needle 原始问题😀", max_bytes=1200)
    data = json.loads(packet["body"])
    assert data["evidence"] and packet["retrieval_counts"]["overflow_fragments"] > 0
    assert packet["packet_bytes"] == len(packet["body"].encode("utf-8")) <= 1200
    assert packet["packet_bytes"] > len(packet["body"])
    assert data["evidence"][0]["action"] == action
    checked = validate_packet(packet["body"], trajectories,
                              allowed_trajectory_ids={"t1"}, source_hashes={"t1": "a" * 64},
                              max_bytes=1200)
    assert checked["fragments"] == packet["fragments"]
    assert trajectories == before
    trajectories[0]["states"][1]["action"] = "changed after indexing"
    assert observation.pack("needle 原始问题😀", max_bytes=1200) == packet


def test_full_action_still_counts_toward_budget_without_silent_clipping():
    trajectories = [_trajectory("长动作😀" * 8000)]
    packet = _index(ObservationRetrieval, trajectories).pack("needle")
    assert packet["retrieval_counts"]["positive_fragments"] > 0
    assert packet["retrieval_counts"]["overflow_fragments"] > 0
    assert json.loads(packet["body"])["evidence"] == []


def test_unauthorized_sources_are_not_inspected_and_packets_still_enforce_acl():
    class ForbiddenTrajectory(dict):
        def __getitem__(self, key):
            if key != "trajectory_id":
                raise AssertionError("Unauthorized source content was inspected")
            return super().__getitem__(key)

    denied = ForbiddenTrajectory(trajectory_id="denied", states="PRIVATE_SENTINEL")
    trajectories = [denied, _trajectory("actiononlyneedle")]
    index = _index(ObservationRetrieval, trajectories)
    packet = index.pack("needle PRIVATE_SENTINEL")
    assert packet["source_state_ids"] == [("t1", 1)]
    with pytest.raises(PermissionError):
        validate_packet(packet["body"], trajectories,
                        allowed_trajectory_ids=set(), source_hashes={})
    empty = ObservationRetrieval([denied], allowed_trajectory_ids=set(), source_hashes={})
    assert empty.pack("PRIVATE_SENTINEL")["source_state_ids"] == []


@pytest.mark.parametrize("tamper", ["action", "range"])
def test_original_packet_validator_still_rejects_action_and_location_tampering(tamper):
    trajectories = [_trajectory("click('original')")]
    data = json.loads(_index(ObservationRetrieval, trajectories).pack("needle")["body"])
    if tamper == "action":
        data["evidence"][0]["action"] = "replacement action"
    else:
        data["evidence"][0]["fragments"][0]["char_end"] -= 1
    with pytest.raises(ValueError):
        validate_packet(render_json(data), trajectories,
                        allowed_trajectory_ids={"t1"}, source_hashes={"t1": "a" * 64})
