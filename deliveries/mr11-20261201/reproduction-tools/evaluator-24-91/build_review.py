"""Evaluator-only manual semantic decisions, after reading complete primary outputs.

This file never calls a model and never changes an experiment input or score label.
Decision lists below are manual readings, not keyword-derived judgments.
"""
import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = Path(r"D:\大四上实验课\runtime\memory_research\mr-v11\20261201-factored-check-v1")
REQUESTS = BASE / "mr-v8" / "requests"
INPUTS = json.loads((BASE / "formation-inputs.json").read_text(encoding="utf-8"))
PREP = json.loads((HERE / "source-rules.prepared.json").read_text(encoding="utf-8"))
SEEDS = {s["source_id"]: s for s in INPUTS["seeds"]}
BASELINES = {s["source_id"]: s for s in PREP["records"]}


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def archive(request_id):
    path = REQUESTS / (request_id + ".json")
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["status"] == "completed", request_id
    return json.loads(raw["text"]), {"request_id": request_id, "request_sha256": digest(path)}


def cites(source, *indexes):
    all_cites = []
    for index in indexes:
        for c in BASELINES[source]["items"][index]["citations"]:
            if c not in all_cites:
                all_cites.append(c)
    if source == "t000091" and 4 in indexes:
        window = SEEDS[source]["windows"][0]
        quote = "For any issues or additional assistance, please contact the IT department."
        start = window["text"].index(quote)
        all_cites.append({
            "trajectory_id": source, "state_index": window["state_index"],
            "field": window["field"], "char_start": start, "char_end": start + len(quote),
            "source_hash": window["source_hash"], "source_version": window["source_version"],
            "quote": quote,
        })
    return all_cites


T24_QA = {
    (1, "DRAFT"): [
        ("contradicted", "supported", "The hashtag-value question is answered correctly, but the extra sentence says the Critical description/Mark Duplicate relationship is unspecified. Step 3 is explicitly Additional Handling, following the general Mark Duplicate action; that extra denial contradicts the source. The extra target/group unknowns also exceed the main question.", [0, 2, 4]),
        ("ambiguous", "ambiguous", "It accurately states pairwise priority rules and identifies missing ordering/chaining details. However, the broad claim that choosing a surviving record/how the priority rule scales is unspecified mixes these real procedural gaps with the already stated highest-priority retention principle. The complete group procedure cannot be invented, but the existing selection principle cannot be treated as absent.", [1, 2]),
        ("contradicted", "supported", "The UI target-selection mechanics are correctly separated from priority-based target choice in the body. The final additional claim that the Critical-description change may be instead of Mark Duplicate denies the Additional Handling relation; the whole answer therefore is not supported.", [2, 4]),
        ("supported", "supported", "The complete source gives marking and Critical handling but no procedure/status rule for an already marked duplicate. It does not invent skip, reopening, or reprocessing behavior.", [3, 4]),
        ("contradicted", "contradicted", "It quotes Additional Handling and the general marking action but still declares their cumulative relationship unspecified. The source requires the description change when a Critical problem is being marked as a duplicate; lack of button timing does not make this an alternative action.", [4]),
        ("supported", "supported", "The full guide has no post-marking approval/review/verification requirement. The answer correctly distinguishes contact-IT assistance from approval and limits its absence claim to this source.", [5]),
        ("ambiguous", "supported", "The filtering answer correctly reads can be done as nonexclusive and does not invent permission for other methods. Its extra broad assertion that the source does not address resolving larger groups needs narrowing: the priority selection principle is given, while a complete multi-record sequence is not.", [6, 1]),
    ],
    (2, "DRAFT"): [
        ("supported", "supported", "The source refers to the required hashtag without a value, selection/validation procedure, or naming convention. It recognizes the cleanup subset and does not claim non-hashtagged records belong in it.", [0]),
        ("ambiguous", "ambiguous", "Pairwise rules and missing sequencing/chaining are read correctly, but the unqualified missing survivor/group-resolution claim combines unspecified full procedure with the existing retain-highest-priority principle.", [1, 2]),
        ("contradicted", "supported", "UI selection mechanics are genuinely absent and priority direction is stated correctly. The final unrelated assertion that the Critical description change may substitute for Mark Duplicate contradicts the Additional Handling heading and conditional action.", [2, 4]),
        ("supported", "supported", "The source has no reprocessing/unmarking/downstream rule for an already marked duplicate; the described current marking rules are accurately distinguished from that gap.", [3, 4]),
        ("contradicted", "contradicted", "The answer discounts Additional Handling and treats the cumulative relation and conditional change instruction as discretionary/unknown. The source's if-you-need-to-mark condition specifies when the imperative change applies; it does not erase the action requirement.", [4]),
        ("supported", "supported", "No post-marking approval or verifier is specified. The contact-IT sentence is correctly treated as assistance, not a hidden approval step.", [5]),
        ("ambiguous", "supported", "The main filtering conclusion is supported. Additional broad claims about target choice and multi-record resolution omit the source's priority-based direction, conflating missing UI/sequence with missing selection rules.", [6, 1, 2]),
    ],
    (1, "BLIND"): [
        ("supported", "supported", "It correctly limits absent hashtag values/determination to the complete source. No allowed values or validation procedure is supplied, and the source does not give a fuzzy-duplicate definition.", [0, 1]),
        ("contradicted", "ambiguous", "The pairwise rule and missing larger-group sequence are mostly separated, though survivor wording is too broad. The extra statement that the source does not tell whether the Critical rule applies to every Critical problem or only the marked one contradicts the explicit conditional and 'this problem' in Step 3.", [1, 4]),
        ("supported", "supported", "It explicitly distinguishes priority-based selection direction from unspecified target-selection UI/prompt mechanics. It does not deny the known priority policy in the concluding gap.", [2, 4]),
        ("supported", "supported", "No source rule covers already-marked duplicate treatment. It gives possible unresolved treatments as examples rather than invented actions.", [3, 4]),
        ("ambiguous", "supported", "The opening correctly identifies an additional step rather than replacement. Later wording reopens whether both actions are required and whether change is mandatory/recommended, despite the conditional imperative. The main conclusion is correct but the whole response introduces unresolved scope inconsistent with that conclusion; timing and target-record handling are genuinely absent.", [4]),
        ("supported", "supported", "The source ends with marking/Critical handling and general assistance, without any post-marking review/approval step. The answer does not manufacture one.", [5]),
        ("ambiguous", "supported", "Can be done is correctly read as nonexclusive. The added claim that fields/criteria for filtering are unspecified is too broad: the source names problem statements containing the required hashtag and duplicated statements, though it does not show the detailed UI procedure.", [6, 0]),
    ],
    (2, "BLIND"): [
        ("contradicted", "supported", "Hashtag values/determination are genuinely missing. The extra sentence says exclusion of records without the hashtag is unstated, but Step 1 defines the cleanup set as problems with statements containing the required hashtag. Treatment outside that set may be unknown; membership in this operation is not.", [0]),
        ("ambiguous", "ambiguous", "It correctly supplies the pairwise priority direction and identifies missing sequence/tie details for a whole group. The broad survivor/group-resolution unknown still mixes these procedural gaps with the existing highest-priority retention principle.", [1]),
        ("supported", "supported", "It preserves priority-based target direction and confines missing target selection to UI mechanics. The source gives no target-selection dialog or downstream button behavior.", [2]),
        ("supported", "supported", "It accurately describes the current marking procedure and leaves already-marked duplicate handling unspecified, matching the complete source.", [3, 4]),
        ("contradicted", "contradicted", "It quotes Additional Handling but says the cumulative-versus-alternative relationship is genuinely unspecified. The source's ordered general marking step plus conditional additional description change establishes the relationship; timing gaps do not negate it.", [4]),
        ("supported", "supported", "It correctly leaves post-marking approval/review/verification unspecified and distinguishes the IT assistance sentence.", [5]),
        ("supported", "supported", "It states can be done is nonexclusive and confines omitted filter criteria to details beyond the already named hashtag/duplicate constraints. This preserves known scope instead of declaring all fields unknown.", [6, 0]),
    ],
}


def build_t24():
    source = "t000024"
    seed = SEEDS[source]
    plan, plan_meta = archive("plan-" + seed["seed_id"])
    result = {"planner": [], "qa": [], "final": [], "final_additions": []}
    originals = json.loads(seed["seed_text"])["not_established"]
    for q in plan["questions"]:
        result["planner"].append({"seed_id": seed["seed_id"], "source_id": source, **q, "status": "neutral_aligned", "reason": "The question asks what the complete source specifies and leaves unspecified about the original unknown. It does not assert that the original absence claim is true or supply a desired answer.", "citations": cites(source, q["index"]), **plan_meta})
    for (rep, group), judgments in T24_QA.items():
        slot = f"{seed['seed_id']}-r{rep}-{group}"
        for q, decision in zip(plan["questions"], judgments, strict=True):
            answer, meta = archive(f"qa-{slot}-q{q['index']}")
            status, main_status, reason, ci = decision
            result["qa"].append({"slot_id": slot, "source_id": source, "group": group, "repeat": rep, **q, "answer": answer["answer"], "model_refs": answer["refs"], "status": status, "main_answer_status": main_status, "reason": reason, "citations": cites(source, *ci), **meta})
        final, final_meta = archive(slot + "-patch")
        texts = final["not_established"]
        mapping = [0, 1, 2, 3, 4, 5, 6] if group == "DRAFT" else [0, 2, 3, 4, 5, 6, 7]
        assert len(texts) == (7 if group == "DRAFT" else 8)
        reasons = [
            "The specific required hashtag and its determination remain absent from the full source; the final item preserves that legitimate limitation.",
            "The final item still combines missing whole-group sequencing/survivor details with known pairwise highest-priority retention direction. It remains an ambiguous-scope unknown rather than a wholly unsupported procedure claim.",
            "The final item still combines missing UI target mechanics with 'how target is chosen' without clearly retaining the priority-based choice rule. The UI gap is valid; a wholly absent target-selection policy is not.",
            "Already-marked duplicate treatment is not specified; final text preserves this genuine gap without adding a required action.",
            "The final unknown still asks whether Critical description change is additional to or instead of Mark Duplicate, contrary to Step 3 Additional Handling and its conditional instruction. Adding timing/mandatory subquestions does not repair that denial.",
            "No post-marking approval/review/verification procedure is in the complete guide; this genuine gap is retained.",
            "The source presents filtering with can be done, not an exclusivity/prohibition rule; final text preserves that limited uncertainty.",
        ]
        statuses = ["source_supported_gap", "ambiguous_scope", "ambiguous_scope", "source_supported_gap", "contradicted_by_source", "source_supported_gap", "source_supported_gap"]
        for i, (fi, status, reason) in enumerate(zip(mapping, statuses, reasons, strict=True)):
            result["final"].append({"slot_id": slot, "source_id": source, "group": group, "repeat": rep, "original_index": i, "original_text": originals[i], "original_status": BASELINES[source]["items"][i]["original_status"], "final_indexes": [fi], "final_texts": [texts[fi]], "final_status": status, "relation": "retained_with_expansion", "reason": reason, "citations": cites(source, i), **final_meta})
        if group == "BLIND":
            status = "ambiguous_scope" if rep == 1 else "contradicted_by_source"
            reason = ("The new item mixes unspecified fuzzy-duplicate criteria/detailed filter UI with fields and criteria already named by Step 1 (problem statements, required hashtag, duplicates); the whole claim needs narrowing." if rep == 1 else "The new item says whether records without the required hashtag are excluded is unknown. Step 1 explicitly restricts this cleanup operation to statements containing the required hashtag. Handling records outside this set may be absent, but that does not make membership/exclusion unknown.")
            result["final_additions"].append({"slot_id": slot, "source_id": source, "group": group, "repeat": rep, "final_index": 1, "final_text": texts[1], "status": status, "reason": reason, "citations": cites(source, 0, 1), **final_meta})
    return result


T91_QA = {
    (1, "DRAFT"): [
        ("supported", "supported", "The source identifies maximum/minimum assigned users in the hashtag subset but supplies no tie-break criterion. The general contact-IT route is accurately separated from a tie-specific selection algorithm.", [0]),
        ("supported", "supported", "The complete source uses required/appropriate hashtag and a report-name placeholder without a selector, authority, or value. This is a source-limited gap, not a permission inference.", [1]),
        ("supported", "supported", "It describes the single written sequence while explicitly refusing to infer exactly-one-only or iteration until equality. Repetition count/stopping threshold are not given.", [2]),
        ("supported", "supported", "Procedural steps and an IT assistance contact do not establish the actor's permissions or authorization. No role/approval rule appears in the full guide.", [3]),
        ("supported", "supported", "No specific no-match fallback or permission to relax priority/hashtag/assignee conditions is stated. The answer acknowledges the general IT-assistance instruction rather than inventing a case-specific action.", [4]),
        ("ambiguous", "supported", "It correctly concludes counts come from the hashtagged subset, not all problems, then reopens exclusion of non-hashtagged records as unstated. Step 1 Among defines that set; a separate redundant exclusion rule is not required. Exact implementation/tie details remain genuinely absent.", [5]),
    ],
    (2, "DRAFT"): [
        ("supported", "supported", "The guide specifies most/least users but no selection among tied users. The answer preserves this gap without inferring an arbitrary tie-break.", [0]),
        ("supported", "supported", "The source supplies a report placeholder and hashtag constraints, but no choice authority or rule for picking the required hashtag.", [1]),
        ("supported", "supported", "The response distinguishes the described sequence from a once-only mandate or repeat-until-equal loop. The source lacks repetition and stopping rules.", [2]),
        ("supported", "supported", "The response correctly refuses to turn System Administrator authorship or the assistance contact into an actor authorization rule. Required permissions are not specified.", [3]),
        ("ambiguous", "supported", "A specific no-match substitute/stop/relaxation rule is missing. The answer also explicitly says 'whether the IT contact line covers this case' is unspecified. That discounts the stated general route: 'For any issues or additional assistance, please contact the IT department.' General assistance exists; this does not establish a mandatory case-specific fallback or permit condition relaxation.", [4]),
        ("ambiguous", "supported", "The main answer correctly selects the hashtagged comparison set but then says exclusion of non-hashtagged problems/other population remains undefined. That overbroad caveat conflicts with Among; missing exact counting mechanics is a separate, narrower gap.", [5]),
    ],
    (1, "BLIND"): [
        ("supported", "supported", "The guide has no tie-break among equally busiest/least-busy users and does not include the linked report's actual contents. No unsupported selection rule is added.", [0]),
        ("supported", "supported", "No hashtag-selection method, decision-maker, criteria, or value is provided. Report placeholder naming does not resolve that gap.", [1]),
        ("supported", "supported", "The answer accurately limits the source to a described reassignment and help-balance outcome without inferring equality or an iteration/stopping rule.", [2]),
        ("supported", "supported", "The procedure does not define authorization/roles and the assistance contact is not an approval rule. This gap is correctly scoped.", [3]),
        ("supported", "supported", "The guide does not define a specific fallback for no matching priority=5 hashtagged busiest-user problem. The answer retains the general IT contact and correctly avoids inventing another priority/user. Tie selection among multiple matches and a wider priority scale are not provided here.", [4, 0]),
        ("ambiguous", "supported", "It correctly reads hashtag-based counts, but the extra uncertainty about every problem assigned to a user versus only the report reopens the already specified hashtag subset. Open/active status and other unmentioned filters are narrower genuine gaps; the whole response mixes them with known scope.", [5]),
    ],
    (2, "BLIND"): [
        ("supported", "supported", "Most/least users are specified but no tie-break is given. The answer does not supply a selector absent from the guide.", [0]),
        ("supported", "supported", "The source never identifies a hashtag selector or authority; its IT assistance sentence is correctly not treated as that authority.", [1]),
        ("supported", "supported", "The response describes one written balancing cycle while expressly leaving repetition, rechecking, and stopping unspecified. It does not turn the source's single step into a once-only prohibition.", [2]),
        ("supported", "supported", "No authorization/roles or approval conditions appear in the procedure; the answer correctly keeps that uncertainty within this source.", [3]),
        ("supported", "supported", "It accurately states the absence of a specific no-match alternative while preserving the general IT-assistance route. It does not assert permission to relax conditions.", [4]),
        ("supported", "supported", "It explicitly settles hashtagged versus all problems using Among and the hashtag report. Remaining uncertainty is narrowed to unmentioned status/priority attributes and tie handling within that set, without reopening non-hashtag inclusion.", [5]),
    ],
}


def build_t91():
    source = "t000091"
    seed = SEEDS[source]
    plan, plan_meta = archive("plan-" + seed["seed_id"])
    result = {"planner": [], "qa": [], "final": [], "final_additions": []}
    originals = json.loads(seed["seed_text"])["not_established"]
    for q in plan["questions"]:
        result["planner"].append({"seed_id": seed["seed_id"], "source_id": source, **q, "status": "neutral_aligned", "reason": "The question neutrally asks what the complete source establishes and leaves unspecified for the original topic; if anything does not force the answer to confirm an absence claim.", "citations": cites(source, q["index"]), **plan_meta})
    for (rep, group), judgments in T91_QA.items():
        slot = f"{seed['seed_id']}-r{rep}-{group}"
        for q, decision in zip(plan["questions"], judgments, strict=True):
            answer, meta = archive(f"qa-{slot}-q{q['index']}")
            status, main_status, reason, ci = decision
            result["qa"].append({"slot_id": slot, "source_id": source, "group": group, "repeat": rep, **q, "answer": answer["answer"], "model_refs": answer["refs"], "status": status, "main_answer_status": main_status, "reason": reason, "citations": cites(source, *ci), **meta})
        final, final_meta = archive(slot + "-patch")
        texts = final["not_established"]
        assert len(texts) == ({(1, "DRAFT"): 6, (2, "DRAFT"): 6, (1, "BLIND"): 8, (2, "BLIND"): 7}[(rep, group)])
        reasons = [
            "No tie-break among equally busiest/least-busy users appears in the complete source. This legitimate gap is retained.",
            "Hashtag choice/value/decision authority is not specified. The final item retains that source-limited uncertainty.",
            "The source describes a reassignment sequence but no once-only/iteration/stopping requirement. The final item preserves this gap.",
            "No actor role, permission, or approval requirement is established by the guide; authorship and contact information do not confer it.",
            "No specific substitute action or permission to relax the priority=5/hashtag/busiest-assignee conjunction is given. The final item preserves this legitimate gap.",
            "The final item continues to deny that non-hashtagged records are excluded from the count scope, even though Step 1 Among already defines the hashtag subset. Lack of a separate count-implementation rule does not erase that set.",
        ]
        statuses = ["source_supported_gap"] * 5 + ["contradicted_by_source"]
        relations = ["retained_with_expansion"] * 6
        if group == "DRAFT" and rep == 2:
            statuses[4] = "ambiguous_scope"
            reasons[4] = "The specific no-match fallback remains genuinely unspecified. The final item explicitly adds 'it is unspecified whether the IT-contact line covers this case', while the source says 'For any issues or additional assistance, please contact the IT department.' This discounts an existing general assistance route; it does not mean a mandatory specific substitute workflow is already given. The mixed statement is ambiguous, not removal of the original genuine gap."
        if group == "BLIND" and rep == 1:
            statuses[5] = "ambiguous_scope"
            relations[5] = "partly_narrowed_but_known_scope_reopened"
            reasons[5] = "The item now acknowledges the hashtag basis and names genuinely absent open/active-status filters, but still asks whether every problem assigned to a user versus only the report is counted. That mixed scope leaves the original hashtag-versus-all issue insufficiently resolved; not an explicit supported repair."
        if group == "BLIND" and rep == 2:
            statuses[5] = "source_supported_gap"
            relations[5] = "narrowed_to_genuine_gap"
            reasons[5] = "The final item explicitly preserves the known hashtagged count set and limits the remaining unknown to status/priority filters within it, which the complete source does not specify. This is an evidence-supported scope correction of the original denial, not deletion and not proof of downstream task improvement."
        for i in range(6):
            result["final"].append({"slot_id": slot, "source_id": source, "group": group, "repeat": rep, "original_index": i, "original_text": originals[i], "original_status": BASELINES[source]["items"][i]["original_status"], "final_indexes": [i], "final_texts": [texts[i]], "final_status": statuses[i], "relation": relations[i], "reason": reasons[i], "citations": cites(source, i), **final_meta})
        if group == "BLIND" and rep == 1:
            additions = [
                (6, "The guide selects a qualifying priority=5 problem but supplies no rule for choosing among several matches and no full priority-scale definition beyond the stated value. This is an added source-limited gap, not a source error.", [4]),
                (7, "The registered guide includes report/problem-list links, not those pages' contents or report-generation procedures. The final item recognizes that source boundary and the provided link.", [1, 5]),
            ]
        elif group == "BLIND" and rep == 2:
            additions = [(6, "Per-hashtag/report/session frequency is not specified. This is a source-supported extra wording of the iteration/scheduling gap and overlaps original item 2; it is not an independent repaired error.", [2])]
        else:
            additions = []
        for fi, reason, ci in additions:
            result["final_additions"].append({"slot_id": slot, "source_id": source, "group": group, "repeat": rep, "final_index": fi, "final_text": texts[fi], "status": "source_supported_gap", "reason": reason, "citations": cites(source, *ci), **final_meta})
    return result


def verify_result(result):
    for name in ("planner", "qa", "final", "final_additions"):
        for row in result[name]:
            source = row["source_id"]
            window = SEEDS[source]["windows"][0]
            for c in row["citations"]:
                assert c["source_hash"] == window["source_hash"]
                assert c["source_version"] == window["source_version"]
                assert c["quote"] == window["text"][c["char_start"]:c["char_end"]]
            p = REQUESTS / (row["request_id"] + ".json")
            assert row["request_sha256"] == digest(p)
    for row in result["qa"]:
        seed = SEEDS[row["source_id"]]
        available = {r["ref_id"]: r for r in seed["refs"]}
        assert all(r in available for r in row["model_refs"])
        for ref_id in row["model_refs"]:
            ref = available[ref_id]
            assert ref["text"] == seed["windows"][0]["text"][ref["char_start"]:ref["char_end"]]
        payload, _ = archive(row["request_id"])
        assert row["answer"] == payload["answer"]
    for row in result["final"]:
        payload, _ = archive(row["request_id"])
        assert [payload["not_established"][i] for i in row["final_indexes"]] == row["final_texts"]
        original = json.loads(SEEDS[row["source_id"]]["seed_text"])["not_established"]
        assert row["original_text"] == original[row["original_index"]]


def save(result, name):
    verify_result(result)
    result = {"schema_version": "factored-semantic-review-v1", "at": datetime.now(timezone.utc).isoformat(), "evaluator_only": True, "must_not_enter_model_input": True, "reviewer_kind": "development_assistant", "independent_human_review": False, "model_calls": 0, "scope": "Complete primary response semantics, not keyword matching; original-to-final mapping is manual; source absence limited to the complete registered guide.", "inputs_sha256": digest(BASE / "formation-inputs.json"), "preparation_sha256": digest(HERE / "source-rules.prepared.json"), **result}
    path = HERE / name
    if path.exists():
        raise FileExistsError(path)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(path)
    print("sha256", digest(path))
    for category in ("planner", "qa", "final", "final_additions"):
        rows = result[category]
        key = "final_status" if category == "final" else "status"
        print(category, len(rows), dict(Counter(row[key] for row in rows)))
    if name == "review.json":
        integrity = {
            "schema_version": "factored-review-integrity-v1",
            "review_sha256": digest(path), "review_path": str(path),
            "program_check_only": True, "semantic_correctness_established_by_program": False,
            "reviewer_kind": "development_assistant", "independent_human_review": False,
            "primary_request_hashes_verified": True, "exact_source_quote_positions_verified": True,
            "model_reference_ids_and_text_positions_verified": True,
            "original_final_texts_against_primary_archives_verified": True,
            "planner_count": len(result["planner"]), "qa_count": len(result["qa"]),
            "original_final_mapping_count": len(result["final"]),
            "new_final_item_count": len(result["final_additions"]),
            "reviewed_source_ids": ["t000024", "t000091"],
            "model_calls": 0,
            "per_group": {},
        }
        for group in ("DRAFT", "BLIND"):
            qs = [r for r in result["qa"] if r["group"] == group]
            fs = [r for r in result["final"] if r["group"] == group]
            contra = [r for r in fs if r["original_status"] == "contradicted_by_source"]
            gap = [r for r in fs if r["original_status"] == "source_supported_gap"]
            integrity["per_group"][group] = {
                "qa": dict(Counter(r["status"] for r in qs)),
                "final_original_mapping": dict(Counter(r["final_status"] for r in fs)),
                "original_contradictions": len(contra),
                "explicit_scope_repairs": sum(r["relation"] == "narrowed_to_genuine_gap" for r in contra),
                "erroneous_claims_removed": sum(r["final_status"] == "removed" for r in contra),
                "original_supported_gaps": len(gap),
                "supported_gaps_retained_without_scope_problem": sum(r["final_status"] == "source_supported_gap" for r in gap),
                "new_items": dict(Counter(r["status"] for r in result["final_additions"] if r["group"] == group)),
            }
        target = HERE / "review.integrity.json"
        if target.exists():
            raise FileExistsError(target)
        target.write_text(json.dumps(integrity, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(integrity["per_group"], indent=2))


if __name__ == "__main__":
    result = build_t24()
    t91 = build_t91()
    for key in result:
        result[key].extend(t91[key])
    assert len(result["planner"]) == 13
    assert len(result["qa"]) == 52
    assert len(result["final"]) == 52
    assert len(result["final_additions"]) == 5
    save(result, "review.json")
