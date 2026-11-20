import argparse

from failguard.bc import fit_bc


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--demonstrations", type=int, default=100)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--updates", type=int, default=30000)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--features", choices=("full", "task", "relative", "gated"), default="full")
    parser.add_argument("--chunk-size", type=int, default=1)
    args = parser.parse_args()
    fit_bc(args.dataset, args.output, args.demonstrations, args.seed, args.updates, args.resume, args.features, args.chunk_size)
