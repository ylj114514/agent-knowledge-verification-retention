"""Label-blind, source-bound BM25 over complete workflow-state text.

The caller verifies source file hashes and applies the common action guard before
passing strict four-field states. Hashes identify those registered source files;
this module cannot authenticate a caller-supplied source or grant read access.
Only explicitly allowed trajectories are inspected beyond their identifier.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from math import log1p


MAX_USER_BYTES = 24000
RAW_FIELDS = {"state_index", "url", "action", "accessibility_tree"}


def render_json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def tokens(text):
    """Match the baseline NFKC, casefold and word-token rules exactly."""
    return re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", text).casefold())


def _allowed_ids(values):
    if isinstance(values, (str, bytes)) or values is None:
        raise ValueError("An explicit trajectory-ID collection is required")
    result = set(values)
    if any(not isinstance(value, str) or not value for value in result):
        raise ValueError("Trajectory IDs must be nonempty strings")
    return result


def _authorized_sources(trajectories, allowed_trajectory_ids, source_hashes):
    allowed = _allowed_ids(allowed_trajectory_ids)
    sources, order, duplicate_count = {}, {}, 0
    for trajectory in trajectories:
        identifier = trajectory["trajectory_id"]
        if identifier not in allowed:
            continue  # Do not access states, content or source hashes outside the ACL.
        if set(trajectory) != {"trajectory_id", "states"}:
            raise ValueError("Unexpected trajectory fields")
        digest = source_hashes.get(identifier)
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("Every allowed source needs its registered SHA-256")
        states = trajectory["states"]
        if not isinstance(states, (list, tuple)) or not states:
            raise ValueError("Expected nonempty original trajectory states")
        snapshot = []
        for index, state in enumerate(states):
            if (set(state) != RAW_FIELDS or type(state["state_index"]) is not int
                    or state["state_index"] != index):
                raise ValueError("Expected four fields and contiguous original state indices")
            if (not isinstance(state["url"], str)
                    or not isinstance(state["accessibility_tree"], str)
                    or not (state["action"] is None or isinstance(state["action"], str))):
                raise ValueError("Expected original source text, not converted values")
            snapshot.append(dict(state))
        if snapshot[0]["action"] is not None:
            raise ValueError("The original first state has no arrival action")
        if identifier in sources:
            if sources[identifier]["states"] != tuple(snapshot):
                raise ValueError("Conflicting repeated trajectory identity")
            duplicate_count += 1
            continue
        order[identifier] = len(order)
        sources[identifier] = {"source_hash": digest, "states": tuple(snapshot)}
    if allowed - sources.keys():
        raise ValueError("An allowed trajectory is missing from the supplied sources")
    return sources, order, duplicate_count


def segment_ranges(text, target_chars=1600, overlap_chars=200):
    """Cover all characters, preferring nearby line boundaries; always advance."""
    if (not isinstance(text, str) or type(target_chars) is not int or target_chars < 2
            or type(overlap_chars) is not int or not 0 <= overlap_chars < target_chars):
        raise ValueError("Invalid text segmentation settings")
    if not text:
        return [(0, 0)]
    ranges, start = [], 0
    while start < len(text):
        end = min(start + target_chars, len(text))
        if end < len(text):
            newline = text.rfind("\n", start + max(1, target_chars // 2), end)
            if newline >= 0:
                end = newline + 1
        ranges.append((start, end))
        if end == len(text):
            break
        following = max(start + 1, end - overlap_chars)
        if overlap_chars:
            radius = max(1, overlap_chars // 2)
            low, high = max(start + 1, following - radius), min(end, following + radius)
            before = text.rfind("\n", low, following)
            after = text.find("\n", following, high)
            choices = [position + 1 for position in (before, after)
                       if position >= 0 and start < position + 1 < end]
            if choices:
                following = min(choices, key=lambda position: (abs(position - following), position))
        start = following
    return ranges


@dataclass(frozen=True)
class _Segment:
    trajectory_id: str
    state_index: int
    char_start: int
    char_end: int
    length: int
    frequency: Counter


def _merged(ranges):
    result = []
    for start, end in sorted(ranges):
        if result and start <= result[-1][1]:
            result[-1] = (result[-1][0], max(result[-1][1], end))
        else:
            result.append((start, end))
    return result


def _locators(evidence):
    return [
        {"trajectory_id": block["trajectory_id"], "state_index": block["state_index"],
         "source_hash": block["source_hash"], "field": fragment["field"],
         "char_start": fragment["char_start"], "char_end": fragment["char_end"]}
        for block in evidence for fragment in block["fragments"]
    ]


class SegmentRetrieval:
    """Index only allowed original text; never accept answers or evaluation fields."""

    def __init__(self, trajectories, *, allowed_trajectory_ids, source_hashes,
                 target_chars=1600, overlap_chars=200):
        segment_ranges("", target_chars, overlap_chars)
        self._sources, self._order, duplicates = _authorized_sources(
            trajectories, allowed_trajectory_ids, source_hashes)
        self._segments = []
        for identifier, source in self._sources.items():
            for state in source["states"]:
                for start, end in segment_ranges(state["accessibility_tree"], target_chars, overlap_chars):
                    pieces = tokens("\n".join((state["url"], state["action"] or "",
                                              state["accessibility_tree"][start:end])))
                    self._segments.append(_Segment(identifier, state["state_index"], start, end,
                                                   len(pieces), Counter(pieces)))
        count = len(self._segments)
        frequencies = Counter(term for fragment in self._segments for term in fragment.frequency)
        self._idf = {term: log1p((count - frequency + 0.5) / (frequency + 0.5))
                     for term, frequency in frequencies.items()}
        self._average = sum(fragment.length for fragment in self._segments) / count if count else 0
        self._counts = {"indexed_trajectories": len(self._sources),
                        "indexed_states": sum(len(source["states"]) for source in self._sources.values()),
                        "indexed_fragments": count, "duplicate_trajectories": duplicates}

    def _ranked(self, query):
        terms = sorted(set(tokens(query)) & self._idf.keys())
        scored = []
        if not terms or not self._average:
            return scored
        for fragment in self._segments:
            score = 0.0
            for term in terms:
                frequency = fragment.frequency[term]
                if frequency:
                    denominator = frequency + 1.5 * (0.25 + 0.75 * fragment.length / self._average)
                    score += self._idf[term] * 2.5 * frequency / denominator
            if score > 0:
                scored.append((score, fragment))
        return [fragment for _, fragment in sorted(scored, key=lambda item: (
            -item[0], self._order[item[1].trajectory_id], item[1].state_index, item[1].char_start))]

    def _block(self, identifier, state_index, ranges):
        source = self._sources[identifier]
        state = source["states"][state_index]
        return {"trajectory_id": identifier, "source_hash": source["source_hash"],
                "state_index": state_index, "url": state["url"], "action": state["action"],
                "fragments": [{"field": "accessibility_tree", "char_start": start,
                               "char_end": end, "text": state["accessibility_tree"][start:end]}
                              for start, end in ranges]}

    def pack(self, question, *, max_bytes=MAX_USER_BYTES):
        """Include the complete question JSON and original same-state URL/action."""
        if not isinstance(question, str) or type(max_bytes) is not int or not 0 < max_bytes <= MAX_USER_BYTES:
            raise ValueError("Expected a question and a byte budget no greater than 24000")
        body = render_json({"question": question, "evidence": []})
        used = len(body.encode("utf-8"))
        if used > max_bytes:
            raise ValueError("The question JSON alone exceeds the packet budget")
        ranked = self._ranked(question)
        blocks, block_sizes, ranges_by_state, positions = [], [], {}, {}
        overflow = retained_candidates = duplicates = 0
        for fragment in ranked:
            key = (fragment.trajectory_id, fragment.state_index)
            previous = ranges_by_state.get(key, [])
            ranges = _merged([*previous, (fragment.char_start, fragment.char_end)])
            if ranges == previous:
                duplicates += 1
                continue
            block = self._block(*key, ranges)
            block_size = len(render_json(block).encode("utf-8"))
            if key in positions:
                increment = block_size - block_sizes[positions[key]]
            else:
                increment = block_size + bool(blocks)
            if used + increment > max_bytes:
                overflow += 1
                continue
            if key in positions:
                blocks[positions[key]] = block
                block_sizes[positions[key]] = block_size
            else:
                positions[key] = len(blocks)
                blocks.append(block)
                block_sizes.append(block_size)
            used += increment
            ranges_by_state[key] = ranges
            retained_candidates += 1
        body = render_json({"question": question, "evidence": blocks})
        assert len(body.encode("utf-8")) == used <= max_bytes
        fragments = _locators(blocks)
        return {"body": body, "source_state_ids": sorted(ranges_by_state),
                "packet_bytes": used, "fragments": fragments,
                "retrieval_counts": {**self._counts, "positive_fragments": len(ranked),
                                     "retained_candidate_fragments": retained_candidates,
                                     "retained_fragments": len(fragments), "retained_states": len(blocks),
                                     "overflow_fragments": overflow, "duplicate_fragments": duplicates}}


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field")
        result[key] = value
    return result


def validate_packet(body, trajectories, *, allowed_trajectory_ids, source_hashes,
                    max_bytes=MAX_USER_BYTES):
    """Recheck exact slices and context against independently supplied sources.

    This verifies equality to the caller's allowed, source-verified common
    projection. It does not establish semantic relevance or answer correctness.
    """
    if (not isinstance(body, str) or type(max_bytes) is not int
            or not 0 < max_bytes <= MAX_USER_BYTES or len(body.encode("utf-8")) > max_bytes):
        raise ValueError("Invalid packet or byte budget")
    packet = json.loads(body, object_pairs_hook=_unique_object)
    if (not isinstance(packet, dict) or set(packet) != {"question", "evidence"}
            or not isinstance(packet["question"], str) or not isinstance(packet["evidence"], list)):
        raise ValueError("Unexpected packet fields")
    sources, _, _ = _authorized_sources(trajectories, allowed_trajectory_ids, source_hashes)
    seen = set()
    for block in packet["evidence"]:
        if not isinstance(block, dict) or set(block) != {
                "trajectory_id", "source_hash", "state_index", "url", "action", "fragments"}:
            raise ValueError("Unexpected evidence fields")
        identifier, index = block["trajectory_id"], block["state_index"]
        if not isinstance(identifier, str) or identifier not in sources:
            raise PermissionError("Evidence is outside the allowed source set")
        source = sources[identifier]
        if (type(index) is not int or not 0 <= index < len(source["states"])
                or block["source_hash"] != source["source_hash"]):
            raise ValueError("Source identity or original state index differs")
        key = (identifier, index)
        if key in seen:
            raise ValueError("Duplicate source state block")
        seen.add(key)
        state = source["states"][index]
        if block["url"] != state["url"] or block["action"] != state["action"]:
            raise ValueError("Same-state source context differs")
        if not isinstance(block["fragments"], list) or not block["fragments"]:
            raise ValueError("Expected explicit source fragments")
        previous_end = -1
        for fragment in block["fragments"]:
            if not isinstance(fragment, dict) or set(fragment) != {"field", "char_start", "char_end", "text"}:
                raise ValueError("Unexpected fragment fields")
            start, end = fragment["char_start"], fragment["char_end"]
            if (fragment["field"] != "accessibility_tree" or type(start) is not int or type(end) is not int
                    or not 0 <= start <= end <= len(state["accessibility_tree"])
                    or (start == end and state["accessibility_tree"])
                    or start <= previous_end
                    or fragment["text"] != state["accessibility_tree"][start:end]):
                raise ValueError("Fragment does not match a unique original character range")
            previous_end = end
    return {"valid": True, "packet_bytes": len(body.encode("utf-8")),
            "source_state_ids": sorted(seen), "fragments": _locators(packet["evidence"])}
