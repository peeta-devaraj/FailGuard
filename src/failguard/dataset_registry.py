"""Explicit multi-version training sources and separate evaluation populations."""

import json
from pathlib import Path

import numpy as np

from .rollout_dataset import load_rollout_windows, validated_index


def validate_registry(path):
    settings = json.loads(Path(path).read_text())
    seed_owners, case_owners, indices, physical_owners = {}, {}, {}, {}
    label_signature = None
    for name, directory in settings["datasets"].items():
        index = validated_index(directory)
        indices[name] = index
        signature = {key: index["settings"][key] for key in ("primary_events", "secondary_events", "label_horizons", "censoring")}
        if label_signature is not None and signature != label_signature:
            raise ValueError("Dataset label definitions are incompatible")
        label_signature = signature
        for entry in index["episodes"]:
            seed = entry["environment_seed"]
            owner = (name, entry["partition"])
            if seed in seed_owners and seed_owners[seed] != owner:
                raise ValueError("Seed crosses dataset versions or partitions")
            seed_owners[seed] = owner
            if entry["case_id"] in case_owners:
                raise ValueError("Duplicate scenario across dataset versions")
            case_owners[entry["case_id"]] = owner
            physical = entry.get("initial_physical_sha256")
            physical_owner = (name, entry["partition"], seed)
            if physical and physical in physical_owners and physical_owners[physical] != physical_owner:
                raise ValueError("Physical initial state crosses sources or seed groups")
            if physical:
                physical_owners[physical] = physical_owner
    for partition in ("train", "validation", "calibration"):
        names = settings["sources"][partition]
        if len(names) != len(set(names)) or any(n not in indices for n in names):
            raise ValueError("Unknown or repeated source")
    for names in settings["evaluation_groups"].values():
        if any(n not in indices for n in names):
            raise ValueError("Unknown evaluation dataset")
    return settings, {"datasets": len(indices), "episodes": len(case_owners),
                      "environment_seeds": len(seed_owners), "cross_version_overlap": False}


def load_monitor_windows(registry, partition="train", horizon=15, history_steps=10):
    if partition not in ("train", "validation"):
        raise ValueError("Supervised mixture access is limited to train/validation")
    settings, _ = validate_registry(registry)
    xs, ys, identifiers, steps = [], [], [], []
    for name in settings["sources"][partition]:
        x, y, ids, times = load_rollout_windows(settings["datasets"][name], partition, horizon, history_steps)
        xs.append(x)
        ys.append(y)
        identifiers.extend([f"{name}:{identifier}" for identifier in ids])
        steps.append(times)
    return np.concatenate(xs), np.concatenate(ys), np.asarray(identifiers), np.concatenate(steps)
