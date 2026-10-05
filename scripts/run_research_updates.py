import argparse
import json
from pathlib import Path

from enterprise_agent.config import PROJECT_ROOT
from enterprise_agent.research_updates import run_update_experiments


def main():
    parser = argparse.ArgumentParser(description="Independent simulated source-update experiments")
    parser.add_argument("--root", type=Path, default=PROJECT_ROOT)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run_update_experiments(args.root, args.out), ensure_ascii=False))


if __name__ == "__main__":
    main()
