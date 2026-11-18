"""Observation-only retrieval keys over the frozen source-bound segment format.

Only URL and original tree fragments contribute to BM25. Original actions remain
in returned evidence and retain the inherited byte accounting and provenance
checks. The caller must still authenticate sources and apply the common guard.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import replace
from math import log1p

from enterprise_agent.workflow_memory_segments import SegmentRetrieval, tokens


class ObservationRetrieval(SegmentRetrieval):
    """Change the searchable fields without changing authorization or values."""

    def __init__(self, trajectories, *, allowed_trajectory_ids, source_hashes,
                 target_chars=1600, overlap_chars=200):
        super().__init__(
            trajectories, allowed_trajectory_ids=allowed_trajectory_ids,
            source_hashes=source_hashes, target_chars=target_chars, overlap_chars=overlap_chars,
        )
        observations = []
        for fragment in self._segments:
            state = self._sources[fragment.trajectory_id]["states"][fragment.state_index]
            pieces = tokens("\n".join((
                state["url"], state["accessibility_tree"][fragment.char_start:fragment.char_end],
            )))
            observations.append(replace(fragment, length=len(pieces), frequency=Counter(pieces)))
        self._segments = observations
        count = len(observations)
        frequencies = Counter(term for fragment in observations for term in fragment.frequency)
        self._idf = {term: log1p((count - frequency + 0.5) / (frequency + 0.5))
                     for term, frequency in frequencies.items()}
        self._average = sum(fragment.length for fragment in observations) / count if count else 0
