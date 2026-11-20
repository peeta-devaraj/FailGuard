"""Verify saved M5 monitors, latency and optional real WSL passive physics."""

import argparse
import cProfile
from dataclasses import replace
import io
import json
from pathlib import Path
import platform
import pstats
import time
import uuid

import numpy as np
import psutil
import torch

from failguard import snapshot
from failguard.bc import policy_from_checkpoint
from failguard.config import EpisodeConfig
from failguard.demonstrations import file_hash
from failguard.disturbances import DisturbanceConfig, DisturbanceExperiment
from failguard.monitors import load_monitor, score_episode
from failguard.rollout_dataset import iter_causal_episodes
from failguard.runtime import run_episode, write_json
from failguard.simulation import environment_contract, make_env, seed_everything
from failguard.verification import paired_continuations


SIGNALS = ("ensemble_score", "volatility_score", "failure_classifier_score")
BASE = "data/checkpoints/stackcube-bc-v1/policy.pt"


def check_scores(rows):
    for step, row in enumerate(rows):
        for signal, first in zip(SIGNALS, (0, 7, 9)):
            assert (row[signal] is not None) == (step >= first)
            assert row[signal] is None or np.isfinite(row[signal])


def check_artifacts(config):
    monitor = load_monitor(config)
    episode = next(iter_causal_episodes("data/processed/stackcube-rollouts-v1", "train"))
    features = episode["features"]
    first = score_episode(monitor, features)
    second = score_episode(monitor, features)
    assert first == second and len(first) == len(features)
    check_scores(first)
    saved = torch.load(BASE, map_location="cpu", weights_only=False)
    policies = [policy_from_checkpoint(saved) for _ in range(2)]
    monitor.reset()
    for step, row in enumerate(features):
        observation = torch.tensor(row[:48]).reshape(1, 48)
        with torch.inference_mode():
            expected = policies[0].act(observation)
            actual = policies[1].act(observation)
            torch.testing.assert_close(expected, actual, rtol=0, atol=0)
            monitor.observe(row[:48], actual.numpy()[0], step)
    return {"status": "passed", "controls": len(features), "repeat_scores_identical": True,
            "base_command_sequence_unchanged": True, "complete_episode_tail_retained": True}


def measure_latency(config):
    monitor = load_monitor(config)
    episode = next(iter_causal_episodes("data/processed/stackcube-rollouts-v1", "train"))
    features = episode["features"]
    score_episode(monitor, features)
    machine = {"platform": platform.platform(), "cpu_count": psutil.cpu_count(),
               "cpu_percent_before": psutil.cpu_percent(interval=1),
               "available_ram_bytes": psutil.virtual_memory().available,
               "torch_threads": torch.get_num_threads()}
    rounds = []
    for _ in range(5):
        monitor.reset()
        durations, outputs = [], []
        cpu_start = time.process_time()
        for step, row in enumerate(features):
            tick = time.perf_counter()
            output = monitor.observe(row[:48], row[48:], step)
            durations.append((time.perf_counter() - tick) * 1000)
            outputs.append(output)
        check_scores(outputs)
        rounds.append({"controls": len(outputs), "gru_predictions": max(0, len(outputs)-9),
                       "errors": 0, "p50_ms": float(np.percentile(durations, 50)),
                       "p95_ms": float(np.percentile(durations, 95)), "max_ms": max(durations),
                       "cpu_seconds": time.process_time()-cpu_start})
    profiler = cProfile.Profile()
    profiler.enable()
    score_episode(monitor, features)
    profiler.disable()
    stream = io.StringIO()
    pstats.Stats(profiler, stream=stream).strip_dirs().sort_stats("cumulative").print_stats(15)
    median = float(np.median([r["p95_ms"] for r in rounds]))
    return {"machine": machine, "rounds": rounds, "control_period_ms": 50,
            "median_round_p95_ms": median, "round_p95_range_ms": [min(r["p95_ms"] for r in rounds), max(r["p95_ms"] for r in rounds)],
            "median_p95_fraction_of_control_period": median/50,
            "all_round_p95_below_control_period": all(r["p95_ms"] < 50 for r in rounds),
            "scope": "Warmed CPU batch-one full observe: phase reconstruction, rolling windows, three BC predictions and GRU; excludes physics, file I/O and model loading",
            "untimed_profile": stream.getvalue(), "errors": 0}


def physics_checks(config, output):
    saved = torch.load(BASE, map_location="cpu", weights_only=False)
    monitor = load_monitor(config)
    results = []
    for seed, family in ((40000, "none"), (40016, "grasp_disruption")):
        runs = []
        for enabled in (False, True):
            policy = policy_from_checkpoint(saved)
            experiment = DisturbanceExperiment(DisturbanceConfig(family=family, severity="medium", seed=seed))
            settings = EpisodeConfig(task="StackCube-v1", controller="pd_ee_delta_pos", seed=seed,
                                     output_dir=str(output / "runs"))
            metadata = {"kind": "behavior_cloning", "checkpoint_sha256": file_hash(BASE),
                        "contract_id": saved["settings"]["contract"]["id"]}
            directory, summary = run_episode(settings, policy, metadata, experiment, monitor=monitor if enabled else None)
            rows = [json.loads(line) for line in (directory / "steps.jsonl").read_text().splitlines()]
            runs.append((directory, summary, rows))
        baseline, active = runs
        assert len(baseline[2]) == len(active[2])
        unchanged = ("observation", "base_action", "executed_action", "next_observation", "reward",
                     "task_success", "terminated", "truncated", "failure_event", "disturbance_event")
        for left, right in zip(baseline[2], active[2]):
            assert all(left[key] == right[key] for key in unchanged)
        features = np.asarray([np.r_[np.asarray(row["observation"]).reshape(-1), row["base_action"]]
                               for row in active[2]], dtype=np.float32)
        offline = score_episode(monitor, features)
        for row, expected in zip(active[2], offline):
            assert all(row[key] == expected[key] for key in SIGNALS)
            assert row["monitor_phase"] == expected["monitor_phase"]
        results.append({"seed": seed, "family": family, "controls": len(active[2]),
                        "identical_actions_observations_outcomes_events": True,
                        "offline_online_scores_identical": True,
                        "baseline_directory": str(baseline[0]), "monitored_directory": str(active[0]),
                        "baseline_wall_seconds": baseline[1]["wall_seconds"],
                        "monitored_wall_seconds": active[1]["wall_seconds"],
                        "runtime_monitor_measurements": {k:v for k,v in active[1].items() if "monitor" in k}})
    seed_everything(0)
    policy = policy_from_checkpoint(saved)
    monitor.reset()
    settings = EpisodeConfig(task="StackCube-v1", controller="pd_ee_delta_pos", seed=40000)
    env = make_env(settings)
    generator = np.random.default_rng(0)
    experiment = DisturbanceExperiment(DisturbanceConfig(family="grasp_disruption", severity="medium", seed=40000))
    try:
        observation, _ = env.reset(seed=40000)
        experiment.reset(observation)
        contract = environment_contract(env, settings)

        def advance(observation, step):
            with torch.inference_mode():
                action = policy.act(observation).numpy()[0]
            scores = monitor.observe(observation.numpy()[0], action, step)
            executed, _ = experiment.before_step(env, observation, action, step)
            following, reward, terminated, truncated, info = env.step(executed)
            experiment.after_step(following, action, info, step, bool(truncated))
            return following, {"scores": scores, "action": executed.tolist(),
                               "observation": following.numpy().tolist(), "ended": bool(terminated or truncated)}

        for step in range(20):
            observation, _ = advance(observation, step)
        state = snapshot.capture(env, contract, generator, policy, experiment, monitor=monitor)
        path = output / "monitor-branch-state.pt"
        snapshot.save(path, state)

        def continuation(observation):
            rows = []
            for step in range(20, 80):
                observation, row = advance(observation, step)
                rows.append(row)
                if row["ended"]:
                    break
            return rows

        branches = paired_continuations(env, contract, generator, snapshot.load(path),
            {"first": continuation, "second": continuation}, policy, experiment, monitor=monitor)
        assert branches["branches"]["first"] == branches["branches"]["second"]
        return {"status": "passed", "passive_comparisons": results,
                "restored_monitor_branches_identical": True,
                "restored_controls": len(branches["branches"]["first"]),
                "snapshot_sha256": file_hash(path), "branch_protocol": branches["protocol"]}
    finally:
        env.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="configs/monitors_v1.json")
    parser.add_argument("--physics", action="store_true")
    parser.add_argument("--latency", action="store_true")
    parser.add_argument("--output")
    args = parser.parse_args()
    torch.set_num_threads(1)
    output = Path(args.output or f"experiments/hardening/m5-check-{uuid.uuid4().hex[:10]}")
    output.mkdir(parents=True, exist_ok=False)
    report = {"status": "running", "monitor_config_sha256": file_hash(args.config)}
    try:
        report["artifacts"] = check_artifacts(args.config)
        if args.latency:
            report["latency"] = measure_latency(args.config)
            assert report["latency"]["all_round_p95_below_control_period"]
        if args.physics:
            report["physics"] = physics_checks(args.config, output)
        report["status"] = "passed"
    except BaseException as error:
        report.update(status="failed", error=f"{type(error).__name__}: {error}")
        raise
    finally:
        write_json(output / "verification.json", report)
    print(json.dumps({"status": report["status"], "output": str(output),
                      "physics": args.physics, "latency": args.latency}, indent=2))
