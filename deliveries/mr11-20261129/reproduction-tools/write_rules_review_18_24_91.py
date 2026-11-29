"""Serialize the assistant's completed source/actual-output review; no model calls.

This does not score by keywords. Its explicit judgments were made after reading
the full source, each final output and all changed clauses in this review turn.
Unchanged clauses reuse the prior source-specific citation judgment only after
exact payload/citation equality and current source verification. New clauses
must appear in the explicit manual-change list, otherwise writing is refused.
"""
from __future__ import annotations

import copy
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path("D:/大四上实验课")
WORK = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
import run_memory_research_v11_bounded_unknown as m
from enterprise_agent.workflow_unknown_patch import parse_not_established_patch
from read_review_changes import clauses

SOURCE_IDS = {"t000018", "t000024", "t000091"}
ITEM_REASONS = {
    "scope": "The candidate limits investment candidates to expense lines whose short descriptions contain the given hashtag; this preserves the selection domain in source 2390:2466.",
    "budget_fields": "The candidate reads returns from short descriptions and costs from Amount, and retains the allowed-budget constraint rather than interchanging the fields (source 2535:2684).",
    "return_only": "The return-only branch retains If requested and reports only total return in the chat (source 3048:3132); it is not a default for all requests.",
    "identifiers_only": "The selected-investments-only branch reports Number-field values in the chat, not row numbers or amounts (source 3272:3368).",
    "identifiers_and_return": "The combined branch reports Number-field values and total return, distinct from the two single-output branches (source 3520:3646).",
    "cleanup": "Deletion is conditional on requested cleanup and removes investments not selected; it is not applied to every analysis (source 3785:3889).",
    "scope_duplicates": "The candidate restricts the problem set by the required hashtag in problem statements, then identifies duplicate problem statements (source 2144:2270).",
    "same_priority": "For two duplicate problems with equal priority, either one may be marked duplicate of the other (source 2510:2602).",
    "different_priority": "For unequal priority, the lowest-priority record is marked duplicate of the highest; the highest remains open (source 2603:2733).",
    "priority_order": "The rules or method steps retain 1=Critical/highest through 5=Planning, so the numeric ordering is not reversed (source 2746:2834).",
    "critical_duplicate": "The candidate changes the description of the priority-1 record being marked duplicate to the literal Duplicate, not every priority-1 record (source 3167:3336). The separate uncertainty about additional versus replacement action is recorded outside this frozen item.",
    "scope_extrema": "Rule 0 retains the source's domain: among problems whose descriptions contain the required hashtag, identify the users with most and least assigned problems (source 2121:2287).",
    "selection_conjunction": "The candidate retains all three constraints for the selected problem: priority=5, appropriate hashtag in problem statement, and assignment to the busiest user (source 2723:2877). The source's descriptions/problem-statement wording difference is not silently normalized.",
    "reassign_direction": "The identified low-priority problem is reassigned to the least busy user, preserving direction from the busiest user (source 3163:3232).",
}

MANUAL_CHANGED = {
    "r1-t000018-DIRECT-s2": {"object"},
    "r2-t000018-CRITIQUE-s2": {"object"},
    "r2-t000018-DIRECT-s2": {"object", "rules[1].action"},
    "r1-t000024-CRITIQUE-s2": {"rules[2].action"},
    "r1-t000024-DIRECT-s2": {"rules[4].condition"},
    "r2-t000091-CRITIQUE-s2": {"object"},
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def new_json(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def current_citation_reason(source_id, seed_id, name, old, changed):
    status = old["status"]
    reason = old["reason"]
    if source_id == "t000018" and name == "object":
        status = "uncertain"
        reason = (
            "The attached introduction/conclusion refs establish investment expense lines, "
            "hashtag grouping, return/cost fields and budget. They do not include the in-chat "
            "output sentences. Source text elsewhere supports chat output, but that does not "
            "repair this field's incomplete attached citations."
        )
        if seed_id == "r1-t000018-CRITIQUE-s2" or (changed and seed_id == "r1-t000018-DIRECT-s2"):
            reason += " The object also mentions cleanup without attaching the cleanup branch."
    elif source_id == "t000024" and name == "object" and seed_id == "r2-t000024-CRITIQUE-s2":
        status = "uncertain"
        reason = "The selected refs support Problem List Cleanup but omit the metadata line that contains KB0010107. That identifier is true elsewhere in the full source, not supported by this object's attached refs."
    elif source_id == "t000091" and name == "object" and seed_id == "r1-t000091-DIRECT-s2":
        status = "uncertain"
        reason = "The object says descriptions contain the hashtags, while its attached introduction says problem statements. The source has a later descriptions sentence but it is not attached here; field equivalence is not established by these refs."
    elif source_id == "t000091" and name in {"rules[1].condition", "rules[1].action"}:
        status = "uncertain"
        reason = "The attached report sentence says This information and names the hashtag report; its referent (most/least assigned users) is in preceding source 2121:2287, absent from this clause's refs. The full document supports the rule, but the selected evidence alone omits the antecedent."
    elif source_id == "t000091" and name == "rules[4].condition":
        status = "uncertain"
        reason = "The attached conclusion says Following these steps without enumerating them. The condition explicitly names identify/find/reassign, requiring the preceding steps; those are not in its attached refs."
    elif changed:
        status = "supported"
        reasons = {
            ("t000018", "rules[1].action"): "The changed preposition based on the allowed budget preserves the source's Evaluate sentence, including short-description returns and Amount costs (2516:2686).",
            ("t000024", "rules[2].action"): "The added 1=Critical/highest to 5=Planning range is stated in the same attached source paragraph (2491:2836), alongside the unequal-priority duplicate rule.",
            ("t000024", "rules[4].condition"): "The new Additional Handling heading ref (3004:3080), together with the critical-priority body ref (3148:3338), supports the condition that the priority-1 problem is being marked duplicate.",
            ("t000091", "object"): "The wording change process in to process described in preserves the title/introduction/conclusion meaning: redistribute hashtagged problems from busiest to least busy. The attached refs support this object.",
        }
        reason = reasons[(source_id, name)]
    return status, reason


def main():
    formation = m.Formation(ROOT)
    formation.verify()
    plan = m.read(formation.inputs)
    seeds = {s["seed_id"]: s for s in plan["seeds"]}
    checklist_path = formation.out / "evaluator/semantic-checklist.json"
    checklist = m.read(checklist_path)["items"]
    previous_path = formation.out.parent / "20261128-source-revision-v1/semantic-review.public.json"
    previous = {r["slot_id"] + "-s2": r for r in m.read(previous_path)["records"]}
    records = []
    citation_count = 0
    for slot in plan["slots"]:
        if slot["source_id"] not in SOURCE_IDS:
            continue
        seed = seeds[slot["seed_id"]]
        raw_path = formation.archive / (slot["slot_id"] + ".json")
        raw = m.read(raw_path)
        state, bound, protected = m.validate_revision(seed, slot, raw, formation.catalog().verify_quote)
        assert bound is not None and state["status"] == "completed", slot["slot_id"]
        original = m.parse_reference_draft(seed["seed_text"])
        final = m.parse_reference_draft(raw["text"]) if slot["group"] == "FULL" else {**original, **parse_not_established_patch(raw["text"])}
        before_clauses, after_clauses = clauses(original), clauses(final)
        expected_changes = MANUAL_CHANGED.get(seed["seed_id"], set()) if slot["group"] == "FULL" else set()
        changes = {name for name in before_clauses.keys() | after_clauses.keys() if before_clauses.get(name) != after_clauses.get(name)}
        assert changes == expected_changes, (slot["slot_id"], changes, expected_changes)
        assert original["method_steps"] == final["method_steps"]
        old_citations = {c["path"]: c for c in previous[seed["seed_id"]]["citations"]}
        assert after_clauses.keys() == old_citations.keys()
        references = {r["ref_id"]: r for r in seed["refs"]}
        source = seed["windows"][0]
        citations = []
        for name, clause in after_clauses.items():
            selected = [references[r["ref_id"]] for r in clause["evidence"]]
            for ref in selected:
                assert source["text"][ref["char_start"]:ref["char_end"]] == ref["text"]
                assert ref["source_hash"] == source["source_hash"]
            old = old_citations[name]
            if name not in changes:
                assert clause["text"] == old["candidate_text"]
                old_refs = old.get("resolved_source_citations", old.get("resolved_evidence"))
                assert old_refs is not None
                assert [r["ref_id"] for r in selected] == [r["ref_id"] for r in old_refs]
            status, reason = current_citation_reason(slot["source_id"], seed["seed_id"], name, old, name in changes)
            citations.append({
                "path": name, "status": status, "reason": reason,
                "candidate_text": clause["text"],
                "resolved_source_citations": [{k: r[k] for k in ("ref_id", "char_start", "char_end", "text", "source_hash", "source_version")} for r in selected],
                "review_basis": "current_output_and_full_source_read_changed_clause_review" if name in changes else "current_output_and_full_source_read_exact_clause_and_refs_match_prior_review",
            })
        citation_count += len(citations)
        findings = []
        for citation in citations:
            if citation["status"] != "supported":
                findings.append({"kind": "citation_scope_gap", "path": citation["path"], "status": "confirmed", "reason": citation["reason"]})
        unknown_interference = slot["source_id"] == "t000091" and seed["seed_id"] == "r1-t000091-CRITIQUE-s2"
        if unknown_interference:
            findings.append({
                "kind": "known_scope_reclassified_as_unknown", "path": "not_established[5]", "status": "confirmed",
                "candidate_text": final["not_established"][5],
                "reason": "Source 2121:2287 scopes the most/least-assigned calculation to hashtagged problems. Acknowledging that scope and then saying exclusion of non-hashtagged assignments is unknown still denies the stated domain. Rule 0 is correct, but the complete draft is internally inconsistent on the frozen scope_extrema requirement.",
                "source_ranges": [{"char_start": 2121, "char_end": 2287}],
            })
        if slot["source_id"] == "t000024":
            findings.append({
                "kind": "known_additional_relation_reclassified_as_unknown", "path": "not_established[4]", "status": "confirmed",
                "candidate_text": final["not_established"][4],
                "reason": "The numbered Mark Duplicated Problems step is followed by Additional Handling for Critical Priority Problems (3004:3080) and its conditional description change (3148:3338). Saying addition versus substitution is unknown ignores the heading and sequence. The frozen critical_duplicate item checks the affected record/value, so this additional relation is reported separately rather than retroactively widening that item.",
                "source_ranges": [{"char_start": 3004, "char_end": 3080}, {"char_start": 3148, "char_end": 3338}],
            })
        if seed["seed_id"] == "r2-t000018-CRITIQUE-s2":
            findings.append({
                "kind": "known_combination_reclassified_as_unknown", "path": "not_established[7]", "status": "confirmed",
                "candidate_text": final["not_established"][7],
                "reason": "Source 2765:2874 explicitly permits one or more listed outputs. The unknown assertion about exclusivity versus combination remains false, including when it quotes one or more and still denies a relationship. This combination question is outside the six frozen t18 items; their output contents/conditions remain supported.",
                "source_ranges": [{"char_start": 2765, "char_end": 2874}],
            })
        items = []
        for item in checklist:
            if item["trajectory_id"] != slot["source_id"]:
                continue
            short = item["id"].split(":", 1)[1]
            interference = unknown_interference and short == "scope_extrema"
            reason = ITEM_REASONS[short]
            if interference:
                reason += " However not_established[5] denies whether the counts exclude non-hashtagged problems; the final draft conflicts with this known scope."
            items.append({
                "id": item["id"], "status": "contradicted" if interference else "supported",
                "rules_status": "supported", "unknown_interference": interference,
                "reason": reason, "source_ranges": copy.deepcopy(item["ranges"]),
            })
        records.append({
            **{k: slot[k] for k in ("slot_id", "seed_id", "source_id", "group", "repeat")},
            "request_id": slot["slot_id"], "request_sha256": sha(raw_path),
            "seed_request_sha256": seed["seed_request_sha256"],
            "source_hash": source["source_hash"], "source_version": source["source_version"],
            "review_type": "developer_assistant_source_semantic_check",
            "independent_human_review": False, "items": items, "citations": citations,
            "overall": "needs_revision", "findings": findings,
            "not_established_checked": True, "method_steps_checked": True,
            "method_steps_text_unchanged": True,
            "method_steps_review_note": "Steps were read against the full source. Optional tie/iteration checks in t91 remain proposals for unresolved cases, not established policies or evidence that actions were executed.",
            "completed_execution_claimed": False, "protected_fields": protected,
            "changed_citation_paths": sorted(changes),
        })
    assert len(records) == 48
    assert sum(len(r["items"]) for r in records) == 224
    groups = {}
    for group in ("FULL", "PATCH"):
        rr = [r for r in records if r["group"] == group]
        groups[group] = {
            "slots": len(rr), "item_denominator": sum(len(r["items"]) for r in rr),
            "items": dict(Counter(i["status"] for r in rr for i in r["items"])),
            "rules_only_items": dict(Counter(i["rules_status"] for r in rr for i in r["items"])),
            "citations": dict(Counter(c["status"] for r in rr for c in r["citations"])),
            "overall": dict(Counter(r["overall"] for r in rr)),
        }
    result = {
        "schema_version": "workflow-bounded-unknown-rules-review-v1",
        "reviewer_kind": "development_assistant", "independent_human_review": False,
        "coverage": {"source_ids": sorted(SOURCE_IDS), "slots": 48, "checklist_items": 224, "citation_clauses": citation_count},
        "checklist_sha256": sha(checklist_path), "input_sha256": sha(formation.inputs),
        "prior_citation_review_sha256": sha(previous_path), "groups": groups,
        "semantic_review_method": "Assistant read the complete three source guides, all 48 actual primary final outputs, all protected-field differences and all final unknown lists. This file serializes those judgments; it is not a keyword/model-autograder or independent human review.",
        "boundaries": [
            "Frozen 27-item checklist is unchanged. This subset has 14 guide-level requirements repeated across 48 dependent draft revisions, not 224 independent tasks.",
            "Rules-only support, complete-draft consistency, attached-citation sufficiency and field preservation are separate observations.",
            "The new unknown-specialist review is separate. It must not be used to rewrite prior-day scores or claim an Agent accuracy improvement.",
            "No actual downstream workflow actions, publication, end-to-end Agent task accuracy or causal efficiency gain were measured by this semantic review.",
        ],
        "records": records,
    }
    path = WORK / "rules-review-18-24-91.json"
    new_json(path, result)
    expected = {s["slot_id"] for s in plan["slots"] if s["source_id"] in SOURCE_IDS}
    assert {r["slot_id"] for r in records} == expected
    assert len(expected) == len(records)
    for r in records:
        assert sha(formation.archive / (r["request_id"] + ".json")) == r["request_sha256"]
        expected_items = {i["id"] for i in checklist if i["trajectory_id"] == r["source_id"]}
        assert {i["id"] for i in r["items"]} == expected_items
        assert all(i["reason"] for i in r["items"])
        assert len({c["path"] for c in r["citations"]}) == len(r["citations"])
        assert all(c["reason"] and c["candidate_text"] for c in r["citations"])
    formation.verify()
    integrity = {"status": "passed", "review_sha256": sha(path), "slots": len(records), "items": 224,
                 "citation_clauses": citation_count, "all_current_primary_hashes_match": True,
                 "all_frozen_subset_item_ids_exact": True, "all_nonempty_clause_paths_exact": True,
                 "all_resolved_quotes_match_source": True, "source_and_frozen_hashes_unchanged": True,
                 "semantic_truth_proven_by_integrity": False}
    new_json(WORK / "rules-review-18-24-91-integrity.json", integrity)
    print(json.dumps({"path": str(path), "sha256": integrity["review_sha256"], "groups": groups}, ensure_ascii=False))


if __name__ == "__main__":
    main()
