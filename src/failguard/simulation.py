import hashlib
import importlib.metadata
import json
import platform
import random

import gymnasium as gym
import mani_skill.envs  # Register simulator tasks.
import numpy as np
import torch


def seed_everything(seed):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def make_env(config):
    return gym.make(
        config.task, num_envs=1, robot_uids="panda", obs_mode="state",
        control_mode=config.controller, sim_backend="physx_cpu",
        render_backend="cpu" if config.render else "none",
        render_mode="rgb_array" if config.render else None,
        max_episode_steps=config.max_episode_steps,
    )


def json_value(value):
    if isinstance(value, torch.Tensor):
        return value.detach().cpu().numpy().tolist()
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, dict):
        return {str(key): json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_value(item) for item in value]
    return value


def environment_contract(env, config):
    base = env.unwrapped
    fields = []

    def visit(tree, prefix=""):
        for name, value in tree.items():
            key = f"{prefix}.{name}" if prefix else name
            if isinstance(value, dict):
                visit(value, key)
            else:
                fields.append({"name": key, "shape": list(value.shape[1:]),
                               "size": int(value.numel()), "dtype": str(value.dtype)})

    visit(base.get_obs(unflattened=True))
    contract = {
        "schema_version": 1, "task": config.task, "robot": "panda",
        "controller": config.controller, "obs_mode": "state",
        "observation_fields_in_flatten_order": fields,
        "action_shape": list(env.action_space.shape),
        "action_low": env.action_space.low.tolist(),
        "action_high": env.action_space.high.tolist(),
        "control_frequency_hz": base.control_freq,
        "simulation_frequency_hz": base.sim_freq,
        "episode_limit": config.max_episode_steps, "physics": "physx_cpu",
        "physics_configuration": json_value(base.sim_config.dict()),
        "platform": platform.system(),
        "packages": {name: importlib.metadata.version(name)
                     for name in ("mani-skill", "sapien", "torch", "numpy")},
    }
    contract["id"] = hashlib.sha256(json.dumps(contract, sort_keys=True).encode()).hexdigest()
    return contract


def hold_action(env):
    if env.unwrapped.control_mode == "pd_joint_pos":
        arm = env.unwrapped.agent.robot.get_qpos()[0, :7].cpu().numpy()
        return np.concatenate([arm, [1.0]]).astype(np.float32)
    return np.array([0, 0, 0, 1], dtype=np.float32)
