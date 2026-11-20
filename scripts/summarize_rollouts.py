"""Freeze the verified M4 dataset receipt and a portable experiment manifest."""

from collections import Counter
import json
from pathlib import Path

import numpy as np

from failguard.demonstrations import file_hash
from failguard.rollout_dataset import load_rollout_windows
from failguard.rollouts import validate_partitions
from failguard.runtime import write_json


if __name__ == "__main__":
    directory = Path("data/processed/stackcube-rollouts-v1")
    path = directory / "manifest.json"
    index = json.loads(path.read_text())
    assert file_hash(index["settings"]["checkpoint"]) == index["settings"]["checkpoint_sha256"]
    assert index["status"] == "complete" and len(index["episodes"]) == 566
    assert file_hash(directory / "episodes.h5") == index["dataset_sha256"]
    assert file_hash(directory / "collection-manifest.json") == index["collection_manifest_sha256"]
    audit = validate_partitions(index["episodes"], index["settings"])
    assert audit["partitions"] == {"train": 300, "validation": 60, "calibration": 80, "test": 126}
    videos = index["video_audit"]
    assert videos["status"] == "visually_audited" and videos["audited_failure_episodes"] == 24
    assert videos["distinct_failure_seeds"] == 24
    assert videos["systematic_label_boundary_error_found"] is False
    collection = directory / index["collection_root"]
    for recording in videos["recordings"]:
        assert file_hash(collection / recording["video"]) == recording["video_sha256"]
        assert recording["max_rendered_rerun_observation_drift"] == 0
    loader_checks = []
    for partition in index["settings"]["partitions"]:
        x, y, ids, times = load_rollout_windows(directory, partition)
        expected = index["statistics"][partition]["labels"]["physical/h15"]
        assert x.shape == (expected["history_samples"], 10, 52)
        assert np.isfinite(x).all() and set(y.tolist()) <= {0, 1}
        assert int(y.sum()) == expected["history_positive"]
        allowed = {e["case_id"] for e in index["episodes"] if e["partition"] == partition}
        assert set(ids) <= allowed and times.min() >= 9
        loader_checks.append({"partition": partition, "shape": list(x.shape), "positives": int(y.sum()),
                              "positive_fraction": float(y.mean()), "features_finite": True,
                              "input_fields": ["past/current state observation", "past/current base command"]})
    cells = []
    keys = sorted({(e["partition"], e["disturbance"]["family"], e["disturbance"]["severity"]) for e in index["episodes"]})
    for partition, family, severity in keys:
        selected = [e for e in index["episodes"] if (e["partition"], e["disturbance"]["family"], e["disturbance"]["severity"]) == (partition, family, severity)]
        cells.append({"partition": partition, "family": family, "severity": severity, "episodes": len(selected),
                      "successes": sum(e["summary"]["success"] for e in selected),
                      "trigger_reached": sum(e["summary"]["experiment"]["trigger_reached"] for e in selected),
                      "failure_event_counts": dict(Counter(v["type"] for e in selected for v in e["summary"]["experiment"]["failure_events"]))})
    portable = {"schema_version": 1, "dataset": index["dataset"], "collection_id": index["collection_id"],
                "settings": index["settings"], "dataset_manifest": str(path), "dataset_manifest_sha256": file_hash(path),
                "dataset_sha256": index["dataset_sha256"], "partition_audit": audit,
                "episodes": [{key: e[key] for key in ("case_id", "partition", "environment_seed", "policy_seed",
                                                      "disturbance", "group", "initial_physical_sha256", "artifact_sha256")}
                             for e in index["episodes"]]}
    manifest_path = Path("experiments/manifests/rollouts-v1.json")
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    write_json(manifest_path, portable)
    result = {"milestone": 4, "status": "verified", "dataset": index["dataset"],
              "dataset_manifest": str(path), "dataset_manifest_sha256": file_hash(path),
              "dataset_sha256": index["dataset_sha256"], "dataset_bytes": (directory / "episodes.h5").stat().st_size,
              "collection_id": index["collection_id"], "partition_audit": audit,
              "matched_initial_physical_states": index["matched_initial_physical_states"],
              "statistics": index["statistics"], "cells": cells, "loader_checks": loader_checks,
              "video_audit": {key: videos[key] for key in ("status", "reviewer", "method", "audited_failure_episodes",
                      "distinct_failure_seeds", "reviewed_event_types", "decoded_frames", "visually_inspected_frames",
                      "systematic_label_boundary_error_found", "review_notes_sha256", "limits")},
              "labels": {"horizons": [10, 15, 25], "primary": 15,
                         "target": index["settings"]["primary_events"], "stall_target_separate": True,
                         "timeout_outcome_separate": True, "complete_future_windows_only": True,
                         "post_onset_prediction_excluded": True, "pending_candidates_censored": True},
              "tests": json.loads(Path("experiments/results/milestone4-tests.json").read_text()),
              "limits": ["Only three training placement failures; subtype estimates will have substantial uncertainty",
                         "No test placement failures were observed; held-out placement-specific metrics are undefined",
                         "High severity is a declared held-out configuration shift; lower severities use independent test seeds",
                         "Calibration reference eligibility is conditioned on success and no confirmed event; all 80 pool episodes remain recorded",
                         "Adjacent temporal windows and paired conditions sharing a seed are dependent; analyze uncertainty by episode/seed",
                         "Boundary frame inspection with complete numerical checks does not replace a future independent human audit"]}
    write_json(Path("experiments/results/milestone4.json"), result)
    print(json.dumps({"partitions": audit, "loader_checks": loader_checks,
                      "video_audit": result["video_audit"], "output": "experiments/results/milestone4.json"}, indent=2))
