"""Rebuild the registered-corpus index; never imports evaluation labels."""

import argparse
import json
from pathlib import Path

from enterprise_agent.embedding import download_model
from enterprise_agent.retrieval import build_index, load_retrieval_config, refresh_legacy_identity


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path)
    parser.add_argument("--download-model", action="store_true")
    parser.add_argument("--bm25-only", action="store_true",
                        help="Tools/test subset only; BGE/RRF unavailable until full rebuild")
    parser.add_argument("--refresh-legacy-identity", action="store_true",
                        help="One-time pre-dev identity migration; verifies and preserves all payloads")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    config = load_retrieval_config(root, args.config)
    if args.download_model and not args.bm25_only and not args.refresh_legacy_identity:
        download_model(root, config["model"])
    manifest = (refresh_legacy_identity(root, config) if args.refresh_legacy_identity
                else build_index(root, config, include_bge=not args.bm25_only))
    print(json.dumps({key: manifest[key] for key in
                      ("index_version", "chunk_count", "embedding_shape",
                       "embedding_truncated_chunks", "page_parse_status_counts")},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
