"""Dev-only actual retrieval comparison and BGE/table diagnostics, no corpus writes."""

import argparse
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from enterprise_agent import PROJECT_ROOT
from enterprise_agent.chunking import compact_text
from enterprise_agent.research_corpus import sha256, write_new_json
from enterprise_agent.retrieval import EvidenceIndex
from enterprise_agent.retrieval_eval import span_coverage


def run(root, output_dir):
    root, output_dir = Path(root).resolve(), Path(output_dir).resolve()
    if output_dir.exists():
        raise FileExistsError("Retrieval experiment exists; preserve it and choose a new version")
    if not output_dir.is_relative_to(root / "artifacts/research_next"):
        raise ValueError("Research results must remain in artifacts/research_next")
    dataset = root / "data/research_next/rn-v1"
    tasks = [t for t in json.loads((dataset / "tasks.json").read_text(encoding="utf-8"))["tasks"] if t["split"] == "dev"]
    # Only this evaluator reads support labels; index and Agent do not.
    labels = {r["task_id"]: r for r in json.loads((dataset / "labels.evaluation-only.json").read_text(encoding="utf-8"))["labels"] if r["split"] == "dev"}
    index = EvidenceIndex(root)
    from transformers import AutoTokenizer
    tokenizer = AutoTokenizer.from_pretrained(str(root / index.config["model"]["local_path"]), local_files_only=True)
    dev_docs = {d for task in tasks for d in task["doc_ids"]}
    dev_chunks = [c for c in index.chunks if c["doc_id"] in dev_docs]
    tokenized = tokenizer([c["embedding_text"] for c in dev_chunks], truncation=False, add_special_tokens=True)
    lengths = {c["evidence_id"]: len(ids) for c, ids in zip(dev_chunks, tokenized["input_ids"])}
    details, public_cases, diagnostics = [], [], []
    k = index.config["retrieval"]["top_k"]
    for task in tasks:
        label = labels[task["task_id"]]
        query = task["claims"][0]["statement"]
        if len(query) > 500:
            raise ValueError("Dev query exceeds actual retrieval tool contract")
        for mode in ("bm25", "bge", "rrf"):
            result = index.search(query, mode=mode, top_k=k, doc_ids=task["doc_ids"],
                                  companies=task["context"]["companies"],
                                  report_periods=task["context"]["report_periods"],
                                  available_on=task["context"]["available_on"])
            coverage = [span_coverage(s, result["results"]) for s in label["supporting_evidence"]]
            row = {"task_id": task["task_id"], "group_id": task["group_id"], "is_synthetic": task["is_synthetic"],
                   "query": query, "mode": mode, "filters": result["filters"], "index_version": result["index_version"],
                   "configuration": result["config"], "results": result["results"],
                   "support_denominator": len(coverage), "support_complete": sum(c["complete"] for c in coverage),
                   "support_overlap": sum(c["overlap"] for c in coverage),
                   "all_supports_complete": all(c["complete"] for c in coverage) if coverage else None,
                   "review_status": label["review_status"], "independent_human_review": label["independent_human_review"],
                   "correctness_boundary": "Complete span retrieval does not prove table/semantic correctness"}
            details.append({**row, "supporting_evidence": label["supporting_evidence"], "support_coverage": coverage})
            public_cases.append(row)
        for support in label["supporting_evidence"]:
            candidates = [c for c in dev_chunks if c["doc_id"] == support["doc_id"]
                          and c["pdf_page"] == support["pdf_page"]
                          and c["line_start"] <= support["line_end"] and c["line_end"] >= support["line_start"]]
            candidate_checks = []
            for c in candidates:
                query_text = compact_text(support["quote"])
                offset = c["embedding_text"].find(query_text)
                tokens = tokenizer(c["embedding_text"], truncation=False, return_offsets_mapping=True)
                offsets = [p for p in tokens["offset_mapping"] if p != (0, 0)]
                # Allow special CLS/SEP tokens in the configured max512 budget.
                prefix_end = offsets[509][1] if len(offsets) > 510 else len(c["embedding_text"])
                candidate_checks.append({"evidence_id": c["evidence_id"], "token_length": lengths[c["evidence_id"]],
                                         "truncated_at_512": lengths[c["evidence_id"]] > 512,
                                         "main_span_contains_full_support": c["line_start"] <= support["line_start"] and c["line_end"] >= support["line_end"],
                                         "full_support_in_embedding_text": offset >= 0,
                                         "full_support_before_cutoff": offset >= 0 and offset + len(query_text) <= prefix_end,
                                         "table_layout_status": c["table_layout_status"]})
            diagnostics.append({"task_id": task["task_id"], "support": support,
                                "candidate_chunks": candidate_checks,
                                "finding": "observed_token_length_and_span_binding; cause_of_ranking_failure_not_established"})
    metrics = []
    for mode in ("bm25", "bge", "rrf"):
        records = [r for r in details if r["mode"] == mode]
        denominator = sum(r["support_denominator"] for r in records)
        complete = sum(r["support_complete"] for r in records)
        metrics.append({"mode": mode, "k": k, "queries": len(records), "evidence_denominator": denominator,
                        "support_complete": complete, "recall_complete": complete / denominator if denominator else None,
                        "support_overlap": sum(r["support_overlap"] for r in records),
                        "all_supports_complete_queries": sum(r["all_supports_complete"] is True for r in records),
                        "independent_human_pending_queries": sum(r["independent_human_review"]["status"] == "pending" for r in records)})
    config = index.config
    summary = {"schema_version": 1, "experiment_version": "rn-v1", "split": "dev", "test_used_for_selection": False,
               "created_at": datetime.now(timezone.utc).isoformat(), "index_version": index.index_version,
               "configuration": config, "metrics": metrics,
               "denominator": "Sum of preliminary source-checked support intervals for 7 dev tasks. Same-source same-page union of top-k main line spans must cover every line of an interval. Repeated fact variants are also reported as groups; no precision claim from incomplete relevance labels. All labels lack independent human signoff, so these are exploratory retrieval coverage metrics.",
               "task_count": len(tasks), "independent_fact_groups": len({t["group_id"] for t in tasks}),
               "source_partition": "real dev reports only; fictional cases are separately evaluated elsewhere",
               "dev_chunk_count": len(dev_chunks), "dev_chunks_over_bge_budget": sum(n > 512 for n in lengths.values()),
               "token_length_distribution": dict(Counter("over512" if n > 512 else "at_most512" for n in lengths.values())),
               "risk_analysis": [
                   "BGE512token truncation is measured; only some chunks/positions lose context. It is not inferred as the universal cause of misses.",
                   "Line-window table heuristics preserve text but do not reconstruct trusted cells. Unit may be outside main chunk; year/metric binding must be reread.",
                   "Injected claim wording/value is the actual query here. Query reformulation may change ranking; results do not measure autonomous Agent retrieval strategies.",
                   "Filters are recorded and applied to source-cover period, not the deliberately wrong claim period. Wrong claim year must not exclude its source before verification.",
                   "Support intervals are development-assistant observations; alternative valid evidence may exist, so unlabelled retrieved chunks are not automatically irrelevant."],
               "decision": "Retain original immutable index/config for this exploratory V/K experiment. No parser/index defect has independent human confirmation and no candidate reindex has been validated on dev; do not invent an improvement or change test config.",
               "new_index_created": False, "index_bytes_unchanged": True,
               "hashes": {"tasks": sha256(dataset / "tasks.json"), "dev_labels": sha256(dataset / "labels.evaluation-only.json"),
                          "index_manifest": sha256(root / config["index_dir"] / "manifest.json")}}
    output_dir.mkdir(parents=True)
    write_new_json(output_dir / "summary.public.json", summary)
    write_new_json(output_dir / "cases.public.json", {"cases": public_cases})
    write_new_json(output_dir / "details.evaluation-only.json", {"evaluator_only": True, "records": details})
    write_new_json(output_dir / "diagnostics.evaluation-only.json", {"evaluator_only": True, "records": diagnostics})
    write_new_json(output_dir / "rag-config.frozen.json", config)
    write_new_json(output_dir / "freeze.public.json", {
        "status": "retained_after_dev_audit_frozen_before_new_test", "configuration_sha256": sha256(output_dir / "rag-config.frozen.json"),
        "configuration_file": (output_dir / "rag-config.frozen.json").relative_to(root).as_posix(),
        "index_version": index.index_version, "selection": "No new parameter tuning. Existing frozen configuration retained after dev-only diagnostics.",
        "same_configuration_required_for": ["V", "K"], "test_not_read_by_this_script": True})
    print(json.dumps({"metrics": metrics, "dev_chunks_over512": summary["dev_chunks_over_bge_budget"], "new_index_created": False}, ensure_ascii=False))
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=PROJECT_ROOT)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    run(args.root, args.output or args.root / "artifacts/research_next/rn-v1/retrieval")


if __name__ == "__main__":
    main()
