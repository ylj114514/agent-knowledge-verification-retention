"""Prepare pre-registered new TabFact data; no model invocation."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from enterprise_agent.experience_data import collect_experience_data


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--version", default="ev-v1", help="New immutable data version")
    args = parser.parse_args()

    def progress(split, selected, inspected):
        print(f"{split}: selected {selected}; checked {inspected} fixed-order candidates", flush=True)

    result = collect_experience_data(args.root, args.version, progress=progress)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
