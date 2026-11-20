"""Score complete episodes and report separate H=15 anticipation metrics."""

import argparse
import json
from pathlib import Path
import time

import h5py
import numpy as np
from sklearn.metrics import average_precision_score, roc_auc_score
import torch

from failguard.dataset_registry import validate_registry
from failguard.demonstrations import file_hash
from failguard.monitors import load_monitor, score_episode
from failguard.rollout_dataset import iter_causal_episodes, validated_index
from failguard.runtime import write_json


SIGNALS = ("ensemble_score", "volatility_score", "failure_classifier_score")


def predictive_metrics(targets, scores):
    targets, scores = np.asarray(targets), np.asarray(scores)
    if not len(targets):
        return {"decisions": 0, "positive_decisions": 0, "prevalence": None,
                "auroc": None, "auprc": None}
    if not np.isfinite(scores).all() or not np.isin(targets, [0, 1]).all():
        raise ValueError("Metrics require finite scores and binary targets")
    both = len(np.unique(targets)) == 2
    return {"decisions": len(targets), "positive_decisions": int(targets.sum()),
            "prevalence": float(targets.mean()),
            "auroc": float(roc_auc_score(targets, scores)) if both else None,
            "auprc": float(average_precision_score(targets, scores)) if targets.any() else None}


def grouped_metrics(targets, scores, seeds, repetitions=200):
    targets, scores, seeds = map(np.asarray, (targets, scores, seeds))
    result = predictive_metrics(targets, scores)
    unique = np.unique(seeds)
    result["environment_seed_groups"] = len(unique)
    rng = np.random.default_rng(20261118)
    groups = [np.flatnonzero(seeds == seed) for seed in unique]
    estimates = {"auroc": [], "auprc": []}
    for _ in range(repetitions if len(unique) else 0):
        positions = np.concatenate([groups[i] for i in rng.integers(len(groups), size=len(groups))])
        metric = predictive_metrics(targets[positions], scores[positions])
        for name in estimates:
            if metric[name] is not None:
                estimates[name].append(metric[name])
    result["seed_cluster_bootstrap"] = {
        "requested_repetitions": repetitions,
        "rule": "Resample whole environment-seed groups, retaining all matched episodes and overlapping decisions",
        "percentile_95": {name: list(map(float, np.percentile(values, [2.5, 97.5]))) if values else None
                          for name, values in estimates.items()},
        "defined_repetitions": {name: len(values) for name, values in estimates.items()}}
    return result


def evaluate(config, registry_path, output, partition="validation", repetitions=200):
    if partition not in ("validation", "test"):
        raise ValueError("M5 predictive evaluation is restricted to validation/test")
    settings, audit = validate_registry(registry_path)
    monitor = load_monitor(config)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    groups = (settings["evaluation_groups"] if partition == "test" else
              {name: [name] for name in settings["sources"]["validation"]})
    report = {"partition": partition, "monitor_config_sha256": file_hash(config), "registry_audit": audit,
              "horizon": 15, "target": "physical", "common_metric_first_step": 9,
              "metric_rule": "Frozen valid H=15 anticipation targets only; all three scores on the same decision rows",
              "exposure_rule": "Raw score traces retain every control, including warmup, tails and post-event decisions",
              "score_interpretation": "Individual predictive associations; no calibrated thresholds, fusion or alarm-rate claims",
              "populations": {}}
    started = time.perf_counter()
    with (output / "scores.jsonl").open("x", encoding="utf-8") as trace:
        for population, names in groups.items():
            targets, seeds = [], []
            scores = {name: [] for name in SIGNALS}
            episodes = controls = tails = post_event = 0
            placement_episodes = 0
            for name in names:
                directory = Path(settings["datasets"][name])
                index = validated_index(directory)
                entries = {e["case_id"]: e for e in index["episodes"]}
                with h5py.File(directory / "episodes.h5", "r") as dataset:
                    for episode in iter_causal_episodes(directory, partition):
                        entry = entries[episode["case_id"]]
                        group = dataset[entry["group"]]
                        labels = group["labels/physical/h15/values"][:]
                        valid = group["labels/physical/h15/valid"][:]
                        rows = score_episode(monitor, episode["features"])
                        assert len(rows) == episode["total_control_steps"]
                        physical = [e for e in entry["summary"]["experiment"]["failure_events"]
                                    if e["type"] in index["settings"]["primary_events"]]
                        onset = min((e["onset_frame"] for e in physical), default=len(rows))
                        placement_episodes += any(e["type"] == "placement_failure" for e in physical)
                        for step, row in enumerate(rows):
                            for signal in SIGNALS:
                                expected_ready = step >= {"ensemble_score": 0, "volatility_score": 7,
                                                          "failure_classifier_score": 9}[signal]
                                value = row[signal]
                                assert (value is not None) == expected_ready
                                assert value is None or np.isfinite(value)
                            trace.write(json.dumps({"population": population, "dataset": name,
                                "case_id": episode["case_id"], "environment_seed": episode["environment_seed"],
                                "step_index": step, **row}, allow_nan=False) + "\n")
                            if step >= 9 and valid[step]:
                                targets.append(int(labels[step]))
                                seeds.append(episode["environment_seed"])
                                for signal in SIGNALS:
                                    scores[signal].append(row[signal])
                        episodes += 1
                        controls += len(rows)
                        tails += min(15, len(rows))
                        post_event += max(0, len(rows) - onset)
            report["populations"][population] = {
                "episodes_scored": episodes, "controls_scored": controls,
                "final_15_controls_retained": tails, "post_event_controls_retained": post_event,
                "placement_episodes": placement_episodes,
                "signals": {name: grouped_metrics(targets, values, seeds, repetitions) for name, values in scores.items()}}
            print(json.dumps({"population": population, "episodes": episodes, "controls": controls,
                              "signals": {name: {key: value for key, value in result.items()
                                                  if key in ("auroc", "auprc", "prevalence")}
                                          for name, result in report["populations"][population]["signals"].items()}}), flush=True)
    report.update(status="passed", elapsed_seconds=time.perf_counter() - started,
                  score_trace_sha256=file_hash(output / "scores.jsonl"))
    write_json(output / "metrics.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="configs/monitors_v1.json")
    parser.add_argument("--registry", default="configs/monitor_data_v2.json")
    parser.add_argument("--partition", choices=("validation", "test"), default="validation")
    parser.add_argument("--output", required=True)
    parser.add_argument("--bootstrap", type=int, default=200)
    args = parser.parse_args()
    torch.set_num_threads(1)
    evaluate(args.config, args.registry, args.output, args.partition, args.bootstrap)
