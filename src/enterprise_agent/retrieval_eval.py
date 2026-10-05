"""Evaluator-only retrieval measurements; labels never enter the evidence index."""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from enterprise_agent import PROJECT_ROOT

MODES = ("bm25", "bge", "rrf")
KS = (1, 3, 5, 8)

DENOMINATOR = (
    "Recall_complete 的分母是可回答题人工标注的支持证据区间总数，分子是前 k 个结果的原文行区间并集完整覆盖的支持区间数。"
    "Recall_overlap 仅要求同文档同页至少有一行重叠，不能代表已获得完整表头、单位与上下文。"
    "all_evidence_complete 的分母是可回答题数，分子是所有支持区间都完整覆盖的题数。"
    "没有正支持证据的不可回答题不计入 Recall 分母，另报返回结果数。"
    "macro 按题平均，group_macro 再按改写/事实组平均，减少同组题目数量影响。"
    "这些标注只列出支持标准答案的证据，不穷尽全部相关片段；不以未标注片段直接判错误，不报告不可靠的 Precision。"
    "检索范围遵守题目已有的 doc_ids；全部测试年报正常入索引，标准答案和支持证据标签只供此评估器读取。"
)


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_labels(root, split):
    path = Path(root) / "data/evaluation/annotations.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    return [row for row in rows if row["split"] == split]


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def span_coverage(support, results):
    """Union actual main line spans. Metadata/snippets alone are not answer labels."""
    start, end = int(support["line_start"]), int(support["line_end"])
    intervals = []
    for item in results:
        if item.get("doc_id") != support["doc_id"] or item.get("pdf_page") != support["pdf_page"]:
            continue
        left, right = max(start, item["line_start"]), min(end, item["line_end"])
        if left <= right:
            intervals.append((left, right))
    cursor = start
    for left, right in sorted(intervals):
        if left > cursor:
            break
        cursor = max(cursor, right + 1)
    return {"complete": cursor > end, "overlap": bool(intervals)}


def score_ranking(annotation, ranked, k):
    supports = annotation.get("supporting_evidence", []) if annotation["answerable"] else []
    coverage = [span_coverage(support, ranked[:k]) for support in supports]
    complete = sum(item["complete"] for item in coverage)
    overlap = sum(item["overlap"] for item in coverage)
    denominator = len(supports)
    return {"k": k, "answerable": annotation["answerable"],
            "support_denominator": denominator, "support_complete": complete,
            "support_overlap": overlap, "recall_complete": complete / denominator if denominator else None,
            "recall_overlap": overlap / denominator if denominator else None,
            "all_evidence_complete": complete == denominator if denominator else None,
            "returned_count": len(ranked[:k])}


def summarize(records):
    rows = []
    for mode in MODES:
        for k in KS:
            selected = [record for record in records if record["mode"] == mode]
            scored = [(record, next(s for s in record["scores"] if s["k"] == k)) for record in selected]
            answerable = [(record, score) for record, score in scored if score["support_denominator"]]
            denominator = sum(score["support_denominator"] for _, score in answerable)
            groups = defaultdict(list)
            for record, score in answerable:
                groups[record["group_id"]].append(score["recall_complete"])
            count = len(answerable)
            rows.append({
                "mode": mode, "k": k, "queries": len(scored), "answerable_queries": count,
                "evidence_denominator": denominator, "independent_groups": len(groups),
                "recall_complete": sum(s["support_complete"] for _, s in answerable) / denominator if denominator else None,
                "recall_overlap": sum(s["support_overlap"] for _, s in answerable) / denominator if denominator else None,
                "recall_complete_macro": statistics.mean(s["recall_complete"] for _, s in answerable) if count else None,
                "recall_complete_group_macro": statistics.mean(statistics.mean(v) for v in groups.values()) if groups else None,
                "all_evidence_complete": sum(s["all_evidence_complete"] for _, s in answerable) / count if count else None,
                "unanswerable_queries": len(scored) - count,
                "unanswerable_returned_any": sum(s["returned_count"] > 0 for _, s in scored if not s["support_denominator"]),
            })
    return rows


def run_retrieval(index, labels, *, rrf_k, candidate_k, available_on=None):
    records = []
    for annotation in labels:
        for mode in MODES:
            output = index.search(annotation["question"], mode=mode, top_k=max(KS),
                                  doc_ids=annotation["doc_ids"], rrf_k=rrf_k,
                                  candidate_k=candidate_k, available_on=available_on)
            if not output.get("ok"):
                raise ValueError("Retrieval failed; do not replace its rankings with a different method")
            results = output["results"]
            records.append({"id": annotation["id"], "group_id": annotation["group_id"],
                            "question": annotation["question"], "doc_ids": annotation["doc_ids"],
                            "is_synthetic": annotation["is_synthetic"], "mode": mode,
                            "configuration": output.get("config", {}),
                            "index_version": output["index_version"], "filters": output["filters"],
                            "results": results,
                            "scores": [score_ranking(annotation, results, k) for k in KS]})
    return records


def provenance(root, index, split):
    return {"created_at": datetime.now(timezone.utc).isoformat(), "split": split,
            "index_version": index.index_version,
            "configuration": index.config,
            "hashes": {"catalog": sha256_file(root / "data/corpus/catalog.json"),
                       "labels": sha256_file(root / "data/evaluation/annotations.jsonl"),
                       "evaluator": sha256_file(Path(__file__))},
            "annotation_review_status": "assistant_source_checked; human review pending",
            "denominator_explanation": DENOMINATOR}


def select_dev(root, index):
    labels = load_labels(root, "dev")
    candidates = []
    all_rankings = []
    for constant in (30, 60):
        records = run_retrieval(index, labels, rrf_k=constant, candidate_k=20)
        all_rankings.extend({**record, "candidate_rrf_k": constant} for record in records)
        metrics = summarize(records)
        for k in (3, 5, 8):
            by_mode = [row for row in metrics if row["k"] == k]
            objective = statistics.mean(row["recall_complete_group_macro"] for row in by_mode)
            candidates.append({"top_k": k, "rrf_k": constant, "candidate_k": 20,
                               "mean_mode_group_recall": objective, "metrics": by_mode})
    # Equal quality: use fewer evidence chunks; keep conventional constant 60.
    selected = max(candidates, key=lambda c: (c["mean_mode_group_recall"], -c["top_k"], c["rrf_k"] == 60))
    mode_priority = {"bm25": 2, "bge": 1, "rrf": 0}
    default = max(selected["metrics"], key=lambda row: (
        row["recall_complete_group_macro"], mode_priority[row["mode"]]))["mode"]
    snapshot = {**provenance(root, index, "dev"), "status": "frozen_on_dev",
                "selection_rule": "Max mean three-mode group-macro complete recall; tie smaller top-k, RRF=60; default mode tie BM25 then BGE then RRF.",
                "candidate_grid": {"top_k": [3, 5, 8], "rrf_k": [30, 60], "candidate_k": [20]},
                "selected": {key: selected[key] for key in ("top_k", "rrf_k", "candidate_k")},
                "default_mode": default, "candidates": candidates,
                "warning": "Only ten dev questions in three groups; these choices are not broad enterprise benchmarks."}
    configuration = json.loads(json.dumps(index.config))
    configuration["retrieval"].update(snapshot["selected"])
    configuration["retrieval"]["default_mode"] = default
    configuration["retrieval"]["parameter_status"] = "frozen_on_dev"
    write_json(root / "config/retrieval.json", configuration)
    snapshot["frozen_configuration"] = configuration
    write_json(root / "config/retrieval_frozen.json", snapshot)
    write_json(root / "artifacts/retrieval_dev_results.json", {"selection": snapshot, "records": all_rankings})
    return snapshot


def evaluate_frozen(root, index, split):
    frozen_path = root / "config/retrieval_frozen.json"
    frozen = json.loads(frozen_path.read_text(encoding="utf-8"))
    if frozen["index_version"] != index.index_version or frozen["frozen_configuration"] != index.config:
        raise ValueError("Index/config differs from the dev freeze; freeze valid dev configuration before test")
    labels = load_labels(root, split)
    parameters = frozen["selected"]
    records = run_retrieval(index, labels, rrf_k=parameters["rrf_k"], candidate_k=parameters["candidate_k"])
    metrics = summarize(records)
    selected_k = parameters["top_k"]
    errors = []
    annotation_map = {item["id"]: item for item in labels}
    for record in records:
        score = next(item for item in record["scores"] if item["k"] == selected_k)
        if score["all_evidence_complete"] is False:
            annotation = annotation_map[record["id"]]
            missing = [support for support in annotation["supporting_evidence"]
                       if not span_coverage(support, record["results"][:selected_k])["complete"]]
            errors.append({"id": record["id"], "mode": record["mode"], "type": "retrieval_incomplete_support",
                           "missing_support": missing, "retrieved": record["results"][:selected_k]})
    summary = {**provenance(root, index, split), "status": "completed",
               "configuration": frozen["frozen_configuration"], "selected": parameters,
               "default_mode": frozen["default_mode"], "freeze_sha256": sha256_file(frozen_path),
               "metrics": metrics, "errors": {"retrieval_incomplete_support": len(errors)},
               "subsets": {"real": summarize([r for r in records if not r["is_synthetic"]]),
                           "synthetic": summarize([r for r in records if r["is_synthetic"]])},
               "limitations": ["Retrieval metrics measure source coverage, not Agent answer accuracy.",
                               "Gold ranges may include more context than the minimal numeric fact.",
                               "Labels have not been independently human-reviewed.",
                               "A missing-year refusal task is not an unseen-year fact extraction benchmark."]}
    write_json(root / f"artifacts/retrieval_{split}_results.json", {"summary": summary, "records": records})
    write_json(root / f"artifacts/retrieval_{split}_summary.json", summary)
    write_json(root / f"artifacts/retrieval_{split}_errors.json", {"evaluation_only": True, "cases": errors})
    return summary


def score_rag_prediction(annotation, exported_run):
    """B citations may cover a source range with multiple actually-read chunks."""
    from enterprise_agent.evaluate import score_prediction

    score = score_prediction(annotation, exported_run)
    run = exported_run["run"]
    report = run.get("report") if run.get("status") == "completed" else None
    matches = [span_coverage(support, (report or {}).get("sources", []))["complete"]
               for support in annotation.get("supporting_evidence", [])]
    score["annotated_evidence_matches"] = matches
    score["annotated_evidence_pass"] = all(matches)
    score["automated_checks_pass"] = score["numeric_pass"] and all(matches)
    score["evidence_match_rule"] = "Union of actually cited original line ranges, same document and page."
    return score


def classify_agent_failure(annotation, exported_run):
    """Separate retrieval/read failures using actual events before answer scoring."""
    run = exported_run["run"]
    events = exported_run["events"]
    if run["mode"] != "live_agent":
        return {"category": "not_live_agent", "answer_score": None}
    supports = annotation.get("supporting_evidence", []) if annotation.get("answerable") else []
    searched, read = [], []
    for event in events:
        output = event.get("result") or {}
        if event.get("name") == "search_evidence" and output.get("ok"):
            searched.extend(output.get("results", []))
        if event.get("name") in {"read_evidence", "read_document_fragment"} and output.get("ok"):
            read.append(output)
    retrieval_complete = all(span_coverage(s, searched)["complete"] for s in supports) if supports else None
    read_complete = all(span_coverage(s, read)["complete"] for s in supports) if supports else None
    if run["status"] != "completed":
        return {"category": f"runtime_{run['status']}", "answer_score": None,
                "retrieval_support_complete": retrieval_complete, "read_support_complete": read_complete}
    score = score_rag_prediction(annotation, exported_run)
    if score.get("automated_checks_pass"):
        category = "automated_checks_pass"
    elif supports and read_complete:
        category = "read_but_answer_or_calculation_incorrect"
    elif supports and retrieval_complete:
        category = "retrieved_but_not_fully_read"
    elif supports:
        category = "retrieval_incomplete_support"
    elif not annotation["answerable"]:
        category = "unsupported_answer_or_incomplete_abstention"
    else:
        category = "read_but_answer_or_calculation_incorrect"
    return {"category": category, "answer_score": score,
            "retrieval_support_complete": retrieval_complete, "read_support_complete": read_complete}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=PROJECT_ROOT)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--select-dev", action="store_true")
    group.add_argument("--split", choices=["dev", "test"])
    args = parser.parse_args()
    from enterprise_agent.retrieval import EvidenceIndex

    root = args.root.resolve()
    index = EvidenceIndex(root)
    if args.select_dev:
        output = select_dev(root, index)
        print("Frozen on dev:", output["selected"], output["default_mode"])
    else:
        output = evaluate_frozen(root, index, args.split)
        for row in output["metrics"]:
            if row["k"] == output["selected"]["top_k"]:
                print(row["mode"], "complete Recall:", row["recall_complete"], "all supports:", row["all_evidence_complete"])


if __name__ == "__main__":
    main()
