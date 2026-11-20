"""Train the ten-control, 64-hidden-unit GRU on H=15 physical targets."""

import argparse
import json

from failguard.failure_model import train_failure_model


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--registry", default="configs/monitor_data_v2.json")
    parser.add_argument("--statistics", default="data/monitors/m5-v1/statistics.json")
    parser.add_argument("--output", required=True)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--updates", type=int, default=100)
    parser.add_argument("--batch-size", type=int, default=256)
    parser.add_argument("--validation-interval", type=int, default=50)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    result = train_failure_model(args.registry, args.statistics, args.output, args.seed, args.updates,
                                 args.batch_size, args.validation_interval, args.resume)
    print(json.dumps({key: value for key, value in result.items() if key != "settings"}, indent=2))
