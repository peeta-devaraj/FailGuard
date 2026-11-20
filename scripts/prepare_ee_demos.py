"""Convert the declared episode partitions using ManiSkill's official IK replay."""

import argparse
import json
from pathlib import Path

import h5py
import numpy as np
from mani_skill.trajectory.replay_trajectory import Args, main as replay

from failguard.config import EpisodeConfig
from failguard.demonstrations import file_hash
from failguard.runtime import write_json
from failguard.simulation import environment_contract, make_env


def complete_entries(entries, accepted):
    converted = {entry["episode_id"]: entry for entry in entries}
    return [converted.get(identifier, {**original, "replay_success": False,
                                       "within_episode_budget": False, "conversion_failure": True})
            for identifier, original in accepted.items()]


def prepare(task, output):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    raw = Path("data/demos") / task / "motionplanning/trajectory.h5"
    partition = json.loads((Path("data/processed") / task / "joint-v2/manifest.json").read_text())
    metadata = json.loads(raw.with_suffix(".json").read_text())
    accepted = {e["episode_id"]: e for e in partition["episodes"] if e["steps"] <= 200}
    metadata["episodes"] = [e for e in metadata["episodes"] if e["episode_id"] in accepted]
    metadata["env_info"]["env_kwargs"].update(robot_uids="panda", render_backend="none", max_episode_steps=200)
    for episode in metadata["episodes"]:
        episode["reset_kwargs"]["options"]["reconfigure"] = True
    source = output / "source.h5"
    source.with_suffix(".json").write_text(json.dumps(metadata))
    with h5py.File(raw, "r") as original, h5py.File(source, "w") as subset:
        for episode in metadata["episodes"]:
            key = f"traj_{episode['episode_id']}"
            original.copy(key, subset)
            arm = subset[f"{key}/env_states/articulations"]
            if "panda" not in arm:
                arm.move(next(iter(arm)), "panda")
    replay(Args(traj_path=str(source), obs_mode="state", target_control_mode="pd_ee_delta_pos",
                sim_backend="physx_cpu", use_first_env_state=True, save_traj=True,
                num_envs=1))
    converted = output / "source.state.pd_ee_delta_pos.physx_cpu.h5"
    converted_meta = json.loads(converted.with_suffix(".json").read_text())
    entries = []
    with h5py.File(converted, "r") as data, h5py.File(output / "episodes.h5.partial", "w") as final:
        for episode in converted_meta["episodes"]:
            identifier = episode["episode_id"]
            # The official saver renumbers successful trajectories in order.
            seed = episode["episode_seed"]
            source_entry = next(e for e in accepted.values() if e["seed"] == seed)
            group = data[f"traj_{identifier}"]
            obs, actions = group["obs"][:], group["actions"][:]
            eligible = bool(episode["success"]) and len(actions) <= 200
            entries.append({"episode_id": source_entry["episode_id"], "seed": seed,
                            "split": source_entry["split"], "steps": len(actions),
                            "replay_success": bool(episode["success"]), "within_episode_budget": eligible})
            if eligible:
                if len(obs) != len(actions) + 1 or not np.isfinite(obs).all() or not np.isfinite(actions).all():
                    raise ValueError("Invalid converted demonstration")
                dest = final.create_group(f"traj_{source_entry['episode_id']}")
                dest.create_dataset("observations", data=obs, compression="gzip")
                dest.create_dataset("actions", data=actions, compression="gzip")
    (output / "episodes.h5.partial").replace(output / "episodes.h5")
    env = make_env(EpisodeConfig(task=task, controller="pd_ee_delta_pos"))
    try:
        env.reset(seed=0)
        contract = environment_contract(env, EpisodeConfig(task=task, controller="pd_ee_delta_pos"))
    finally:
        env.close()
    entries = complete_entries(entries, accepted)
    partition.update(controller="pd_ee_delta_pos", contract=contract, episodes=entries,
                     dataset_sha256=file_hash(output / "episodes.h5"),
                     preparation="official joint-position to end-effector conversion with fresh scene resets",
                     source_partition_sha256=file_hash(Path("data/processed") / task / "joint-v2/manifest.json"))
    write_json(output / "manifest.json", partition)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    prepare(args.task, args.output)
