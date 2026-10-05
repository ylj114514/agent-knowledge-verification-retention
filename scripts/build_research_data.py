"""Build rn-v1 immutable source sidecars and new isolated claim tasks."""

import argparse
from pathlib import Path

from enterprise_agent import PROJECT_ROOT
from enterprise_agent.research_corpus import build_research_corpus, save_assistant_visual_review
from enterprise_agent.research_dataset import apply_label_errata_evaluator_only, build_claim_dataset


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=PROJECT_ROOT)
    parser.add_argument("--renderer", type=Path)
    parser.add_argument("--apply-label-errata", action="store_true")
    parser.add_argument("--record-assistant-visual-review", action="store_true")
    args = parser.parse_args()
    if args.apply_label_errata:
        print(apply_label_errata_evaluator_only(args.root))
        return
    if args.record_assistant_visual_review:
        print(save_assistant_visual_review(args.root))
        return
    # Refuse all known target collisions before doing source/image work.
    corpus = args.root / "artifacts/research_next/rn-v1/corpus"
    dataset = args.root / "data/research_next/rn-v1"
    if corpus.exists() or dataset.exists():
        raise FileExistsError("rn-v1 exists. Preserve it; use a new experiment/version in a copied project")
    observations = build_research_corpus(args.root, corpus, render=bool(args.renderer), renderer=args.renderer)
    results = build_claim_dataset(args.root, dataset, observations["facts"])
    print(f"Saved {len(observations['facts'])} table observations and {len(results['tasks'])} claim tasks")
    print("Independent human reviews remain pending; no official memory was published")


if __name__ == "__main__":
    main()
