"""Record a deterministic set of real pilot episodes and verify their outcomes."""

import json
from pathlib import Path

import imageio.v2 as imageio
import torch

from failguard.bc import policy_from_checkpoint
from failguard.config import EpisodeConfig
from failguard.demonstrations import file_hash
from failguard.disturbances import DisturbanceConfig, DisturbanceExperiment
from failguard.runtime import run_episode, write_json
from failguard.verification import replay_run


if __name__ == "__main__":
    torch.set_num_threads(1)
    report = json.loads(Path("experiments/results/disturbance-pilot-v1.json").read_text())
    checkpoint_path = Path("data/checkpoints/stackcube-bc-v1/policy.pt")
    saved = torch.load(checkpoint_path, map_location="cpu", weights_only=False)
    policy = policy_from_checkpoint(saved)
    metadata = {"kind": "behavior_cloning", "checkpoint": str(checkpoint_path.resolve()),
                "checkpoint_sha256": file_hash(checkpoint_path), "training_seed": 0,
                "contract_id": saved["settings"]["contract"]["id"]}
    cases = [("none", "low", True), ("none", "low", False),
             ("source_impulse", "low", True), ("source_impulse", "high", False),
             ("grasp_disruption", "low", True), ("grasp_disruption", "medium", False)]
    results = []
    for family, severity, success in cases:
        source = next(row for row in report["episodes"] if row["family"] == family and row["severity"] == severity
                      and row["success"] == success and (family == "none" or row["experiment"]["trigger_reached"]))
        config = EpisodeConfig(task="StackCube-v1", controller="pd_ee_delta_pos", seed=source["seed"], render=True,
                               output_dir=f"experiments/disturbance-pilot/videos/{family}-{severity}")
        experiment = DisturbanceExperiment(DisturbanceConfig(**source["experiment"]["config"]))
        directory, summary = run_episode(config, policy, metadata, experiment)
        assert summary["success"] == source["success"] and summary["steps"] == source["steps"]
        assert experiment.onset == source["experiment"]["onset_step"]
        with imageio.get_reader(directory / "rollout.mp4") as reader:
            frames = reader.count_frames()
            assert frames == summary["steps"] and reader.get_meta_data()["fps"] == 20
            # Decode first, disturbance/onset, and final frames as a recording check.
            for index in (0, min(experiment.onset or 0, frames - 1), frames - 1):
                reader.get_data(index)
        result = {"family": family, "severity": severity, "seed": source["seed"],
                  "run_directory": str(directory), "success": summary["success"], "decoded_frames": frames,
                  "disturbance_onset": experiment.onset, "experiment": experiment.summary()}
        # Check the actual logged impulses/overrides, rather than re-running triggers.
        if family != "none" and not success:
            result["recorded_action_replay"] = replay_run(directory, strict=False)
        results.append(result)
        print(json.dumps(result), flush=True)
        write_json(Path("experiments/results/disturbance-video-audit.json"), {"examples": results})
