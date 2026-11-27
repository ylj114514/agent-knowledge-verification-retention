"""Explicit object-clause format on the frozen development guides; no card publishing."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import run_memory_research_v11_evidence_refs as previous
from enterprise_agent.paper_reproduction_model import file_hash, utc_now, write_new

VERSION = "20261127-explicit-schema-v1"
SELECTED = previous.SELECTED
MAX_OUTPUT_TOKENS = previous.MAX_OUTPUT_TOKENS
LIMITS = previous.LIMITS
SCHEMA_CLARIFICATION = """
Structural clarification, applied to both citation representations:
The root key named object MUST itself contain a JSON object with exactly text and evidence.
It MUST NOT be a string, even when the scope can be described in a single sentence.
The text states the scope; evidence identifies source material supporting that scope.
Do not omit evidence for object. The following is an OBJECT FIELD STRUCTURE FRAGMENT,
not a complete output, source content, or a task answer. Replace every angle-bracket
placeholder using the supplied source; never copy placeholder values. All other fields
and the original rules and limits above remain required and unchanged.
"""


def structural_example(group):
    if group == "QUOTE":
        evidence = [
            {
                "source_id": "<provided source window ID>",
                "quote": "<exact uniquely located source text>",
            }
        ]
    elif group == "REF":
        evidence = [{"ref_id": "<provided fragment ID>"}]
    else:
        raise ValueError("Unregistered group")
    return {"object": {"text": "<scope supported by the source>", "evidence": evidence}}


def systems():
    return {
        group: prompt + SCHEMA_CLARIFICATION + json.dumps(structural_example(group))
        for group, prompt in previous.systems().items()
    }


def make_slots(windows):
    slots = previous.make_slots(windows)
    for slot in slots:
        slot["messages"][0]["content"] = systems()[slot["group"]]
    return slots


class Formation(previous.Formation):
    def __init__(self, root):
        super().__init__(root)
        self.out = self.root / "artifacts/memory_research/mr-v11" / VERSION
        self.runtime = self.root / "runtime/memory_research/mr-v11" / VERSION
        self.inputs = self.runtime / "formation-inputs.json"
        self.archive = self.runtime / "mr-v8/requests"
        self.ledger = self.runtime / "mr-v8/budget.sqlite3"
        self.auth = self.runtime / "mr-v8/authorization.json"

    def authorization(self, ledger, mock=False):
        value = super().authorization(ledger, mock)
        value["experiment_id"] = "mr-v8-mr11-explicit-schema-20261127"
        return value

    def prepare(self):
        catalog = self.catalog()
        windows = {}
        for tid in SELECTED:
            state = catalog.read_trajectory(tid)["states"][3]
            q = catalog.make_quote(
                tid, 3, "accessibility_tree", 0, len(state["accessibility_tree"])
            )
            windows[tid] = [
                {
                    **{k: v for k, v in q.items() if k != "quote"},
                    "source_id": "source-1",
                    "text": q["quote"],
                }
            ]
        slots = make_slots(windows)
        old = previous.Formation(self.root)
        historical = previous.read(old.inputs)
        assert len(historical) == len(slots) == 20
        for new, baseline in zip(slots, historical, strict=True):
            assert {k: v for k, v in new.items() if k != "messages"} == {
                k: v for k, v in baseline.items() if k != "messages"
            }
            assert new["messages"][1] == baseline["messages"][1]
            assert new["messages"][0]["content"].startswith(baseline["messages"][0]["content"])
        protected = [
            self.registration,
            Path(__file__),
            Path(previous.__file__),
            self.root / "scripts/run_memory_research_v11_multirule.py",
            self.root / "docs/memory-research-mr11/explicit-schema-protocol-20261127.md",
            self.out / "source-selection.json",
            self.out / "evaluator/semantic-checklist.json",
            self.out / "papers/manifest.json",
            old.inputs,
        ]
        protected += [
            self.root / "src/enterprise_agent" / name
            for name in (
                "workflow_evidence_refs.py",
                "workflow_source_adapter.py",
                "workflow_rule_schema.py",
                "workflow_rule_schema_v2.py",
                "paper_methods_runtime.py",
                "paper_reproduction_model.py",
                "memory_research_v3_analysis.py",
            )
        ]
        protected += [self.source_root / (tid + ".json") for tid in SELECTED]
        protected += [old.archive / (slot["slot_id"] + ".json") for slot in historical]
        hashes = {p.relative_to(self.root).as_posix(): file_hash(p) for p in protected}
        write_new(self.inputs, slots)
        hashes[self.inputs.relative_to(self.root).as_posix()] = file_hash(self.inputs)
        write_new(
            self.out / "freeze.public.json",
            {
                "at": utc_now(),
                "status": "prepared",
                "provider": self.cfg().public_dict(),
                "source_revision": previous.SOURCE_REVISION,
                "source_url": previous.read(self.registration)["source_url"],
                "slots": 20,
                "groups": list(systems()),
                "source_documents": 5,
                "order": [
                    {k: s[k] for k in ("slot_id", "source_id", "repeat", "group")} for s in slots
                ],
                "all_sources_development_regression": True,
                "limits": LIMITS,
                "max_output_tokens": MAX_OUTPUT_TOKENS,
                "evaluator_hash_only_not_model_input": True,
                "official_task_accuracy": None,
                "complete_agent_runs": 0,
                "single_changed_factor_from_previous": "shared explicit object-clause structure template",
                "cross_day_comparison_is_regression_not_causal_attribution": True,
                "files": hashes,
            },
        )

    def preflight(self):
        self.verify()
        old = previous.Formation(self.root)
        rows = []
        for slot in previous.read(old.inputs):
            archived = old.archive / (slot["slot_id"] + ".json")
            result = previous.read(archived)
            raw = json.loads(result["text"])
            assert isinstance(raw["object"], str)
            try:
                previous.bind_output(slot, result["text"], self.catalog().verify_quote)
            except (ValueError, KeyError, TypeError) as exc:
                rows.append(
                    {
                        "slot_id": slot["slot_id"],
                        "rejected": True,
                        "error": str(exc),
                        "raw_request_sha256": file_hash(archived),
                    }
                )
            else:
                raise AssertionError("Historical invalid object was silently accepted")
        assert len(rows) == 20
        write_new(
            self.out / "historical-negative-replay.public.json",
            {
                "at": utc_now(),
                "passed": True,
                "records": rows,
                "live_calls": 0,
                "input_sha256": file_hash(self.inputs),
                "boundary": "Offline replay of historical real failures, not new model performance.",
            },
        )
        super().preflight()

    def run(self):
        replay = previous.read(self.out / "historical-negative-replay.public.json")
        if not replay["passed"] or replay["input_sha256"] != file_hash(self.inputs):
            raise ValueError("Historical rejection replay is required before live calls")
        return super().run()

    def summarize(self):
        super().summarize()
        records = []
        for slot in previous.read(self.inputs):
            path = self.archive / (slot["slot_id"] + ".json")
            result = previous.read(path) if path.exists() else None
            shape = False
            error = None
            bound = False
            if result and result["status"] == "completed":
                try:
                    raw = json.loads(result["text"])
                    shape = isinstance(raw.get("object"), dict) and set(raw["object"]) == {
                        "text",
                        "evidence",
                    }
                    previous.bind_output(slot, result["text"], self.catalog().verify_quote)
                    bound = True
                except (ValueError, KeyError, TypeError, AttributeError) as exc:
                    error = str(exc)
            records.append(
                {
                    "slot_id": slot["slot_id"],
                    "group": slot["group"],
                    "status": result["status"] if result else "not_run",
                    "object_keys_match": shape,
                    "whole_binding_passed": bound,
                    "binding_error": error,
                }
            )
        target = self.out / "format-diagnostics.public.json"
        if target.exists():
            from datetime import datetime

            target = target.with_name(
                "format-diagnostics-" + datetime.now().strftime("%H%M%S%f") + ".public.json"
            )
        write_new(
            target,
            {
                "at": utc_now(),
                "records": records,
                "semantic_review": "pending",
                "task_accuracy": None,
                "published_cards": 0,
            },
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "preflight", "run", "summarize"))
    parser.add_argument("--root", type=Path, default=Path(r"D:\大四上实验课"))
    args = parser.parse_args()
    getattr(Formation(args.root), args.phase)()


if __name__ == "__main__":
    main()
