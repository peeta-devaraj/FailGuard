"""Collect the declared unprotected-policy episode partitions."""

import argparse
from pathlib import Path

from failguard.rollouts import collect


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=Path("configs/rollouts_v1.json"))
    parser.add_argument("--output", type=Path, default=Path("data/rollouts/stackcube-v1"))
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    collect(args.config, args.output, args.resume, args.limit)
