"""Replay official demonstrations into the foundation observation/action contract."""

import hashlib
import json
from pathlib import Path
import time

import h5py
import numpy as np
import torch

from .config import EpisodeConfig
from .runtime import write_json
from .simulation import environment_contract, make_env, seed_everything


def file_hash(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_state(group):
    return {key: read_state(value) if isinstance(value, h5py.Group) else value[0]
            for key, value in group.items()}


def prepare_demos(task, output, train_count=220, validation_count=30, test_count=30):
    if min(train_count, validation_count, test_count) < 1:
        raise ValueError("Each dataset partition must contain episodes")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    source = Path("data/demos") / task / "motionplanning/trajectory.h5"
    metadata_path = source.with_suffix(".json")
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    # Seed groups stay intact even if a future source has multiple demonstrations per seed.
    groups = {}
    for episode in metadata["episodes"]:
        if episode["success"] and episode["control_mode"] == "pd_joint_pos":
            groups.setdefault(episode["episode_seed"], []).append(episode)
    ordered = np.random.default_rng(20261118).permutation(sorted(groups))
    count = train_count + validation_count + test_count
    if count > len(ordered):
        raise ValueError("Not enough distinct initialization seeds")
    split_by_seed = dict(zip(ordered[:count], ["train"] * train_count
                            + ["validation"] * validation_count + ["test"] * test_count))
    config = EpisodeConfig(task=task)
    seed_everything(0)
    env = make_env(config)
    started = time.perf_counter()
    entries = []
    try:
        env.reset(seed=0)
        contract = environment_contract(env, config)
        with h5py.File(source, "r") as raw, h5py.File(output / "episodes.h5.partial", "w") as processed:
            for seed, split in split_by_seed.items():
                for episode in groups[int(seed)]:
                    identifier = episode["episode_id"]
                    group = raw[f"traj_{identifier}"]
                    actions = group["actions"][:].astype(np.float32)
                    if actions.shape != (episode["elapsed_steps"], *env.action_space.shape):
                        raise ValueError(f"Invalid action shape in demonstration {identifier}")
                    if not np.isfinite(actions).all():
                        raise ValueError("Non-finite demonstration actions")
                    # Fresh contact caches prevent the preceding episode's grasp flag
                    # from contaminating this episode's initial observation.
                    env.reset(seed=int(seed), options={"reconfigure": True})
                    state = read_state(group["env_states"])
                    articulation_names = list(env.unwrapped.get_state_dict()["articulations"])
                    if set(state["articulations"]) != set(articulation_names):
                        if len(articulation_names) != 1 or len(state["articulations"]) != 1:
                            raise ValueError("Unsupported robot articulation mapping")
                        state["articulations"] = {articulation_names[0]: next(iter(state["articulations"].values()))}
                    env.unwrapped.set_state_dict(state)
                    env.unwrapped.agent.controller.reset()
                    observations = [env.unwrapped.get_obs()[0].cpu().numpy().copy()]
                    success = False
                    for action in actions:
                        obs, _, _, _, info = env.step(action)
                        observations.append(obs[0].cpu().numpy().copy())
                        success = bool(info["success"].item())
                    observations = np.asarray(observations, dtype=np.float32)
                    if not np.isfinite(observations).all():
                        raise ValueError("Non-finite replay observations")
                    entry = {"episode_id": identifier, "seed": int(seed), "split": split,
                             "steps": len(actions), "replay_success": success,
                             "within_episode_budget": len(actions) <= config.max_episode_steps}
                    entries.append(entry)
                    if success and entry["within_episode_budget"]:
                        dest = processed.create_group(f"traj_{identifier}")
                        dest.create_dataset("observations", data=observations, compression="gzip")
                        dest.create_dataset("actions", data=actions, compression="gzip")
                    if len(entries) % 20 == 0:
                        print(f"{task}: replayed {len(entries)}/{count} demos", flush=True)
        (output / "episodes.h5.partial").replace(output / "episodes.h5")
        manifest = {
            "version": 1, "task": task, "controller": "pd_joint_pos", "contract": contract,
            "source_revision": "d674485bbffdd533914e52d272fdda34c0515608",
            "source_h5_sha256": file_hash(source), "source_json_sha256": file_hash(metadata_path),
            "dataset_sha256": file_hash(output / "episodes.h5"),
            "split_seed": 20261118, "episodes": entries,
            "preparation": "action replay with fresh scene per episode; pre-action observations and final outcome validation",
            "development_seeds": list(range(10000, 10010)),
            "held_out_seeds": list(range(20000, 20030)),
            "wall_seconds": time.perf_counter() - started,
        }
        write_json(output / "manifest.json", manifest)
        print(json.dumps({"task": task, "replayed": len(entries),
                          "successful": sum(e["replay_success"] for e in entries)}), flush=True)
    finally:
        env.close()


def load_partition(directory, split, train_count=None):
    directory = Path(directory)
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    entries = [e for e in manifest["episodes"] if e["split"] == split and e["replay_success"]
               and e.get("within_episode_budget", e.get("steps", 0) <= 200)]
    if train_count is not None:
        entries = entries[:train_count]
        if len(entries) != train_count:
            raise ValueError("Insufficient successful demonstration episodes")
    if not entries:
        raise ValueError(f"Empty partition {split}")
    observations, actions = [], []
    with h5py.File(directory / "episodes.h5", "r") as data:
        for entry in entries:
            group = data[f"traj_{entry['episode_id']}"]
            obs, act = group["observations"][:], group["actions"][:]
            if len(obs) != len(act) + 1:
                raise ValueError("Demonstration observation/action alignment differs")
            observations.append(obs[:-1])
            actions.append(act)
    return np.concatenate(observations), np.concatenate(actions), entries, manifest
