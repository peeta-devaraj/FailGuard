"""Oracle physical feasibility witnesses, outside learned/guarded evaluation.

Branch restoration is experimental setup. The continuation itself only moves the
robot using bounded EE commands, then resumes the frozen policy, within 200 steps.
"""

import argparse
import json
from pathlib import Path

import imageio.v2 as imageio
import numpy as np
import torch

from failguard import snapshot
from failguard.bc import policy_from_checkpoint
from failguard.config import EpisodeConfig
from failguard.demonstrations import file_hash
from failguard.disturbances import DisturbanceConfig, DisturbanceExperiment
from failguard.phases import geometry
from failguard.runtime import write_json
from failguard.simulation import environment_contract, json_value, make_env, seed_everything


CHECKPOINT = Path("data/checkpoints/stackcube-bc-v1/policy.pt")


def witness(row, output, render=False):
    output.mkdir(parents=True, exist_ok=False)
    seed_everything(0)
    generator = np.random.default_rng(0)
    config = EpisodeConfig(task="StackCube-v1", controller="pd_ee_delta_pos", seed=row["seed"], render=render)
    spec = DisturbanceConfig(**row["experiment"]["config"])
    experiment = DisturbanceExperiment(spec)
    saved = torch.load(CHECKPOINT, weights_only=False, map_location="cpu")
    policy = policy_from_checkpoint(saved)
    env = make_env(config)
    try:
        observation, _ = env.reset(seed=config.seed)
        experiment.reset(observation)
        contract = environment_contract(env, config)
        if contract["id"] != saved["settings"]["contract"]["id"]:
            raise ValueError("Frozen policy environment differs")
        step = 0
        physical_failure = next(event for event in row["experiment"]["failure_events"]
                                if event["type"] in ("grasp_failure", "object_drop", "placement_failure"))
        branch_not_before = physical_failure["confirmation_frame"] + 1
        while experiment.onset is None or step < max(experiment.onset + 5, branch_not_before):
            with torch.inference_mode():
                action = policy.act(observation).numpy()[0]
            executed, _ = experiment.before_step(env, observation, action, step)
            observation, _, terminated, truncated, info = env.step(executed)
            experiment.after_step(observation, action, info, step, bool(truncated))
            step += 1
            if bool(terminated) or bool(truncated):
                raise ValueError("Episode ended before branch boundary")
        branch_frame = step
        state = snapshot.capture(env, contract, generator, policy, experiment)
        snapshot.save(output / "branch-state.pt", state)
        branches = []
        for method in ("frozen_policy", "oracle_retract_then_frozen_policy"):
            observation = snapshot.restore(env, contract, generator, state, policy, experiment=experiment)
            # Oracle chooses retraction height from current geometry, then releases
            # and moves physically; no robot/object states are assigned here.
            target = geometry(observation)["tcp"].copy()
            target[2] = max(.16, target[2] + .1)
            writer = imageio.get_writer(output / f"{method}.mp4", fps=20) if render else None
            success = False
            rows = []
            try:
                for index in range(branch_frame, 200):
                    relative = index - branch_frame
                    if method.startswith("oracle") and relative < 16:
                        delta = (target - geometry(observation)["tcp"]) * 8
                        action = np.r_[np.clip(delta, -.5, .5), 1.].astype(np.float32)
                        mode = "physical_open_and_retract"
                    else:
                        if method.startswith("oracle") and relative == 16:
                            policy.reset()  # New inference after the physical continuation.
                        with torch.inference_mode():
                            action = policy.act(observation).numpy()[0]
                        mode = "frozen_policy"
                    before = observation
                    observation, reward, terminated, truncated, info = env.step(action)
                    success = bool(info["success"])
                    rows.append({"step_index": index, "mode": mode, "observation": before,
                                 "executed_action": action, "next_observation": observation,
                                 "reward": reward, "success": success, "evaluator_info": info})
                    if writer:
                        writer.append_data(env.render()[0].cpu().numpy())
                    if bool(terminated) or bool(truncated):
                        break
            finally:
                if writer:
                    writer.close()
            with (output / f"{method}.jsonl").open("x", encoding="utf-8") as stream:
                for record in rows:
                    stream.write(json.dumps(json_value(record), allow_nan=False) + "\n")
            branches.append({"method": method, "success": success, "continuation_steps": len(rows),
                             "total_episode_steps": branch_frame + len(rows),
                             "physical_intervention_steps": min(16, len(rows)) if method.startswith("oracle") else 0})
        result = {"family": row["family"], "severity": row["severity"], "seed": row["seed"],
                  "branch_frame": branch_frame, "disturbance_onset": state["experiment_state"]["onset"],
                  "confirmed_failure_before_branch": physical_failure,
                  "artifact_directory": str(output),
                  "external_force_consumed_before_snapshot": True,
                  "branch_state_sha256": file_hash(output / "branch-state.pt"),
                  "checkpoint_sha256": file_hash(CHECKPOINT), "branches": branches,
                  "scope": "Selected development feasibility witness; privileged geometry; experimental restore precedes each continuation; no restore during robot execution"}
        write_json(output / "result.json", result)
        return result
    finally:
        env.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pilot", type=Path, default=Path("experiments/results/disturbance-pilot-exploratory.json"))
    parser.add_argument("--directory", type=Path, default=Path("experiments/disturbance-pilot/recoverability"))
    parser.add_argument("--output", type=Path, default=Path("experiments/results/disturbance-recoverability.json"))
    parser.add_argument("--render", action="store_true")
    args = parser.parse_args()
    torch.set_num_threads(1)
    pilot = json.loads(args.pilot.read_text())
    clean = {r["seed"] for r in pilot["episodes"] if r["family"] == "none" and r["success"]}
    selected = []
    for family in ("source_impulse", "grasp_disruption"):
        for severity in ("medium", "high"):
            matches = [r for r in pilot["episodes"] if r["family"] == family and r["severity"] == severity
                       and not r["success"] and r["seed"] in clean]
            if matches:
                selected.append(matches[0])
    results = []
    for row in selected:
        result = witness(row, args.directory / f"{row['family']}-{row['severity']}-{row['seed']}", args.render)
        results.append(result)
        print(json.dumps(result), flush=True)
        write_json(args.output, {"selection": "First failing development scenario in each medium/high cell with a successful clean counterpart", "witnesses": results})
