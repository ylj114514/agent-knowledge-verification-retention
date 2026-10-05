"""Generate a new immutable, read-only RAG corpus audit; no labels are read."""

import argparse
import json
from pathlib import Path

from enterprise_agent.quality_corpus import save_quality_audit, save_source_comparison_followup


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", default="artifacts/rag_quality/qa-v1")
    parser.add_argument("--followup", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    locations = [("haier_2023", 37), ("haier_2024", 44), ("haier_2024", 10)]
    if args.followup:
        report = save_source_comparison_followup(root, root / args.output_dir, locations)
        print(json.dumps({"index_version": report["index_version"],
                          "source_page_checks": len(report["source_page_checks"]),
                          "original_audit_retained": True}, ensure_ascii=False))
        return
    report = save_quality_audit(root, root / args.output_dir, sample_locations=locations)
    print(json.dumps({key: report[key] for key in (
        "audit_id", "index_version", "source_documents", "chunks", "source_hash_verified_count",
        "fragment_span_equal_count", "metadata_equal_count", "risk_counts",
    )}, ensure_ascii=False))


if __name__ == "__main__":
    main()
