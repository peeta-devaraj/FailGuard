"""Paired continuations while a one-shot disturbance scheduler is active."""

import json
from pathlib import Path

import numpy as np
import torch

from failguard import snapshot
from failguard.bc import policy_from_checkpoint
from failguard.config import EpisodeConfig
from failguard.disturbances import DisturbanceConfig, DisturbanceExperiment
from failguard.runtime import write_json
from failguard.simulation import environment_contract, json_value, make_env, seed_everything


def check(family):
    seed_everything(0)
    generator = np.random.default_rng(0)
    config = EpisodeConfig(task="StackCube-v1", controller="pd_ee_delta_pos", seed=30000)
    experiment = DisturbanceExperiment(DisturbanceConfig(family=family, severity="high", seed=30000))
    policy = policy_from_checkpoint(torch.load("data/checkpoints/stackcube-bc-v1/policy.pt", map_location="cpu", weights_only=False))
    env = make_env(config)
    try:
        obs, _ = env.reset(seed=config.seed)
        experiment.reset(obs)
        contract = environment_contract(env, config)
        def step(index, observation):
            with torch.inference_mode():
                base = policy.act(observation).numpy()[0]
            executed, disturbance = experiment.before_step(env, observation, base, index)
            following, reward, terminated, truncated, info = env.step(executed)
            events = experiment.after_step(following, base, info, index, bool(truncated))
            return following, (executed, following.clone(), reward.clone(), json_value(disturbance), events,
                               experiment.phases.phase)
        index = 0
        while experiment.onset is None:
            obs, _ = step(index, obs)
            index += 1
        saved = snapshot.capture(env, contract, generator, policy, experiment)
        branches = []
        for _ in range(2):
            observation = snapshot.restore(env, contract, generator, saved, policy, experiment=experiment)
            rows = []
            for frame in range(index, index + 25):
                observation, record = step(frame, observation)
                rows.append(record)
            branches.append(rows)
        drift = 0.
        for a, b in zip(*branches):
            np.testing.assert_array_equal(a[0], b[0])
            torch.testing.assert_close(a[1], b[1], atol=1e-3, rtol=1e-4)
            torch.testing.assert_close(a[2], b[2], atol=1e-3, rtol=1e-4)
            assert a[3:] == b[3:]
            drift = max(drift, float((a[1] - b[1]).abs().max()))
        return {"family": family, "snapshot_frame": index, "onset": saved["experiment_state"]["onset"],
                "branch_steps": 25, "max_absolute_observation_drift": drift,
                "actions_phases_events_identical": True,
                "remaining_override_steps_at_snapshot": 2 if family == "grasp_disruption" else 0}
    finally:
        env.close()


if __name__ == "__main__":
    torch.set_num_threads(1)
    results = [check(family) for family in ("source_impulse", "grasp_disruption")]
    write_json(Path("experiments/results/disturbance-snapshot.json"), results)
    print(json.dumps(results, indent=2))
