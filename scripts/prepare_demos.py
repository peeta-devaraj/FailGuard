import argparse

from failguard.demonstrations import prepare_demos


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", required=True, choices=("PickCube-v1", "StackCube-v1"))
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    prepare_demos(args.task, args.output)
