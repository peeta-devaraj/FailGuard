import argparse
from dataclasses import replace
from pathlib import Path
import json
import platform
import time

import numpy as np
import torch

from .config import EpisodeConfig
from .runtime import run_episode, write_json
from .verification import replay_run, verify_snapshot


def inference_benchmark():
    reports = []
    devices = ["cpu"] + (["cuda"] if torch.cuda.is_available() else [])
    for device in devices:
        torch.manual_seed(0)
        model = torch.nn.Sequential(torch.nn.Linear(48, 256), torch.nn.ReLU(),
                                    torch.nn.Linear(256, 256), torch.nn.ReLU(),
                                    torch.nn.Linear(256, 8)).to(device).eval()
        value = torch.zeros(1, 48, device=device)
        if device == "cuda":
            torch.cuda.reset_peak_memory_stats()
        durations = []
        with torch.inference_mode():
            for index in range(120):
                if device == "cuda":
                    torch.cuda.synchronize()
                tick = time.perf_counter()
                model(value)
                if device == "cuda":
                    torch.cuda.synchronize()
                if index >= 20:
                    durations.append((time.perf_counter() - tick) * 1000)
        reports.append({"device": device, "batch_size": 1, "iterations": 100,
                        "latency_ms_p50": float(np.percentile(durations, 50)),
                        "latency_ms_p95": float(np.percentile(durations, 95)),
                        "peak_torch_allocated_bytes": torch.cuda.max_memory_allocated() if device == "cuda" else None})
    return reports


def main():
    parser = argparse.ArgumentParser(prog="failguard")
    commands = parser.add_subparsers(dest="command", required=True)
    replay = commands.add_parser("replay")
    replay.add_argument("--run-dir", type=Path, required=True)
    for name in ("run", "verify-snapshot", "benchmark"):
        command = commands.add_parser(name)
        command.add_argument("--config", required=True, type=Path)
        command.add_argument("--output", type=Path)
        command.add_argument("--controller", choices=("pd_joint_pos", "pd_ee_delta_pos"))
        if name == "run":
            command.add_argument("--checkpoint", type=Path)
            command.add_argument("--disturbance-config", type=Path)
            command.add_argument("--monitor-config", type=Path)
            command.add_argument("--detector-config", type=Path)
    args = parser.parse_args()
    if args.command == "replay":
        print(json.dumps(replay_run(args.run_dir), indent=2))
        return
    config = EpisodeConfig.load(args.config)
    if args.controller:
        config = replace(config, controller=args.controller)
    if args.command == "run":
        policy, metadata = None, None
        if args.checkpoint is not None:
            from .bc import policy_from_checkpoint
            from .demonstrations import file_hash

            torch.set_num_threads(1)
            checkpoint = torch.load(args.checkpoint, map_location="cpu", weights_only=False)
            policy = policy_from_checkpoint(checkpoint)
            metadata = {"kind": "behavior_cloning", "checkpoint": str(args.checkpoint.resolve()),
                        "checkpoint_sha256": file_hash(args.checkpoint),
                        "training_seed": checkpoint["settings"]["seed"],
                        "contract_id": checkpoint["settings"]["contract"]["id"]}
        experiment = None
        if args.disturbance_config:
            from .disturbances import DisturbanceConfig, DisturbanceExperiment
            experiment = DisturbanceExperiment(DisturbanceConfig.load(args.disturbance_config))
        monitor = None
        if args.detector_config:
            from .detector_runtime import load_detector
            if policy is None or args.monitor_config:
                parser.error("--detector-config requires --checkpoint and replaces --monitor-config")
            monitor = load_detector(args.detector_config)
        if args.monitor_config:
            from .monitors import load_monitor
            if policy is None:
                parser.error("--monitor-config requires --checkpoint")
            monitor = load_monitor(args.monitor_config)
        directory, summary = run_episode(config, policy, metadata, experiment, monitor)
        print(json.dumps({"run_directory": str(directory), **summary}, indent=2))
        return
    if args.output is None:
        parser.error("--output is required for verification and benchmarks")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if args.command == "verify-snapshot":
        result = verify_snapshot(config, args.output.with_suffix(".pt"))
    else:
        episodes = []
        for render in (False, True):
            directory, summary = run_episode(replace(config, render=render))
            episodes.append({"render": render, "run_directory": str(directory), **summary})
        result = {"platform": platform.platform(), "config": config.to_dict(),
                  "episodes": episodes, "model_inference": inference_benchmark()}
    write_json(args.output, result)
    print(json.dumps(result, indent=2))
