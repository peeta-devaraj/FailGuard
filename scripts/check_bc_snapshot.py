"""Verify a frozen BC policy and its queued actions across restored branches."""

import argparse
from pathlib import Path

import numpy as np
import torch

from failguard import snapshot
from failguard.bc import policy_from_checkpoint
from failguard.config import EpisodeConfig
from failguard.demonstrations import file_hash
from failguard.runtime import write_json
from failguard.simulation import environment_contract, make_env, seed_everything


def check(checkpoint_path, output):
    checkpoint = torch.load(checkpoint_path, map_location="cpu", weights_only=False)
    settings = checkpoint["settings"]
    policy = policy_from_checkpoint(checkpoint)
    torch.set_num_threads(1)
    seed_everything(0)
    generator = np.random.default_rng(0)
    env = make_env(EpisodeConfig(task=settings["task"], controller=settings["controller"]))
    try:
        obs, _ = env.reset(seed=0)
        contract = environment_contract(env, EpisodeConfig(task=settings["task"], controller=settings["controller"]))
        if contract["id"] != settings["contract"]["id"]:
            raise ValueError("Checkpoint environment differs")
        for _ in range(13):
            with torch.inference_mode():
                action = policy.act(obs).numpy()[0]
            obs, *_ = env.step(action)
        state = snapshot.capture(env, contract, generator, policy)
        output = Path(output)
        output.parent.mkdir(parents=True, exist_ok=True)
        snapshot.save(output.with_suffix(".pt"), state)

        def branch():
            observation = snapshot.restore(env, contract, generator, snapshot.load(output.with_suffix(".pt")), policy)
            records = []
            for _ in range(25):
                with torch.inference_mode():
                    action = policy.act(observation).numpy()[0]
                observation, reward, terminated, truncated, _ = env.step(action)
                records.append((action.copy(), observation.clone(), reward.clone(), terminated.clone(), truncated.clone()))
            return records

        first, second = branch(), branch()
        for left, right in zip(first, second, strict=True):
            np.testing.assert_array_equal(left[0], right[0])
            for a, b in zip(left[1:], right[1:], strict=True):
                torch.testing.assert_close(a, b, rtol=1e-4, atol=1e-3)
        result = {"checkpoint_sha256": file_hash(checkpoint_path), "branch_steps": 25,
                  "pending_actions_at_snapshot": len(state["policy_state"]["pending_actions"]),
                  "max_observation_drift": max(float((a[1] - b[1]).abs().max()) for a, b in zip(first, second)),
                  "action_sequence_identical": True}
        write_json(output, result)
        print(result)
    finally:
        env.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--checkpoint", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    check(args.checkpoint, args.output)
