"""Control-boundary snapshots for the pinned, single-environment CPU simulator."""

from copy import deepcopy
from pathlib import Path
import random

import numpy as np
import torch


def wrappers(env):
    current = env
    while current is not current.unwrapped:
        yield current
        current = current.env


def capture(env, contract, generator, policy=None, experiment=None, monitor=None):
    base = env.unwrapped
    rng_names = ("_main_rng", "_episode_rng", "_batched_main_rng", "_batched_episode_rng")
    controller_fields = ("_step", "_start_qpos", "_target_qpos", "_step_size", "_target_pose")
    controllers = {
        name: {key: deepcopy(getattr(controller, key)) for key in controller_fields
               if hasattr(controller, key)}
        for name, controller in base.agent.controller.controllers.items()
    }
    return deepcopy({
        "version": 1, "contract_id": contract["id"],
        "policy_state": policy.get_state() if policy is not None else None,
        "experiment_state": experiment.get_state() if experiment is not None else None,
        "monitor_state": monitor.get_state() if monitor is not None else None,
        "physical_state": base.get_state_dict(),
        "controller_state": base.agent.get_controller_state(),
        "controller_fields": controllers,
        "drive_targets": base.agent.robot.get_drive_targets(),
        "drive_velocities": base.agent.robot.drive_velocities,
        "elapsed_steps": base._elapsed_steps,
        "seeds": {key: getattr(base, key) for key in ("_main_seed", "_episode_seed")},
        "environment_rng": {
            key: [rng.get_state() for rng in getattr(base, key).rngs]
            if key.startswith("_batched") else getattr(base, key).get_state()
            for key in rng_names
        },
        "wrapper_steps": [getattr(wrapper, "_elapsed_steps", None) for wrapper in wrappers(env)],
        "python_rng": random.getstate(), "numpy_rng": np.random.get_state(),
        "torch_rng": torch.get_rng_state(),
        "cuda_rng": torch.cuda.get_rng_state_all() if torch.cuda.is_available() else None,
        "action_rng": env.action_space.np_random.bit_generator.state,
        "observation_rng": env.observation_space.np_random.bit_generator.state,
        "generator_rng": generator.bit_generator.state,
    })


def restore(env, contract, generator, snapshot, policy=None, restore_policy=True,
            experiment=None, restore_experiment=True, monitor=None, restore_monitor=True):
    if snapshot["version"] != 1 or snapshot["contract_id"] != contract["id"]:
        raise ValueError("Snapshot environment contract does not match")
    if restore_policy and snapshot.get("policy_state") is not None and policy is None:
        raise ValueError("This snapshot requires the matching learned policy")
    if restore_experiment and snapshot.get("experiment_state") is not None and experiment is None:
        raise ValueError("This snapshot requires the matching disturbance experiment")
    if restore_monitor and snapshot.get("monitor_state") is not None and monitor is None:
        raise ValueError("This snapshot requires the matching passive monitor")
    if restore_monitor and monitor is not None and snapshot.get("monitor_state") is None:
        raise ValueError("This snapshot lacks passive monitor state")
    state = deepcopy(snapshot)
    # Rebuild both experimental branches to discard unexported PhysX contact caches.
    env.reset(seed=state["seeds"]["_episode_seed"], options={"reconfigure": True})
    base = env.unwrapped
    base.set_state_dict(state["physical_state"])
    base.agent.set_controller_state(state["controller_state"])
    for name, fields in state["controller_fields"].items():
        for key, value in fields.items():
            setattr(base.agent.controller.controllers[name], key, value)
    for index, joint in enumerate(base.agent.robot.active_joints):
        joint.set_drive_target(float(state["drive_targets"][0, index]))
        joint.set_drive_velocity_target(state["drive_velocities"][0, index])
    base._elapsed_steps = state["elapsed_steps"]
    for key, value in state["seeds"].items():
        setattr(base, key, value)
    for key, value in state["environment_rng"].items():
        if key.startswith("_batched"):
            for rng, rng_state in zip(getattr(base, key).rngs, value, strict=True):
                rng.set_state(rng_state)
        else:
            getattr(base, key).set_state(value)
    for wrapper, steps in zip(wrappers(env), state["wrapper_steps"], strict=True):
        if steps is not None:
            wrapper._elapsed_steps = steps
    env.action_space.np_random.bit_generator.state = state["action_rng"]
    env.observation_space.np_random.bit_generator.state = state["observation_rng"]
    generator.bit_generator.state = state["generator_rng"]
    if restore_policy and state.get("policy_state") is not None:
        policy.set_state(state["policy_state"])
    if restore_experiment and state.get("experiment_state") is not None:
        experiment.set_state(state["experiment_state"])
    if restore_monitor and state.get("monitor_state") is not None:
        monitor.set_state(state["monitor_state"])
    random.setstate(state["python_rng"])
    np.random.set_state(state["numpy_rng"])
    torch.set_rng_state(state["torch_rng"])
    if state["cuda_rng"] is not None:
        torch.cuda.set_rng_state_all(state["cuda_rng"])
    base._last_obs = base.get_obs()
    return base._last_obs


def save(path, snapshot):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + ".tmp")
    torch.save(snapshot, temporary)
    temporary.replace(path)


def load(path):
    # Snapshots contain Python/NumPy RNG objects. Load only locally trusted files.
    return torch.load(path, weights_only=False, map_location="cpu")
