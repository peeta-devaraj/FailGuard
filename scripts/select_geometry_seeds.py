"""Freeze geometry-selected seeds before observing any selected rollout outcome."""

import json
from pathlib import Path

import numpy as np
import torch

from failguard.config import EpisodeConfig
from failguard.demonstrations import file_hash
from failguard.phases import geometry
from failguard.runtime import write_json
from failguard.simulation import make_env


if __name__ == "__main__":
    torch.set_num_threads(1)
    profile_path = Path("configs/placement_geometry_rule_v1.json")
    profile = json.loads(profile_path.read_text())
    output = Path("experiments/manifests/geometry-stress-selection.json")
    if output.exists():
        raise ValueError("Selection is already frozen")
    rule = profile["rule"]
    settings = json.loads(Path("configs/rollouts_nominal_supplement_v1.json").read_text())
    settings.update(dataset="stackcube-geometry-stress-v1", purpose=profile["purpose"],
                    geometry_selection_profile_sha256=file_hash(profile_path),
                    excluded_seed_ranges_inclusive=settings["excluded_seed_ranges_inclusive"] +
                    [[80000, 80299], [81000, 81099], [82000, 82019], [83000, 83099], [90000, 90029]])
    settings["partitions"] = {}
    selected, rejected, counters = {}, [], {}
    env = make_env(EpisodeConfig(task="StackCube-v1", controller="pd_ee_delta_pos"))
    try:
        for partition, spec in profile["partitions"].items():
            accepted = []
            for seed in range(spec["candidate_start_seed"], spec["candidate_start_seed"] + spec["candidate_budget"]):
                obs, _ = env.reset(seed=seed, options={"reconfigure": True})
                g = geometry(obs)
                distance = float(np.linalg.norm((g["source"] - g["target"])[:2]))
                eligible = (rule["minimum_source_target_xy_distance"] <= distance <= rule["maximum_source_target_xy_distance"]
                            and g["target"][0] < g["source"][0])
                row = {"partition": partition, "seed": seed, "source_xyz": g["source"].tolist(),
                       "target_xyz": g["target"].tolist(), "xy_distance": distance, "selected": bool(eligible)}
                if eligible:
                    accepted.append(row)
                else:
                    rejected.append(row)
                if len(accepted) == spec["selected_count"]:
                    break
            if len(accepted) != spec["selected_count"]:
                raise RuntimeError(f"Candidate budget exhausted for {partition}")
            seeds = [row["seed"] for row in accepted]
            settings["partitions"][partition] = {"start_seed": min(seeds), "seed_count": len(seeds),
                "explicit_environment_seeds": seeds, "severities": [], "clean": True}
            selected[partition] = accepted
            counters[partition] = {"selected": len(accepted), "candidates_checked": seed-spec["candidate_start_seed"]+1}
            print(json.dumps({"partition": partition, **counters[partition]}), flush=True)
        settings["partitions"]["calibration"] = {"start_seed": 87000, "seed_count": 0,
            "explicit_environment_seeds": [], "severities": [], "clean": True}
        # Stable conventional partition ordering, with no challenge calibration data.
        settings["partitions"] = {name: settings["partitions"][name] for name in ("train", "validation", "calibration", "test")}
        write_json(Path("configs/rollouts_geometry_stress_v1.json"), settings)
        write_json(output, {"status": "frozen_before_rollouts", "profile": profile,
                            "profile_sha256": file_hash(profile_path), "counts": counters,
                            "selected": selected, "rejected_candidates": rejected})
    finally:
        env.close()
