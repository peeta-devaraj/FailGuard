import argparse
import json
from pathlib import Path

from failguard.rollout_dataset import pack_rollouts


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--collection", type=Path, default=Path("data/rollouts/stackcube-v1"))
    parser.add_argument("--output", type=Path, default=Path("data/processed/stackcube-rollouts-v1"))
    parser.add_argument("--allow-incomplete", action="store_true")
    args = parser.parse_args()
    index = pack_rollouts(args.collection, args.output, args.allow_incomplete)
    print(json.dumps(index["statistics"], indent=2))
