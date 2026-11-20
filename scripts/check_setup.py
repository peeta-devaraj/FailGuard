"""Check the local simulator, demonstration files, CUDA, and video export."""

import argparse
import json
from copy import deepcopy
from pathlib import Path

import gymnasium as gym
import h5py
import imageio.v2 as imageio
import imageio_ffmpeg
import mani_skill.envs  # Registers the ManiSkill tasks with Gymnasium.
import numpy as np
import torch
import torchvision


TASKS = ("PickCube-v1", "StackCube-v1")
DATA = Path(__file__).resolve().parents[1] / "data"


def check_demonstrations(task):
    directory = DATA / "demos" / task / "motionplanning"
    metadata = json.loads((directory / "trajectory.json").read_text(encoding="utf-8"))
    assert metadata["env_info"]["env_id"] == task
    episodes = metadata["episodes"]
    with h5py.File(directory / "trajectory.h5", "r") as trajectories:
        assert len(trajectories) == len(episodes) and episodes
        assert all(f"traj_{episode['episode_id']}" in trajectories for episode in episodes)
        first = trajectories[f"traj_{episodes[0]['episode_id']}"]
        actions = first["actions"][:]
        assert len(actions) == episodes[0]["elapsed_steps"]
        assert np.isfinite(actions).all()
    print(f"{task}: {len(episodes)} official demonstrations; first actions {actions.shape}")


def check_simulation(task, render, control_mode, render_backend):
    env = gym.make(
        task,
        num_envs=1,
        obs_mode="state",
        control_mode=control_mode,
        sim_backend="physx_cpu",
        render_backend=render_backend if render else "none",
        render_mode="rgb_array" if render else None,
    )
    try:
        observation, _ = env.reset(seed=0)
        assert torch.isfinite(observation).all()
        state = deepcopy(env.unwrapped.get_state_dict())
        action = np.zeros(env.action_space.shape, dtype=np.float32)
        first_observation, *_ = env.step(action)
        env.unwrapped.set_state_dict(state)
        replay_observation, *_ = env.step(action)
        torch.testing.assert_close(first_observation, replay_observation, rtol=1e-4, atol=1e-4)
        print(f"{task}: CPU reset, step, and one-step state replay passed; state {tuple(observation.shape)}")

        if render:
            output = DATA / "setup-check" / f"{task}.mp4"
            output.parent.mkdir(parents=True, exist_ok=True)
            with imageio.get_writer(output, fps=20, macro_block_size=1) as writer:
                for _ in range(5):
                    pixels = env.render()[0].cpu().numpy()
                    assert pixels.ndim == 3 and pixels.shape[-1] == 3 and pixels.std() > 0
                    writer.append_data(pixels)
                    env.step(action)
            with imageio.get_reader(output) as reader:
                assert reader.count_frames() == 5
            print(f"{task}: Vulkan render and FFmpeg encode/decode passed ({output.name})")
    finally:
        env.close()


def check_demo_replay(task, render, control_mode, render_backend):
    from mani_skill.trajectory.replay_trajectory import Args, main as replay

    source = DATA / "demos" / task / "motionplanning"
    destination = DATA / "setup-check" / "replay" / task
    destination.mkdir(parents=True, exist_ok=True)
    metadata = json.loads((source / "trajectory.json").read_text(encoding="utf-8"))
    metadata["episodes"] = metadata["episodes"][:2]
    metadata["env_info"]["env_kwargs"].update(
        render_backend=render_backend if render else "none",
        max_episode_steps=200,
    )
    sample = destination / "trajectory.h5"
    with h5py.File(source / "trajectory.h5", "r") as original, h5py.File(sample, "w") as subset:
        for episode in metadata["episodes"]:
            name = f"traj_{episode['episode_id']}"
            original.copy(name, subset)
    sample.with_suffix(".json").write_text(json.dumps(metadata), encoding="utf-8")
    replay(Args(traj_path=str(sample), obs_mode="state", target_control_mode=control_mode,
                sim_backend="physx_cpu", use_first_env_state=True, count=2,
                save_traj=True, save_video=render, num_envs=1))
    converted = list(destination.glob(f"trajectory.state.{control_mode}*.json"))
    assert len(converted) == 1, "The replay utility did not produce converted demonstrations"
    result = json.loads(converted[0].read_text(encoding="utf-8"))
    assert len(result["episodes"]) == 2, "A demonstration failed during action replay"
    print(f"{task}: two official demonstrations replayed successfully with {control_mode}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cpu-only", action="store_true", help="Skip the PyTorch CUDA check.")
    parser.add_argument("--no-render", action="store_true", help="Run physics without Vulkan.")
    parser.add_argument("--control-mode", default="pd_joint_pos", help="Robot controller to exercise.")
    parser.add_argument("--render-backend", default="cpu", help="SAPIEN render device and image transfer backend.")
    parser.add_argument("--replay-demos", action="store_true", help="Replay two official demos per core task.")
    args = parser.parse_args()

    print(f"PyTorch {torch.__version__}, torchvision {torchvision.__version__}")
    if not args.cpu_only:
        assert torch.cuda.is_available(), "CUDA is unavailable to PyTorch"
        network = torch.nn.Linear(8, 2, device="cuda")
        loss = network(torch.ones((8, 8), device="cuda")).square().mean()
        loss.backward()
        assert torch.isfinite(network.weight.grad).all()
        print(f"CUDA {torch.version.cuda}: forward and backward passed on {torch.cuda.get_device_name()}")

    if not args.no_render:
        print(f"FFmpeg {imageio_ffmpeg.get_ffmpeg_version()}")
    for task in TASKS:
        check_demonstrations(task)
        check_simulation(task, render=not args.no_render, control_mode=args.control_mode,
                         render_backend=args.render_backend)
        if args.replay_demos:
            check_demo_replay(task, render=not args.no_render, control_mode=args.control_mode,
                              render_backend=args.render_backend)


if __name__ == "__main__":
    main()
