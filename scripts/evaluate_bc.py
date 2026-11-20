import argparse

from failguard.bc import evaluate_checkpoint


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--checkpoint", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--videos", type=int, default=4)
    args = parser.parse_args()
    evaluate_checkpoint(args.checkpoint, args.output, args.videos)
