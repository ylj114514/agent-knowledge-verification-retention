"""Deterministic source-preserving tool serialization; never summarizes facts."""
from __future__ import annotations

import copy
import hashlib
import json

PROJECTION_VERSION = "source-linked-compact-v1"


def compact_json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def _remove_repeated_text(value):
    if isinstance(value, list):
        return [_remove_repeated_text(item) for item in value]
    if not isinstance(value, dict):
        return copy.deepcopy(value)
    result = {key: _remove_repeated_text(item) for key, item in value.items()}
    # The structured cells, caption, headers and original row IDs are preserved.
    # Free text without complete structured rows is NEVER omitted.
    if (isinstance(value.get("headers"), list) and isinstance(value.get("rows"), list)
            and value.get("headers") and isinstance(value.get("row_ids"), list)):
        expected = "\n".join([str(value.get("caption", "")), " # ".join(map(str, value["headers"]))]
                              + [" # ".join(map(str, row)) for row in value["rows"]])
        if value.get("text") == expected:
            result.pop("text", None)
    if result.get("doc_id") == result.get("table_id") and "table_id" in result:
        result.pop("doc_id", None)
    return result


class ObservationProjection:
    """Within-run exact deduplication; raw evidence remains in the audit store."""
    def __init__(self, mode="compact_v1"):
        self.seen = {}
        self.counter = 0
        self.mode = mode
        self.sources = {}

    def source_linked(self, value):
        if isinstance(value, list):
            return [self.source_linked(item) for item in value]
        if not isinstance(value, dict):
            return value
        value = {key: self.source_linked(item) for key, item in value.items()}
        key = tuple(value.get(field) for field in ("table_id", "source_version", "original_csv_sha256"))
        if all(isinstance(part, str) and part for part in key):
            stable_fields = {field: copy.deepcopy(value[field]) for field in
                ("source_version", "source_url", "original_csv_sha256", "caption", "headers", "row_count")
                if field in value}
            previous = self.sources.get(key)
            if previous:
                removed = [field for field, item in stable_fields.items() if previous["values"].get(field) == item]
                for field in removed:
                    value.pop(field)
                if removed:
                    value["source_ref"] = {"observation": previous["observation"], "metadata_keys": removed}
                # Only metadata actually present in the original referenced observation may be omitted.
            else:
                self.sources[key] = {"observation": self.counter, "values": stable_fields}
        ids = value.get("evidence_ids")
        if isinstance(ids, list) and ids and all(isinstance(eid, str) and ":r" in eid for eid in ids):
            prefix = ids[0].rsplit(":r", 1)[0] + ":r"
            suffixes = [eid[len(prefix):] if eid.startswith(prefix) else "" for eid in ids]
            if all(suffix.isdecimal() and str(int(suffix)) == suffix for suffix in suffixes):
                value.pop("evidence_ids")
                value["evidence_ref"] = {"prefix": prefix, "row_ids": [int(suffix) for suffix in suffixes],
                                         "example": ids[0], "expansion": "prefix + decimal row_id"}
        return value

    def project(self, tool_name, raw):
        self.counter += 1
        value = _remove_repeated_text(raw)
        identity = copy.deepcopy(value)
        if isinstance(identity, dict):
            identity.pop("event_id", None)
        digest = hashlib.sha256(compact_json({"tool": tool_name, "value": identity}).encode()).hexdigest()
        previous = self.seen.get(digest)
        reference = {"observation": self.counter, "audit_event_id": raw.get("event_id")}
        # Knowledge provisions are audited separately and must remain verbatim.
        repeated = previous is not None and tool_name != "search_knowledge"
        if repeated:
            value = {"ok": raw.get("ok"), "identical_to_observation": previous,
                     "evidence_ids": raw.get("evidence_ids", []),
                     "calculation_id": raw.get("calculation_id"),
                     "note": "Identical source-bound result is already in this conversation; read_evidence can recover original cells."}
        else:
            self.seen[digest] = self.counter
        if self.mode == "compact_v2":
            value = self.source_linked(value)
        supplied = {**value, "observation_ref": reference} if isinstance(value, dict) else value
        content = compact_json(supplied)
        return content, {"projection_version": PROJECTION_VERSION if self.mode == "compact_v1" else "source-dictionary-compact-v2", "tool": tool_name,
                         "observation": self.counter, "audit_event_id": raw.get("event_id"),
                         "original_characters": len(json.dumps(raw, ensure_ascii=False, default=str)),
                         "supplied_characters": len(content), "identical_repeat": repeated,
                         "content_sha256": hashlib.sha256(content.encode()).hexdigest(),
                         "supplied_model_content": supplied,
                         "boundary": "Original tool result preserved; no inferred cells or answers"}


def request_budget_details(messages, tools, output_tokens, pending_knowledge=()):
    """Keep the existing conservative character policy, now observable."""
    message_characters = sum(len(str(item.content)) + 64 for item in messages)
    schema_characters = len(json.dumps([tool.args_schema.model_json_schema() for tool in tools],
                                      ensure_ascii=False))
    pending_characters = sum(len(json.dumps(item["result"], ensure_ascii=False)) + 2000
                             for item in pending_knowledge)
    return {"estimator": "existing_character_upper_reservation_v1", "message_characters": message_characters,
            "schema_characters": schema_characters, "pending_knowledge_reserve": pending_characters,
            "max_output_tokens": output_tokens,
            "reserved_tokens": message_characters + schema_characters + pending_characters + output_tokens}
