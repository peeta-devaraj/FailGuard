"""Fit passive monitor statistics using only frozen training partitions."""

import argparse
import json
from pathlib import Path

from failguard.monitors import fit_monitor_statistics
from failguard.runtime import write_json


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--registry", default="configs/monitor_data_v2.json")
    parser.add_argument("--ensemble", default="configs/monitor_ensemble_v1.json")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError("Use a new statistics artifact path")
    statistics = fit_monitor_statistics(args.registry, args.ensemble)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    write_json(args.output, statistics)
    print(json.dumps({key: statistics[key] for key in ("identity", "training_rows", "training_histories", "positive_weight", "phase_counts")}, indent=2))
