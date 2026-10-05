"""Publish a versioned public view; archive every previous view, never gold."""

import hashlib
import json
import argparse
from datetime import datetime, timezone
from pathlib import Path

from enterprise_agent.quality_calculation_review import assert_review_freeze

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN = {"standard_answer", "supporting_evidence", "raw_values", "calculation_program", "scoring_rules"}


def validate_public(value):
    if isinstance(value, dict):
        if FORBIDDEN.intersection(value):
            raise ValueError("Evaluator-only labels cannot enter the page projection")
        for item in value.values():
            validate_public(item)
    elif isinstance(value, list):
        for item in value:
            validate_public(item)


def normalize_retrieval(value):
    """QA2 serialized a pair (aggregate, rankings); the page consumes aggregate."""
    if isinstance(value, list) and len(value) == 2 and isinstance(value[0], dict) and isinstance(value[1], list):
        value = value[0]
    if not isinstance(value, dict):
        raise ValueError("Public retrieval report must contain an aggregate object")
    return value


def publish(root, revision=1):
    root = Path(root)
    if type(revision) is not int or revision not in {1, 2}:
        raise ValueError("Unknown projection revision")
    source, current = root / "artifacts/rag_quality/qa-v2", root / "artifacts/rag_quality/qa-v1"
    manifest = current / ("public_projection_manifest.json" if revision == 1 else "public_projection_v2.json")
    if manifest.exists():
        raise FileExistsError("Preserve this publication; create a new projection version")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    archived = current / "history" / (stamp + ("-sealed-QA-v1-test" if revision == 1 else "-before-public-projection-v2"))
    documents = {}
    for name in ("summary.public.json", "cases.public.json"):
        value = json.loads((source / name).read_text(encoding="utf-8"))
        validate_public(value)
        if value.get("experiment_version") != "QA-v2-calculation-interface-correction":
            raise ValueError("Unexpected public experiment version")
        documents[name] = value
    if revision == 2:
        documents["summary.public.json"]["retrieval"] = normalize_retrieval(documents["summary.public.json"].get("retrieval"))
        documents["summary.public.json"]["public_projection_revision"] = 2
    archived.mkdir(parents=True, exist_ok=False)
    for name in documents:
        original = (current / name).read_bytes()
        (archived / name).write_bytes(original)
    summary = documents["summary.public.json"]
    summary["annotation_review_status"] = "当前为QA-v2计算评分修订；原QA-v1成绩已归档；独立人工审核仍待完成"
    summary["status"] = "已完成自动检查，保留待人工复核项"
    summary["limitations"].insert(0, "本页展示QA-v2公开投影；QA-v1原始成绩及误报保留在版本目录和历史归档，没有修改Agent回答、资料、索引或原冻结方案。")
    records = []
    for name, value in documents.items():
        new_bytes = json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8")
        (current / name).write_bytes(new_bytes)
        records.append({"name": name, "source": str((source / name).relative_to(root)),
                        "old_archived": str((archived / name).relative_to(root)),
                        "old_sha256": hashlib.sha256((archived / name).read_bytes()).hexdigest(),
                        "projection_sha256": hashlib.sha256(new_bytes).hexdigest()})
    record = {"created_at": stamp, "experiment_version": "QA-v2-calculation-interface-correction",
              "public_projection_revision": revision,
              "interface_normalization": "aggregate/rankings pair to aggregate object" if revision == 2 else "none",
              "purpose": "Display the independently frozen evaluator correction; preserve raw QA-v1 scores.",
              "records": records, "private_labels_published": False,
              "agent_or_index_modified": False, "original_qa1_freeze_changed": False}
    manifest.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return record


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--revision", type=int, choices=[1, 2], default=1)
    args = parser.parse_args()
    assert_review_freeze(ROOT, allow_historical_test=True)
    print(json.dumps(publish(ROOT, args.revision), ensure_ascii=True))
