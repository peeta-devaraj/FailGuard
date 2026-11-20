"""Assemble M5 completion evidence from saved, independently checkable artifacts."""

import argparse
import json
from pathlib import Path

import torch

from failguard.demonstrations import file_hash
from failguard.failure_model import FailureGRU
from failguard.monitors import load_monitor, registry_provenance
from failguard.runtime import write_json


def read(path):
    return json.loads(Path(path).read_text())


def summarize(verification, physics, latency, preservation, output):
    plan = read("configs/failure_model_v1.json")
    settings, registry = registry_provenance(plan["registry"])
    inference = read("configs/monitors_v1.json")
    monitor = load_monitor("configs/monitors_v1.json")
    statistics = read(plan["statistics"])
    training = []
    for seed in plan["training_seeds"]:
        directory = Path(f"experiments/failure-model/m5-v1-seed-{seed}")
        receipt = read(directory / "summary.json")
        records = [json.loads(line) for line in (directory / "training.jsonl").read_text().splitlines()]
        best = torch.load(directory / "best.pt", map_location="cpu", weights_only=False)
        last = torch.load(directory / "last.pt", map_location="cpu", weights_only=False)
        assert receipt["updates"] == last["step"] == plan["final_update_cap"]
        assert best["step"] == receipt["selected_update"] > 0
        assert best["settings"]["seed"] == seed
        for key in ("batch_size", "validation_interval", "learning_rate", "hidden_size", "history_steps",
                    "input_size", "horizon", "target", "gradient_clip", "device", "torch_threads"):
            assert best["settings"][key] == plan[key]
        assert best["settings"]["provenance"] == registry
        assert best["statistics_identity"] == statistics["identity"]
        assert file_hash(directory / "best.pt") == receipt["best_checkpoint_sha256"]
        chosen = max(records, key=lambda row: (row["validation"]["auprc"], -row["validation"]["bce"]))
        assert chosen["step"] == best["step"]
        torch.manual_seed(seed)
        untrained = FailureGRU(statistics["feature_mean"], statistics["feature_std"])
        assert any(not torch.equal(value, last["model"][name]) for name, value in untrained.state_dict().items())
        training.append({"seed": seed, "updates": last["step"], "selected_update": best["step"],
                         "best_checkpoint_sha256": receipt["best_checkpoint_sha256"],
                         "selected_validation": chosen["validation"], "baseline_validation": receipt["baseline"],
                         "training_validation_loop_seconds": receipt["training_seconds"],
                         "optimization_changes_parameters": True, "directory": str(directory)})
    primary = next(row for row in training if row["seed"] == plan["primary_training_seed"])
    assert inference["classifier_sha256"] == primary["best_checkpoint_sha256"]
    assert primary["selected_validation"]["auprc"] > primary["selected_validation"]["prevalence"]
    assert primary["selected_validation"]["auroc"] > .5
    evaluations = {}
    for partition in ("validation", "test"):
        directory = Path(f"experiments/monitor-evaluation/m5-v1-{partition}")
        result = read(directory / "metrics.json")
        assert result["status"] == "passed"
        assert result["monitor_config_sha256"] == file_hash("configs/monitors_v1.json")
        assert result["score_trace_sha256"] == file_hash(directory / "scores.jsonl")
        for population, observed in result["populations"].items():
            sources = settings["evaluation_groups"][population] if partition == "test" else [population]
            indices = [read(Path(settings["datasets"][name]) / "manifest.json") for name in sources]
            assert observed["episodes_scored"] == sum(index["statistics"][partition]["episodes"] for index in indices)
            assert observed["controls_scored"] == sum(index["statistics"][partition]["controls"] for index in indices)
            expected = sum(index["statistics"][partition]["labels"]["physical/h15"]["history_samples"] for index in indices)
            assert all(signal["decisions"] == expected for signal in observed["signals"].values())
        evaluations[partition] = result
    verified = read(verification)
    assert verified["status"] == "passed" and not verified["unit_only"]
    assert verified["tests"]["failures"] == verified["tests"]["errors"] == verified["tests"]["skipped"] == 0
    for gate in ("scoring", "learned_policy_physics_smoke", "monitor_artifacts", "passive_monitor_physics_smoke"):
        assert verified[gate] == "passed"
    physical = read(physics)
    assert physical["status"] == physical["physics"]["status"] == "passed"
    assert physical["physics"]["restored_monitor_branches_identical"]
    for row in physical["physics"]["passive_comparisons"]:
        assert row["identical_actions_observations_outcomes_events"] and row["offline_online_scores_identical"]
    timing = read(latency)
    assert timing["status"] == "passed" and timing["latency"]["errors"] == 0
    assert timing["latency"]["all_round_p95_below_control_period"]
    preserved = read(preservation)
    assert not preserved["changed_original_data_files"] and not preserved["verification_input_mismatches"]
    profile = read("configs/pre_m5_hardening.json")
    assert file_hash("data/checkpoints/stackcube-bc-v1/policy.pt") == profile["frozen_base_checkpoint_sha256"]
    sources = ["src/failguard/bc.py", "src/failguard/monitors.py", "src/failguard/failure_model.py",
               "src/failguard/runtime.py", "src/failguard/snapshot.py", "src/failguard/verification.py",
               "src/failguard/cli.py", "scripts/prepare_monitors.py", "scripts/train_failure_model.py",
               "scripts/evaluate_monitors.py", "scripts/check_monitors.py", "scripts/verify.ps1",
               "configs/monitor_ensemble_v1.json", "configs/monitors_v1.json", "configs/failure_model_v1.json"]
    result = {"status": "implemented_and_verified", "scope": "Milestone 5 FG-027 through FG-031 only",
              "monitor_identity": monitor.identity, "primary_seed": plan["primary_training_seed"],
              "statistics": {key: statistics[key] for key in ("identity", "training_rows", "training_histories",
                  "training_positive_histories", "positive_weight", "phase_counts", "action_std", "phase_energy")},
              "training": training, "evaluations": evaluations, "verification": verified,
              "physics_and_wsl_latency": physical, "windows_latency": timing["latency"],
              "preservation": preserved, "registry_provenance": registry,
              "source_sha256": {path: file_hash(path) for path in sources},
              "completion_gate": "Three finite traceable held-out scores, saved trained classifier, nontrivial validation discriminator, passive physics invariance and complete verification",
              "limits": ["Placement examples remain sparse and operational deadline labels can precede eventual success",
                         "Disagreement and volatility are individual ranking signals, with negative results retained",
                         "Window metrics describe correlated decisions; intervals cluster whole environment seeds",
                         "No calibration, threshold, alert, fusion, recovery or M6 false-alarm claim",
                         "Three GRU seeds and two passive development scenarios provide limited variability/physics coverage",
                         "Warmed latency is not a hard realtime guarantee; live logger timing is reported separately"]}
    write_json(Path(output), result)
    print(json.dumps({"status": result["status"], "tests": verified["tests"],
                      "primary_selected_update": primary["selected_update"], "output": str(output)}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--verification", default="experiments/results/milestone5-verification.json")
    parser.add_argument("--physics", default="experiments/hardening/m5-physics-latency-v2/verification.json")
    parser.add_argument("--latency", default="experiments/hardening/m5-interface-latency-v1/verification.json")
    parser.add_argument("--preservation", default="experiments/results/milestone5-preservation.json")
    parser.add_argument("--output", default="experiments/results/milestone5.json")
    args = parser.parse_args()
    torch.set_num_threads(1)
    summarize(args.verification, args.physics, args.latency, args.preservation, args.output)
