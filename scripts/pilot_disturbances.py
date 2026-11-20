"""Development-only disturbance pilot; all requested cases remain in the report."""

import argparse
from collections import Counter
from dataclasses import replace
from pathlib import Path
import hashlib
import json

import numpy as np
import torch

from failguard import snapshot
from failguard.bc import policy_from_checkpoint
from failguard.config import EpisodeConfig
from failguard.demonstrations import file_hash
from failguard.disturbances import DisturbanceConfig, DisturbanceExperiment
from failguard.runtime import run_episode, write_json


CHECKPOINT = Path("data/checkpoints/stackcube-bc-v1/policy.pt")
EXPECTED_HASH = "8f4ae4910cb8e5e9fcd35483a58c3fb5777138496c845fb07be840261eb01b99"


def physical_hash(path):
    state = snapshot.load(path)["physical_state"]
    digest = hashlib.sha256()
    def visit(value):
        if isinstance(value, dict):
            for key in sorted(value):
                digest.update(key.encode())
                visit(value[key])
        elif isinstance(value, (list, tuple)):
            for item in value:
                visit(item)
        else:
            digest.update(np.asarray(value).tobytes())
    visit(state)
    return digest.hexdigest()


def pilot(args):
    if file_hash(CHECKPOINT) != EXPECTED_HASH:
        raise ValueError("Frozen checkpoint checksum differs")
    torch.set_num_threads(1)
    checkpoint = torch.load(CHECKPOINT, map_location="cpu", weights_only=False)
    policy = policy_from_checkpoint(checkpoint)
    metadata = {"kind": "behavior_cloning", "checkpoint": str(CHECKPOINT.resolve()),
                "checkpoint_sha256": EXPECTED_HASH, "training_seed": 0,
                "contract_id": checkpoint["settings"]["contract"]["id"]}
    template = DisturbanceConfig(slide_distances=tuple(args.distances), disruption_steps=tuple(args.durations))
    seeds = list(range(args.start_seed, args.start_seed + args.seeds))
    cases = [("none", "low")] + [(family, level) for family in ("source_impulse", "grasp_disruption")
                                  for level in ("low", "medium", "high")]
    rows = []
    for family, severity in cases:
        for seed in seeds:
            experiment = DisturbanceExperiment(replace(template, family=family, severity=severity, seed=seed))
            config = EpisodeConfig(task="StackCube-v1", controller="pd_ee_delta_pos", seed=seed,
                                   output_dir=str(args.directory / family / severity), render=args.render)
            directory, summary = run_episode(config, policy, metadata, experiment)
            row = {"family": family, "severity": severity, "seed": seed, "run_directory": str(directory),
                   "initial_physical_sha256": physical_hash(directory / "initial-state.pt"), **summary}
            rows.append(row)
            print(json.dumps({"family": family, "severity": severity, "seed": seed,
                              "success": summary["success"], "steps": summary["steps"],
                              "onset": experiment.onset,
                              "events": [v["type"] for v in experiment.labels.events]}), flush=True)
            write_json(args.directory / "partial.json", rows)
    cells = []
    for family, severity in cases:
        selected = [r for r in rows if r["family"] == family and r["severity"] == severity]
        measured = [r["experiment"]["measured_motion"]["horizontal_metres"] for r in selected
                    if r["experiment"]["measured_motion"]]
        cells.append({"family": family, "severity": severity, "episodes": len(selected),
                      "successes": sum(r["success"] for r in selected),
                      "trigger_reached": sum(r["experiment"]["trigger_reached"] for r in selected),
                      "workspace_violations": sum(bool(r["experiment"]["workspace_violation_frames"]) for r in selected),
                      "measured_horizontal_metres": measured,
                      "failure_event_counts": dict(Counter(e["type"] for r in selected for e in r["experiment"]["failure_events"]))})
    paired = all(len({r["initial_physical_sha256"] for r in rows if r["seed"] == seed}) == 1 for seed in seeds)
    report = {"status": "development pilot", "seeds": seeds, "checkpoint_sha256": EXPECTED_HASH,
              "protocol": template.to_dict(), "initial_physical_states_matched": paired,
              "cells": cells, "episodes": rows}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    write_json(args.output, report)
    print(json.dumps({"initial_physical_states_matched": paired, "cells": cells}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--directory", type=Path, default=Path("experiments/disturbance-pilot/initial"))
    parser.add_argument("--output", type=Path, default=Path("experiments/results/disturbance-pilot-initial.json"))
    parser.add_argument("--start-seed", type=int, default=30000)
    parser.add_argument("--seeds", type=int, default=10)
    parser.add_argument("--distances", type=float, nargs=3, default=[.01, .02, .03])
    parser.add_argument("--durations", type=int, nargs=3, default=[1, 2, 3])
    parser.add_argument("--render", action="store_true")
    pilot(parser.parse_args())
