"""Validate the end-effector controller and official demo conversion in WSL."""

import json
from pathlib import Path

import h5py
from mani_skill.trajectory.replay_trajectory import Args, main as replay


root = Path(__file__).resolve().parents[1] / "data"
for task in ("PickCube-v1", "StackCube-v1"):
    source = root / "demos" / task / "motionplanning"
    destination = root / "setup-check" / "wsl-replay" / task
    destination.mkdir(parents=True, exist_ok=True)
    metadata = json.loads((source / "trajectory.json").read_text())
    metadata["episodes"] = metadata["episodes"][:2]
    metadata["env_info"]["env_kwargs"].update(render_backend="none", max_episode_steps=200)
    sample = destination / "trajectory.h5"
    with h5py.File(source / "trajectory.h5", "r") as original, h5py.File(sample, "w") as subset:
        for episode in metadata["episodes"]:
            original.copy(f"traj_{episode['episode_id']}", subset)
    sample.with_suffix(".json").write_text(json.dumps(metadata))
    replay(Args(traj_path=str(sample), obs_mode="state", target_control_mode="pd_ee_delta_pos",
                sim_backend="physx_cpu", use_first_env_state=True, count=2, save_traj=True,
                num_envs=1))
    converted = list(destination.glob("trajectory.state.pd_ee_delta_pos*.json"))
    assert len(converted) == 1
    result = json.loads(converted[0].read_text())
    assert len(result["episodes"]) == 2, f"A demonstration failed conversion for {task}"
    print(f"{task}: two successful demos converted to pd_ee_delta_pos", flush=True)
