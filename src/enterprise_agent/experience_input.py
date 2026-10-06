"""Trusted experimental auxiliary input; no answer labels or extra Agent rules."""
from __future__ import annotations
import copy
import hashlib
import json
from enterprise_agent.public_benchmark_data import _leaks

PACKET_FIELDS = {"schema_version", "calling_mode", "review_state", "experiences", "boundary"}
ENTRY_FIELDS = {"experience_id", "knowledge_id", "version", "representation", "text", "steps", "trigger_types", "exceptions", "source_task_id", "dependencies"}

def validate_experience_packet(value):
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != PACKET_FIELDS:
        raise ValueError("Exact trusted experience packet fields required")
    if value["schema_version"] != "experience-packet-v1" or value["calling_mode"] != "program_prefetch":
        raise ValueError("Unknown experience protocol")
    if value["review_state"] not in {"published", "experimental_draft"}:
        raise ValueError("Unknown experience review state")
    if not isinstance(value["boundary"], str) or not value["boundary"].strip():
        raise ValueError("Auxiliary scope boundary required")
    entries = value["experiences"]
    if not isinstance(entries, list) or len(entries) > 1 or _leaks(value):
        raise ValueError("Experience input must be bounded and evaluator-label free")
    for entry in entries:
        if (not isinstance(entry, dict) or set(entry) - ENTRY_FIELDS
                or not {"experience_id", "knowledge_id", "version", "representation", "text"} <= set(entry)):
            raise ValueError("Invalid experience entry")
        if (entry["representation"] not in {"reflection_text", "conditional_steps"}
                or type(entry["version"]) is not int or entry["version"] < 1
                or any(not isinstance(entry[k], str) or not entry[k].strip()
                       for k in ("experience_id", "knowledge_id", "text"))):
            raise ValueError("Experience identity and text required")
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True)
    if len(encoded) > 12000:
        raise ValueError("Auxiliary experience exceeds fixed packet cap")
    return copy.deepcopy(value)

def packet_digest(packet):
    return hashlib.sha256(json.dumps(packet, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
