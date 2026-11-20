"""Freeze the implemented pre-M5 hardening evidence, including negative findings."""

import json
from pathlib import Path

import h5py
import numpy as np

from failguard.dataset_registry import load_monitor_windows, validate_registry
from failguard.demonstrations import file_hash
from failguard.runtime import write_json


def read(path):
    return json.loads(Path(path).read_text())


if __name__ == "__main__":
    profile = read("configs/pre_m5_hardening.json")
    settings, registry_audit = validate_registry("configs/monitor_data_v2.json")
    core_path = Path(settings["datasets"]["core_v1"])
    m4 = read("experiments/results/milestone4.json")
    assert file_hash(core_path / "episodes.h5") == profile["frozen_core_dataset_sha256"]
    assert file_hash(core_path / "manifest.json") == m4["dataset_manifest_sha256"]
    assert file_hash("data/checkpoints/stackcube-bc-v1/policy.pt") == profile["frozen_base_checkpoint_sha256"]
    indices = {name: read(Path(directory) / "manifest.json") for name, directory in settings["datasets"].items()}
    dataset_receipts = {name: {"manifest_sha256": file_hash(Path(settings["datasets"][name])/"manifest.json"),
                              "dataset_sha256": index["dataset_sha256"], "statistics": index["statistics"]}
                        for name, index in indices.items()}
    geometry = read("configs/placement_geometry_rule_v1.json")
    selection = read("experiments/manifests/geometry-stress-selection.json")
    assert selection["profile_sha256"] == file_hash("configs/placement_geometry_rule_v1.json")
    selected = {row["seed"]: row for rows in selection["selected"].values() for row in rows}
    with h5py.File(Path(settings["datasets"]["geometry_stress_v1"])/"episodes.h5", "r") as data:
        for entry in indices["geometry_stress_v1"]["episodes"]:
            obs = data[entry["group"]]["observations"][0]
            distance = float(np.linalg.norm(obs[25:27]-obs[32:34]))
            assert geometry["rule"]["minimum_source_target_xy_distance"] <= distance <= geometry["rule"]["maximum_source_target_xy_distance"]
            assert obs[32] < obs[25]
            assert selected[entry["environment_seed"]]["partition"] == entry["partition"]
            np.testing.assert_array_equal(obs[25:28], selected[entry["environment_seed"]]["source_xyz"])
            np.testing.assert_array_equal(obs[32:35], selected[entry["environment_seed"]]["target_xyz"])
    mixtures = {}
    for partition in ("train", "validation"):
        x, y, ids, times = load_monitor_windows("configs/monitor_data_v2.json", partition)
        assert x.shape[1:] == (10, 52) and np.isfinite(x).all()
        mixtures[partition] = {"episodes": sum(index["statistics"][partition]["episodes"] for index in indices.values()),
                               "histories": len(y), "positive_histories": int(y.sum()), "positive_fraction": float(y.mean()),
                               "placement_episodes": sum(index["statistics"][partition]["failure_events"].get("placement_failure", 0) for index in indices.values()),
                               "input_shape": list(x.shape), "normalization_fit": False}
    dense = read("experiments/results/dense-label-audit.json")
    replay = read("experiments/results/replay-matrix.json")
    bc = read("experiments/results/bc-training-seed-robustness.json")
    verification = read("experiments/results/verification.json")
    scoring = read("experiments/results/full-episode-scoring.json")
    assert verification["status"] == "passed" and not verification["unit_only"]
    assert scoring["status"] == "passed" and dense["status"] == "dense_visual_review_complete"
    assert replay["status"] == "passed" and replay["cold_pair_passes"] == replay["completed"]
    assert bc["status"] == "complete" and bc["frozen_base_equals_retrained_seed0_weights"]
    path = Path("experiments/manifests/monitor-data-v2.json")
    write_json(path, {"status": "frozen", "registry": settings, "audit": registry_audit,
                      "datasets": {name: {key: receipt[key] for key in ("manifest_sha256", "dataset_sha256")}
                                   for name, receipt in dataset_receipts.items()},
                      "normalization_and_class_weights": "Training union only", "evaluation_populations_separate": True})
    result = {"status": "implemented_and_verified", "scope": "Six improvements requested before Milestone 5",
              "baseline_commit": profile["baseline_git_commit"], "frozen_core_v1_unchanged": True,
              "frozen_base_policy_unchanged": True, "registry_audit": registry_audit, "datasets": dataset_receipts,
              "supervised_mixtures": mixtures, "new_episodes": registry_audit["episodes"]-566,
              "calibration_pool_episodes": sum(i["statistics"]["calibration"]["episodes"] for i in indices.values()),
              "calibration_reference_episodes": sum(i["statistics"]["calibration"]["calibration_reference_eligible"] for i in indices.values()),
              "dense_audit": {"segments": len(dense["cases"]), "frames": dense["contiguous_frames_reviewed"],
                              "deadline_sensitive_cases": dense["deadline_sensitive_cases"], "original_labels_unchanged": True},
              "replay": {key: replay[key] for key in ("requested", "completed", "skipped", "cold_pair_passes", "warm_strict_passes",
                                                      "warm_outcome_agreement_cases", "warm_final_success_agreement_cases")},
              "bc_seed_variation": bc["training_seed_variation"], "verification": verification,
              "geometry_selection_counts": selection["counts"],
              "source_sha256": {name: file_hash(name) for name in ("src/failguard/rollout_dataset.py", "src/failguard/dataset_registry.py",
                   "src/failguard/annotation_semantics.py", "src/failguard/verification.py", "src/failguard/rollouts.py", "scripts/verify.ps1")},
              "limits": ["Placement events remain sparse: six train, two validation and one geometry-test example; subtype conclusions remain exploratory",
                         "Geometry-based enrichment did not reproduce the 3/5 discovery-set placement association: only 1/40 training challenge episodes had placement failure",
                         "The operational 15-control placement deadline can precede eventual success; report deadline sensitivity and both timestamp references",
                         "Warm versus restored runs can differ in event/completion timing; controlled comparisons require restoration on both sides",
                         "Three BC seeds and ten disturbed development initializations per cell give limited precision",
                         "No independent human label audit or final monitor-performance claim is made"]}
    write_json(Path("experiments/results/pre-m5-hardening.json"), result)
    print(json.dumps({key: result[key] for key in ("status", "registry_audit", "new_episodes", "supervised_mixtures",
                                                "calibration_reference_episodes", "dense_audit", "replay")}, indent=2))
