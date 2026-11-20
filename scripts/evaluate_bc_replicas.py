"""Paired development robustness evaluation of fixed-budget BC replicas."""

import json
from pathlib import Path

import numpy as np
import torch

from failguard.bc import policy_from_checkpoint
from failguard.config import EpisodeConfig
from failguard.demonstrations import file_hash
from failguard.disturbances import DisturbanceConfig, DisturbanceExperiment
from failguard.runtime import run_episode, write_json


def interval(successes, count):
    rate, z = successes / count, 1.96
    denominator = 1 + z*z/count
    center = (rate + z*z/(2*count)) / denominator
    radius = z*np.sqrt(rate*(1-rate)/count + z*z/(4*count*count)) / denominator
    return [float(center-radius), float(center+radius)]


if __name__ == "__main__":
    torch.set_num_threads(1)
    settings = json.loads(Path("configs/pre_m5_hardening.json").read_text())["replicas"]
    manifest = json.loads(Path("data/checkpoints/bc-replicas-v1/manifest.json").read_text())
    assert manifest["status"] == "complete"
    models = [{"seed": 0, "role": "frozen_base_v1", "checkpoint": "data/checkpoints/stackcube-bc-v1/policy.pt"}]
    models += [{**row, "role": f"replica_seed_{row['seed']}"} for row in manifest["replicas"]]
    output = Path("experiments/hardening/bc-robustness")
    output.mkdir(parents=True, exist_ok=False)
    results = []
    for model in models:
        path = Path(model["checkpoint"])
        saved = torch.load(path, map_location="cpu", weights_only=False)
        policy = policy_from_checkpoint(saved)
        metadata = {"kind": "behavior_cloning", "checkpoint": str(path.resolve()),
                    "checkpoint_sha256": file_hash(path), "training_seed": model["seed"],
                    "contract_id": saved["settings"]["contract"]["id"]}
        for family in ("none", "source_impulse", "grasp_disruption"):
            bounds = settings["evaluation_clean_seeds"] if family == "none" else settings["evaluation_disturbed_seeds"]
            rows = []
            for seed in range(bounds[0], bounds[1] + 1):
                experiment = DisturbanceExperiment(DisturbanceConfig(family=family, severity="medium", seed=seed))
                config = EpisodeConfig(task="StackCube-v1", controller="pd_ee_delta_pos", seed=seed,
                                       output_dir=str(output / model["role"] / family))
                directory, summary = run_episode(config, policy, metadata, experiment)
                rows.append({"seed": seed, "success": summary["success"], "steps": summary["steps"],
                             "trigger_reached": experiment.onset is not None, "run_directory": str(directory)})
            successes = sum(row["success"] for row in rows)
            result = {"model": model["role"], "training_seed": model["seed"], "checkpoint_sha256": metadata["checkpoint_sha256"],
                      "checkpoint_step": saved["step"], "family": family, "successes": successes, "episodes": len(rows),
                      "rate": successes/len(rows), "wilson_95": interval(successes, len(rows)), "rows": rows}
            results.append(result)
            write_json(output / "partial.json", results)
            print(json.dumps({key: result[key] for key in ("model", "family", "successes", "episodes", "rate")}), flush=True)
    variation = {}
    for family in ("none", "source_impulse", "grasp_disruption"):
        rates = [r["rate"] for r in results if r["family"] == family and r["model"].startswith("replica")]
        variation[family] = {"rates": rates, "mean": float(np.mean(rates)), "sample_std": float(np.std(rates, ddof=1)),
                             "min": min(rates), "max": max(rates)}
    frozen = torch.load(models[0]["checkpoint"], weights_only=False, map_location="cpu")["policy"]
    repeated = torch.load(models[1]["checkpoint"], weights_only=False, map_location="cpu")["policy"]
    identical = all(torch.equal(frozen[key], repeated[key]) for key in frozen)
    report = {"status": "complete", "scope": "Development robustness; no selection on these evaluation seeds",
              "evaluation_protocol": "fresh_scene_per_episode", "settings": settings, "results": results,
              "training_seed_variation": variation, "frozen_base_equals_retrained_seed0_weights": identical,
              "limits": "Three training seeds; paired evaluation seeds shared across models; no independent-binomial interpretation of pooled runs"}
    write_json(Path("experiments/results/bc-training-seed-robustness.json"), report)
