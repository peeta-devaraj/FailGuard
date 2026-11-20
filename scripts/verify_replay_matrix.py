"""Long, paired contact-state continuations with explicit warm/cold diagnostics."""

import argparse
import json
import uuid
from pathlib import Path

import numpy as np
import torch

from failguard import snapshot
from failguard.bc import policy_from_checkpoint
from failguard.config import EpisodeConfig
from failguard.demonstrations import file_hash
from failguard.disturbances import DisturbanceConfig, DisturbanceExperiment
from failguard.runtime import write_json
from failguard.simulation import environment_contract, json_value, make_env, seed_everything
from failguard.verification import paired_continuations


GROUPS = {"joint_position_radians": slice(0, 9), "joint_velocity_rad_per_s": slice(9, 18),
          "tcp_position_metres": slice(18, 21), "source_position_metres": slice(25, 28),
          "target_position_metres": slice(32, 35)}


def compare(left, right):
    count = min(len(left), len(right))
    mismatches, action_mismatches, outcome_mismatches, flag_mismatches = [], [], [], []
    maxima = {key: 0. for key in GROUPS}
    max_obs, max_action, max_reward = 0., 0., 0.
    for index, (a, b) in enumerate(zip(left, right)):
        delta = abs(a["observation"] - b["observation"])
        max_obs = max(max_obs, float(delta.max()))
        for name, positions in GROUPS.items():
            maxima[name] = max(maxima[name], float(delta[positions].max()))
        action_delta = float(abs(a["executed_action"] - b["executed_action"]).max())
        max_action = max(max_action, action_delta)
        max_reward = max(max_reward, abs(a["reward"] - b["reward"]))
        if not np.allclose(a["observation"], b["observation"], atol=1e-3, rtol=1e-4) or abs(a["reward"]-b["reward"]) > 1e-3:
            mismatches.append(index)
        if not np.array_equal(a["executed_action"], b["executed_action"]):
            action_mismatches.append(index)
        if a["outcome"] != b["outcome"]:
            outcome_mismatches.append(index)
        if a["evaluator_flags"] != b["evaluator_flags"]:
            flag_mismatches.append(index)
    def event_signature(rows):
        return [(event["type"], event["onset_frame"], event["confirmation_frame"])
                for row in rows for event in row["events"]]
    return {"compared_steps": count, "lengths": [len(left), len(right)], "length_match": len(left) == len(right),
            "final_task_success_match": bool(left and right and left[-1]["outcome"][0] == right[-1]["outcome"][0]),
            "terminal_outcomes": [left[-1]["outcome"] if left else None, right[-1]["outcome"] if right else None],
            "max_observation_drift": max_obs, "max_reward_drift": max_reward, "max_action_drift": max_action,
            "group_maxima": maxima, "tolerance_mismatch_steps": mismatches,
            "action_mismatch_steps": action_mismatches, "outcome_mismatch_steps": outcome_mismatches,
            "evaluator_flag_mismatch_steps": flag_mismatches,
            "event_timing_match": event_signature(left) == event_signature(right),
            "phase_sequence_match": [r["phase"] for r in left] == [r["phase"] for r in right],
            "strict_observation_pass": not mismatches and len(left) == len(right)}


def run_matrix(quick=False, output=None):
    settings = json.loads(Path("configs/pre_m5_hardening.json").read_text())
    checkpoint_path = Path("data/checkpoints/stackcube-bc-v1/policy.pt")
    assert file_hash(checkpoint_path) == settings["frozen_base_checkpoint_sha256"]
    saved = torch.load(checkpoint_path, weights_only=False, map_location="cpu")
    policy = policy_from_checkpoint(saved)
    profile = settings["replay"]
    output = Path(output) if output else Path("experiments/hardening/replay-quick" if quick else "experiments/hardening/replay-matrix") / uuid.uuid4().hex[:10]
    output.mkdir(parents=True, exist_ok=False)
    results, skipped = [], []
    seeds = profile["seeds"][:1] if quick else profile["seeds"]
    frames = [20] if quick else profile["snapshot_frames"]
    families = ["grasp_disruption"] if quick else profile["families"]
    for seed in seeds:
        for family in families:
            seed_everything(0)
            generator = np.random.default_rng(0)
            experiment = DisturbanceExperiment(DisturbanceConfig(family=family, severity=profile["severity"], seed=seed))
            config = EpisodeConfig(task="StackCube-v1", controller="pd_ee_delta_pos", seed=seed)
            env = make_env(config)
            policy.reset()
            try:
                observation, _ = env.reset(seed=seed)
                experiment.reset(observation)
                contract = environment_contract(env, config)
                assert contract["id"] == saved["settings"]["contract"]["id"]
                def advance(observation, index):
                    with torch.inference_mode():
                        base = policy.act(observation).numpy()[0]
                    executed, perturbations = experiment.before_step(env, observation, base, index)
                    following, reward, terminated, truncated, info = env.step(executed)
                    events = experiment.after_step(following, base, info, index, bool(truncated))
                    return following, {"observation": following.numpy()[0].copy(), "executed_action": executed.copy(),
                        "reward": float(reward), "outcome": (bool(info["success"]), bool(terminated), bool(truncated)),
                        "evaluator_flags": {key: bool(info[key]) for key in ("is_cubeA_grasped", "is_cubeA_on_cubeB", "is_cubeA_static")},
                        "phase": experiment.phases.phase, "events": events, "disturbances": perturbations}
                natural, states = [], {}
                for step in range(200):
                    observation, row = advance(observation, step)
                    natural.append(row)
                    ended = row["outcome"][1] or row["outcome"][2]
                    if step + 1 in frames and not ended:
                        states[step + 1] = snapshot.capture(env, contract, generator, policy, experiment)
                    if ended:
                        break
                for frame in frames:
                    if frame not in states:
                        skipped.append({"seed": seed, "family": family, "frame": frame, "reason": "episode ended before active branch boundary"})
                        continue
                    state = states[frame]
                    directory = output / f"{seed}-{family}-{frame}"
                    directory.mkdir()
                    snapshot.save(directory / "branch-state.pt", state)
                    def continuation(observation):
                        rows = []
                        end = min(200, frame + 40) if quick else 200
                        for step in range(frame, end):
                            observation, row = advance(observation, step)
                            rows.append(row)
                            if row["outcome"][1] or row["outcome"][2]:
                                break
                        return rows
                    paired = paired_continuations(env, contract, generator, state,
                        {"cold_0": continuation, "cold_1": continuation}, policy, experiment)
                    branches = list(paired["branches"].values())
                    for branch_index, rows in enumerate(branches):
                        with (directory / f"cold-{branch_index}.jsonl").open("w") as stream:
                            for row in rows:
                                stream.write(json.dumps(json_value(row)) + "\n")
                    reference = natural[frame:frame + len(branches[0])] if quick else natural[frame:]
                    with (directory / "warm-reference.jsonl").open("w") as stream:
                        for item in reference:
                            stream.write(json.dumps(json_value(item)) + "\n")
                    cold = compare(*branches)
                    warm = compare(reference, branches[0])
                    passed = (cold["strict_observation_pass"] and not cold["action_mismatch_steps"]
                              and not cold["outcome_mismatch_steps"] and not cold["evaluator_flag_mismatch_steps"]
                              and cold["event_timing_match"] and cold["phase_sequence_match"])
                    row = {"seed": seed, "family": family, "snapshot_frame": frame,
                           "phase": state["experiment_state"]["phases"]["phase"], "cold_pair_pass": passed,
                           "branch_protocol": paired["protocol"],
                           "cold_pair": cold, "warm_versus_cold": warm, "directory": str(directory)}
                    results.append(row)
                    write_json(output / "partial.json", {"cases": results, "skipped": skipped})
                    print(json.dumps({"seed": seed, "family": family, "frame": frame, "phase": row["phase"],
                                      "cold_pass": passed, "cold_drift": cold["max_observation_drift"],
                                      "warm_drift": warm["max_observation_drift"], "warm_outcome_match": not warm["outcome_mismatch_steps"]}), flush=True)
            finally:
                env.close()
    report = {"status": "passed" if all(r["cold_pair_pass"] for r in results) else "failed", "quick": quick,
              "requested": len(seeds)*len(families)*len(frames), "completed": len(results), "skipped": skipped,
              "cold_pair_passes": sum(r["cold_pair_pass"] for r in results),
              "warm_strict_passes": sum(r["warm_versus_cold"]["strict_observation_pass"] for r in results),
              "warm_outcome_agreement_cases": sum(not r["warm_versus_cold"]["outcome_mismatch_steps"] and r["warm_versus_cold"]["length_match"] for r in results),
              "warm_final_success_agreement_cases": sum(r["warm_versus_cold"]["final_task_success_match"] for r in results),
              "cases": results, "rule": "Cold/cold comparison is the controlled branch contract. Warm/cold diagnostics retain every mismatch; strict tolerances are unchanged."}
    path = Path("experiments/results/replay-quick.json" if quick else "experiments/results/replay-matrix.json")
    write_json(path, report)
    if report["status"] != "passed":
        raise AssertionError("Controlled cold-branch contract failed; see saved matrix")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--output")
    args = parser.parse_args()
    torch.set_num_threads(1)
    run_matrix(args.quick, args.output)
