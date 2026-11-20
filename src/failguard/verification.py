"""Branch replay checks for recorded demonstration actions and environment RNGs."""

import random
from pathlib import Path

import h5py
import numpy as np
import torch

from . import snapshot
from .simulation import environment_contract, make_env, seed_everything


def paired_continuations(env, contract, generator, state, runners, policy=None, experiment=None, monitor=None):
    """Restore before EVERY experimental continuation, including the baseline.

    A warm pre-snapshot continuation is not an interchangeable paired reference:
    unexported contact state can alter future contact queries and event timing.
    Callers retain each branch's own outcome/event annotations.
    """
    branches = {}
    for name, runner in runners.items():
        options = {"experiment": experiment}
        if monitor is not None:
            options["monitor"] = monitor
        observation = snapshot.restore(env, contract, generator, state, policy, **options)
        branches[name] = runner(observation)
    return {"protocol": "cold_restore_before_each_continuation_v1",
            "snapshot_frame": int(state["elapsed_steps"].item()), "branches": branches}


def replay_run(directory, strict=True):
    import json
    import hashlib
    from .config import EpisodeConfig

    directory = Path(directory)
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    config = EpisodeConfig(**manifest["config"])
    with (directory / "initial-state.pt").open("rb") as stream:
        digest = hashlib.sha256(stream.read()).hexdigest()
    if digest != manifest["initial_state_file_sha256"]:
        raise ValueError("Initial snapshot checksum mismatch")
    if "steps_sha256" in manifest:
        if hashlib.sha256((directory / "steps.jsonl").read_bytes()).hexdigest() != manifest["steps_sha256"]:
            raise ValueError("Recorded step log checksum mismatch")
    env = make_env(config)
    try:
        env.reset(seed=config.seed)
        contract = environment_contract(env, config)
        if contract["id"] != manifest["contract_id"]:
            raise ValueError("Recorded environment contract differs from this runtime")
        snapshot.restore(env, contract, np.random.default_rng(config.policy_seed),
                         snapshot.load(directory / "initial-state.pt"), restore_policy=False,
                         restore_experiment=False, restore_monitor=False)
        drift = 0.0
        position_drift = 0.0
        reward_drift = 0.0
        mismatch_steps = []
        outcome_mismatches = []
        steps = 0
        with (directory / "steps.jsonl").open(encoding="utf-8") as log:
            for line in log:
                row = json.loads(line)
                from .disturbances import apply_logged_force
                for event in row.get("disturbance_event") or []:
                    apply_logged_force(env, event)
                obs, reward, terminated, truncated, info = env.step(np.asarray(row["executed_action"], dtype=np.float32))
                expected = torch.as_tensor(row["next_observation"], dtype=obs.dtype)
                drift = max(drift, float((obs.cpu() - expected).abs().max()))
                # Exclude joint velocities only from the additional geometric
                # diagnostic; the strict full-observation check remains intact.
                positions = torch.cat([obs.cpu()[..., :9], obs.cpu()[..., 18:]], dim=-1)
                expected_positions = torch.cat([expected[..., :9], expected[..., 18:]], dim=-1)
                position_drift = max(position_drift, float((positions - expected_positions).abs().max()))
                reward_drift = max(reward_drift, abs(reward.item() - row["reward"]))
                close = bool(torch.isclose(obs.cpu(), expected, atol=1e-3, rtol=1e-4).all())
                if not close or abs(reward.item() - row["reward"]) > 1e-3:
                    mismatch_steps.append(row["step_index"])
                    if strict:
                        raise AssertionError(f"Replay tolerance exceeded at step {row['step_index']}; observation drift {drift}")
                if (terminated.item() != row["terminated"] or truncated.item() != row["truncated"]
                        or bool(info["success"]) != row["task_success"]):
                    outcome_mismatches.append(row["step_index"])
                    if strict:
                        raise AssertionError(f"Replay outcome differs at step {row['step_index']}")
                steps += 1
        return {"steps": steps, "max_absolute_observation_drift": drift,
                "max_absolute_nonvelocity_observation_drift": position_drift,
                "max_absolute_reward_drift": reward_drift,
                "tolerance_mismatch_steps": mismatch_steps, "outcome_mismatch_steps": outcome_mismatches,
                "replay": "passed" if not mismatch_steps and not outcome_mismatches else "tolerance_exceeded",
                "strict": strict}
    finally:
        env.close()


def verify_snapshot(config, output):
    seed_everything(config.policy_seed)
    generator = np.random.default_rng(config.policy_seed)
    env = make_env(config)
    try:
        env.reset(seed=config.seed)
        contract = environment_contract(env, config)
        demo = Path("data/demos") / config.task / "motionplanning/trajectory.h5"
        if config.controller != "pd_joint_pos":
            demo = Path("data/setup-check/wsl-replay") / config.task / "trajectory.state.pd_ee_delta_pos.physx_cpu.h5"
        with h5py.File(demo, "r") as data:
            actions = data["traj_0/actions"][:]
        for action in actions[:15]:
            env.step(action)
        saved = snapshot.capture(env, contract, generator)
        snapshot.save(output, saved)

        def branch():
            results = []
            for action in actions[15:40]:
                obs, reward, terminated, truncated, _ = env.step(action)
                results.append((obs.clone(), reward.clone(), terminated.clone(), truncated.clone()))
            base = env.unwrapped
            draws = [random.random(), np.random.random(), torch.rand(1).item(), generator.random(),
                     base._main_rng.rand(), base._episode_rng.rand(),
                     base._batched_main_rng[0].rand(), base._batched_episode_rng[0].rand(),
                     env.action_space.sample().tolist()]
            return results, draws

        snapshot.restore(env, contract, generator, snapshot.load(output))
        first, first_draws = branch()
        snapshot.restore(env, contract, generator, snapshot.load(output))
        assert int(env.unwrapped.elapsed_steps.item()) == 15
        restored = snapshot.capture(env, contract, generator)
        assert restored["wrapper_steps"] == saved["wrapper_steps"]
        second, second_draws = branch()
        assert first_draws == second_draws, "RNG continuation differs after restore"
        drift = max(float((a[0] - b[0]).abs().max()) for a, b in zip(first, second, strict=True))
        for a, b in zip(first, second, strict=True):
            torch.testing.assert_close(a[0], b[0], rtol=1e-4, atol=1e-3)
            torch.testing.assert_close(a[1], b[1], rtol=1e-4, atol=1e-3)
            assert torch.equal(a[2], b[2]) and torch.equal(a[3], b[3])
        # Check that restoring the counter preserves the final truncation boundary.
        snapshot.restore(env, contract, generator, saved)
        env.unwrapped._elapsed_steps.fill_(199)
        for wrapper in snapshot.wrappers(env):
            if hasattr(wrapper, "_elapsed_steps"):
                wrapper._elapsed_steps = 199
        end = snapshot.capture(env, contract, generator)
        _, _, _, first_truncated, _ = env.step(actions[15])
        snapshot.restore(env, contract, generator, end)
        _, _, _, second_truncated, _ = env.step(actions[15])
        assert first_truncated.item() and second_truncated.item()
        return {"task": config.task, "controller": config.controller, "branch_steps": len(first),
                "max_absolute_observation_drift": drift, "absolute_tolerance": 1e-3,
                "rng_continuation": "passed", "episode_limit_restore": "passed"}
    finally:
        env.close()
