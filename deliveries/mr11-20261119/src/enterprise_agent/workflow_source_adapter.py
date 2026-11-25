"""Read registered workflow projections with an explicit, fixed read ACL.

Registrations and permissions are snapshots supplied by trusted application code.
Construct a new adapter when either changes. No source text is cached. Only the
already projected four-field states are accepted; this is not a raw-log importer.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from pathlib import Path, PureWindowsPath


_REGISTRATION_FIELDS = {"trajectory_id", "relative_path", "sha256", "version"}
_STATE_FIELDS = {"state_index", "url", "action", "accessibility_tree"}
_REFERENCE_FIELDS = {"trajectory_id", "state_index", "field", "char_start", "char_end",
                     "source_hash", "source_version"}


class WorkflowSourceError(ValueError):
    """A stable error code without source IDs, paths, or source content."""

    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise WorkflowSourceError("invalid_source")
        result[key] = value
    return result


class RegisteredWorkflowSource:
    """Expose only registered, explicitly readable, hash-checked sources.

    ``manifest`` is an iterable of exact four-field registration mappings.
    ``readable_ids`` is required; neither an empty ACL nor unknown IDs grant access.
    Every public source operation reopens and hashes the complete source file.
    """

    def __init__(self, root, manifest, readable_ids):
        if readable_ids is None or isinstance(readable_ids, (str, bytes)):
            raise WorkflowSourceError("invalid_acl")
        try:
            allowed = frozenset(readable_ids)
        except TypeError:
            raise WorkflowSourceError("invalid_acl") from None
        if any(not isinstance(value, str) or not value for value in allowed):
            raise WorkflowSourceError("invalid_acl")
        if manifest is None or isinstance(manifest, (str, bytes, Mapping)):
            raise WorkflowSourceError("invalid_manifest")
        registrations = {}
        try:
            for item in manifest:
                if (not isinstance(item, Mapping) or set(item) != _REGISTRATION_FIELDS
                        or any(not isinstance(value, str) or not value for value in item.values())
                        or re.fullmatch(r"[0-9a-f]{64}", item["sha256"]) is None
                        or item["trajectory_id"] in registrations):
                    raise WorkflowSourceError("invalid_manifest")
                registrations[item["trajectory_id"]] = dict(item)
        except TypeError:
            raise WorkflowSourceError("invalid_manifest") from None
        try:
            registered_root = Path(root).resolve(strict=True)
            if not registered_root.is_dir():
                raise WorkflowSourceError("invalid_root")
        except (OSError, RuntimeError, TypeError, ValueError):
            raise WorkflowSourceError("invalid_root") from None
        self._root = registered_root
        self._registrations = registrations
        self._readable_ids = allowed

    def _load(self, trajectory_id):
        # Check permissions before registration lookup, path resolution or file I/O.
        if (not isinstance(trajectory_id, str) or trajectory_id not in self._readable_ids
                or trajectory_id not in self._registrations):
            raise WorkflowSourceError("source_unavailable")
        registration = self._registrations[trajectory_id]
        relative = registration["relative_path"]
        parts = relative.replace("\\", "/").split("/")
        if (PureWindowsPath(relative).drive or PureWindowsPath(relative).root
                or ":" in relative or "\x00" in relative
                or any(part in {"", ".", ".."} or part.rstrip(" .") != part for part in parts)):
            raise WorkflowSourceError("source_unavailable")
        try:
            path = self._root.joinpath(*parts).resolve(strict=True)
            if not path.is_relative_to(self._root) or not path.is_file():
                raise WorkflowSourceError("source_unavailable")
            data = path.read_bytes()
        except (OSError, RuntimeError, ValueError):
            raise WorkflowSourceError("source_unavailable") from None
        if hashlib.sha256(data).hexdigest() != registration["sha256"]:
            raise WorkflowSourceError("source_changed")
        try:
            source = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_object)
        except (ValueError, UnicodeError, RecursionError):
            raise WorkflowSourceError("invalid_source") from None
        if (not isinstance(source, dict) or set(source) != {"trajectory_id", "states"}
                or source["trajectory_id"] != trajectory_id
                or not isinstance(source["states"], list) or not source["states"]):
            raise WorkflowSourceError("invalid_source")
        for index, state in enumerate(source["states"]):
            if (not isinstance(state, dict) or set(state) != _STATE_FIELDS
                    or type(state["state_index"]) is not int or state["state_index"] != index
                    or not isinstance(state["url"], str)
                    or not isinstance(state["accessibility_tree"], str)
                    or not (state["action"] is None or isinstance(state["action"], str))
                    or (index == 0 and state["action"] is not None)):
                raise WorkflowSourceError("invalid_source")
        return registration, source

    def read_trajectory(self, trajectory_id):
        """Return fresh ``trajectory_id/states`` data, without registry paths."""
        return self._load(trajectory_id)[1]

    def metadata(self, trajectory_id):
        """Check access and current bytes before returning registered identity."""
        registration, _ = self._load(trajectory_id)
        return {"trajectory_id": trajectory_id, "source_hash": registration["sha256"],
                "source_version": registration["version"]}

    @staticmethod
    def _make_quote(registration, source, state_index, field, char_start, char_end):
        if (type(state_index) is not int or not 0 <= state_index < len(source["states"])
                or not isinstance(field, str) or field not in {"url", "accessibility_tree"}
                or type(char_start) is not int or type(char_end) is not int):
            raise WorkflowSourceError("invalid_reference")
        text = source["states"][state_index][field]
        if not 0 <= char_start < char_end <= len(text):
            raise WorkflowSourceError("invalid_reference")
        return {"trajectory_id": registration["trajectory_id"], "state_index": state_index,
                "field": field, "char_start": char_start, "char_end": char_end,
                "source_hash": registration["sha256"], "source_version": registration["version"],
                "quote": text[char_start:char_end]}

    def make_quote(self, trajectory_id, state_index, field, char_start, char_end):
        """Bind a nonempty, exact character slice to source hash and version."""
        registration, source = self._load(trajectory_id)
        return self._make_quote(registration, source, state_index, field, char_start, char_end)

    def verify_quote(self, reference, quote=None):
        """Check a seven-field locator plus quote, or an eight-field reference.

        A match only establishes source integrity, never semantic support,
        relevance, task success, approval, or publication eligibility. Invalid
        references and unavailable/changed sources raise ``WorkflowSourceError``.
        Well-formed references with differing hash/version/text return mismatch.
        """
        if not isinstance(reference, Mapping):
            raise WorkflowSourceError("invalid_reference")
        registration, source = self._load(reference.get("trajectory_id"))
        if set(reference) not in (_REFERENCE_FIELDS, _REFERENCE_FIELDS | {"quote"}):
            raise WorkflowSourceError("invalid_reference")
        if quote is None:
            quote = reference.get("quote")
        elif "quote" in reference and quote != reference["quote"]:
            raise WorkflowSourceError("invalid_reference")
        if (not isinstance(quote, str) or not quote
                or not isinstance(reference["source_hash"], str)
                or re.fullmatch(r"[0-9a-f]{64}", reference["source_hash"]) is None
                or not isinstance(reference["source_version"], str)
                or not reference["source_version"]):
            raise WorkflowSourceError("invalid_reference")
        expected = self._make_quote(registration, source, reference["state_index"],
                                    reference["field"], reference["char_start"], reference["char_end"])
        matched = (quote == expected["quote"]
                   and reference["source_hash"] == expected["source_hash"]
                   and reference["source_version"] == expected["source_version"])
        return {"source_integrity": matched, "status": "matched" if matched else "mismatch",
                "semantic_status": "not_assessed"}
