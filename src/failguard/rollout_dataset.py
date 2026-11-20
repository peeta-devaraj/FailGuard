"""Validated episode storage and causal observation/base-action histories."""

from collections import Counter
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace

import h5py
import numpy as np

from . import snapshot
from .demonstrations import file_hash
from .disturbances import DisturbanceConfig, DisturbanceExperiment
from .events import flag
from .labels import REASONS, future_labels, history_indices
from .rollouts import artifact_hashes, digest, validate_partitions
from .runtime import write_json
from .simulation import json_value


PHASES = ("approach", "grasp", "lift", "alignment", "release", "complete")


def physical_digest(state):
    """Canonical hash includes names, shapes, dtypes and physical tensor values."""
    values = {}
    def visit(tree, prefix=""):
        for key in sorted(tree):
            name = f"{prefix}/{key}"
            value = tree[key]
            if isinstance(value, dict):
                visit(value, name)
            else:
                array = np.asarray(value)
                values[name] = {"shape": array.shape, "dtype": str(array.dtype), "value": array.tolist()}
    visit(state)
    return digest(values)


def validate_trace(rows, summary, case):
    steps = summary["steps"]
    if len(rows) != steps or not 1 <= steps <= 200:
        raise ValueError("Rollout length differs from summary or budget")
    observations = np.asarray([row["observation"] for row in rows], dtype=np.float32)
    following = np.asarray([row["next_observation"] for row in rows], dtype=np.float32)
    actions = np.asarray([row["base_action"] for row in rows], dtype=np.float32)
    executed = np.asarray([row["executed_action"] for row in rows], dtype=np.float32)
    if observations.shape != (steps, 1, 48) or following.shape != (steps, 1, 48):
        raise ValueError("Expected single-environment StackCube state")
    if actions.shape != (steps, 4) or executed.shape != (steps, 4):
        raise ValueError("Expected four end-effector commands per step")
    if any(not np.isfinite(value).all() for value in (observations, following, actions, executed)):
        raise ValueError("Non-finite observation/action")
    if abs(actions).max() > 1 or abs(executed).max() > 1:
        raise ValueError("Controller command outside declared bounds")
    if not np.array_equal(following[:-1], observations[1:]):
        raise ValueError("Observation chain is discontinuous")
    for step, row in enumerate(rows):
        if (row["step_index"] != step or row["environment_seed"] != case["environment_seed"]
                or row["policy_seed"] != case["policy_seed"] or row["task_phase"] not in PHASES
                or abs(row["simulation_time"] - step / 20) > 1e-9
                or (step < steps - 1 and (row["terminated"] or row["truncated"]))):
            raise ValueError("Trace timing, seed, phase or episode boundary is invalid")
    final = rows[-1]
    if (not (final["terminated"] or final["truncated"]) or final["task_success"] != summary["success"]
            or final["terminated"] != summary["terminated"] or final["truncated"] != summary["truncated"]):
        raise ValueError("Trace and terminal outcome disagree")
    # Reconstruct causal phases, perturbations and labels from the recorded data.
    mass = next((e.get("mass_kg", .064) for e in summary["experiment"]["disturbances"]), .064)
    env = SimpleNamespace(unwrapped=SimpleNamespace(sim_freq=100, cubeA=SimpleNamespace(
        _bodies=[SimpleNamespace(mass=mass)], apply_force=lambda force: None)))
    experiment = DisturbanceExperiment(DisturbanceConfig(**case["disturbance"]))
    experiment.reset(observations[0])
    for step, row in enumerate(rows):
        if row["task_phase"] != experiment.phases.phase:
            raise ValueError("Recorded phase is not causally reconstructible")
        changed, events = experiment.before_step(env, observations[step], actions[step], step)
        np.testing.assert_array_equal(changed, executed[step])
        if digest(json_value(events)) != digest(row["disturbance_event"]):
            raise ValueError("Recorded disturbance does not match the frozen scheduler")
        failures = experiment.after_step(following[step], actions[step], row["evaluator_info"], step, row["truncated"])
        if digest(json_value(failures)) != digest(row["failure_event"]):
            raise ValueError("Failure annotation differs from frozen event definitions")
    if digest(json_value(experiment.summary())) != digest(summary["experiment"]):
        raise ValueError("Episode summary does not match reconstructed labels/phases")
    return np.concatenate([observations[:, 0], following[-1]], axis=0), actions, executed


def pack_rollouts(collection, output, allow_incomplete=False):
    collection, output = Path(collection), Path(output)
    manifest_path = collection / "manifest.json"
    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes)
    if manifest["status"] != "complete" and not allow_incomplete:
        raise ValueError("Collection is incomplete")
    settings = manifest["settings"]
    partition_audit = validate_partitions(manifest["episodes"], settings)
    output.mkdir(parents=True, exist_ok=False)
    (output / "collection-manifest.json").write_bytes(manifest_bytes)
    entries = []
    physical_by_seed = {}
    partition_by_physical = {}
    video_manifest_path = collection / "audit/manifest.json"
    video_audit = json.loads(video_manifest_path.read_text()) if video_manifest_path.exists() else None
    video_by_case = {v["case_id"]: v for v in video_audit["recordings"]} if video_audit else {}
    targets = {"physical": tuple(settings["primary_events"]), "stall": tuple(settings["secondary_events"])}
    with h5py.File(output / "episodes.h5.partial", "w") as dataset:
        dataset.attrs.update(schema_version=1, dataset=settings["dataset"], collection_id=manifest["collection_id"],
                             phases_json=json.dumps(PHASES), censor_reasons_json=json.dumps(REASONS))
        for case in manifest["episodes"]:
            if case["status"] != "complete":
                continue
            directory = collection / case["run_directory"]
            if artifact_hashes(directory) != case["artifact_sha256"]:
                raise ValueError("Collected artifact checksum mismatch")
            rows = [json.loads(line) for line in (directory / "steps.jsonl").read_text().splitlines()]
            summary = case["summary"]
            observations, actions, executed = validate_trace(rows, summary, case)
            physical = physical_digest(snapshot.load(directory / "initial-state.pt")["physical_state"])
            seed = case["environment_seed"]
            if seed in physical_by_seed and physical_by_seed[seed] != physical:
                raise ValueError("Matched scenarios have different initial physical states")
            physical_by_seed[seed] = physical
            if physical in partition_by_physical and partition_by_physical[physical] != case["partition"]:
                raise ValueError("Identical initial physical states cross dataset partitions")
            partition_by_physical[physical] = case["partition"]
            group = dataset.create_group(case["case_id"])
            group.attrs.update(partition=case["partition"], environment_seed=seed, policy_seed=case["policy_seed"],
                               initial_physical_sha256=physical,
                               events_json=json.dumps(summary["experiment"]["failure_events"]),
                               pending_json=json.dumps(summary["experiment"]["unconfirmed_at_end"]))
            fields = {"observations": observations, "base_actions": actions, "executed_actions": executed,
                      "rewards": np.asarray([r["reward"] for r in rows], dtype=np.float32),
                      "phases": np.asarray([PHASES.index(r["task_phase"]) for r in rows], dtype=np.uint8),
                      **{key: np.asarray([r[key] for r in rows], dtype=bool)
                         for key in ("task_success", "terminated", "truncated")}}
            for key, value in fields.items():
                group.create_dataset(key, data=value, compression="gzip", compression_opts=4)
            evaluator = group.create_group("evaluator_only")
            for key in ("is_cubeA_grasped", "is_cubeA_on_cubeB", "is_cubeA_static"):
                evaluator.create_dataset(key, data=[flag(r["evaluator_info"], key) for r in rows], compression="gzip")
            counts = {}
            for target, kinds in targets.items():
                for horizon in settings["label_horizons"]:
                    labels = future_labels(summary["steps"], summary["experiment"]["failure_events"],
                                           summary["experiment"]["unconfirmed_at_end"], horizon, kinds)
                    label_group = group.create_group(f"labels/{target}/h{horizon}")
                    for name in ("values", "valid", "censor_reason"):
                        label_group.create_dataset(name, data=labels[name], compression="gzip")
                    ends = history_indices(summary["steps"], labels["valid"], settings["history_steps"])[:, -1]
                    label_group.create_dataset("history_end_indices", data=ends)
                    values = labels["values"]
                    counts[f"{target}/h{horizon}"] = {
                        "positive": int((values == 1).sum()), "negative": int((values == 0).sum()),
                        "censored": int((values == -1).sum()), "history_samples": len(ends),
                        "history_positive": int((values[ends] == 1).sum()),
                        "censor_reasons": {name: int((labels["censor_reason"] == number).sum())
                                           for name, number in REASONS.items() if number}}
            video = video_by_case.get(case["case_id"])
            if video and video["source_steps_sha256"] != case["artifact_sha256"]["steps.jsonl"]:
                raise ValueError("Audit video refers to different source actions")
            entries.append({**case, "video": video, "group": case["case_id"], "initial_physical_sha256": physical, "label_counts": counts})
            if len(entries) % 25 == 0:
                print(json.dumps({"packed": len(entries), "total": manifest.get("completed_episodes")}), flush=True)
    (output / "episodes.h5.partial").replace(output / "episodes.h5")
    index = {"schema_version": 1, "dataset": settings["dataset"], "status": "complete" if manifest["status"] == "complete" else "preflight",
             "collection_id": manifest["collection_id"], "settings": settings,
             "collection_root": Path(os.path.relpath(collection.resolve(), output.resolve())).as_posix(),
             "collection_manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(), "dataset_sha256": file_hash(output / "episodes.h5"),
             "label_sources_sha256": {path: file_hash(path) for path in ("src/failguard/labels.py", "src/failguard/rollout_dataset.py")},
             "partition_audit": partition_audit, "matched_initial_physical_states": True,
             "video_audit": video_audit,
             "episodes": entries, "statistics": dataset_statistics(entries, settings)}
    write_json(output / "manifest.json", index)
    return index


def dataset_statistics(entries, settings):
    result = {}
    for partition in settings["partitions"]:
        selected = [e for e in entries if e["partition"] == partition]
        stats = {"episodes": len(selected), "successes": sum(e["summary"]["success"] for e in selected),
                 "controls": sum(e["summary"]["steps"] for e in selected),
                 "failure_events": dict(Counter(v["type"] for e in selected for v in e["summary"]["experiment"]["failure_events"])),
                 "requested_disturbances": sum(e["disturbance"]["family"] != "none" for e in selected),
                 "reached_disturbances": sum(e["summary"]["experiment"]["trigger_reached"] for e in selected),
                 "calibration_reference_eligible": sum(e["calibration_reference_eligible"] for e in selected),
                 "labels": {}}
        stats["episodes_with_physical_events"] = sum(any(v["type"] in settings["primary_events"]
            for v in e["summary"]["experiment"]["failure_events"]) for e in selected)
        stats["successful_episodes_with_physical_events"] = sum(e["summary"]["success"] and any(
            v["type"] in settings["primary_events"] for v in e["summary"]["experiment"]["failure_events"]) for e in selected)
        first_types = []
        for entry in selected:
            physical = [v for v in entry["summary"]["experiment"]["failure_events"] if v["type"] in settings["primary_events"]]
            if physical:
                first_types.append(min(physical, key=lambda v: v["onset_frame"])["type"])
        stats["first_physical_event_types"] = dict(Counter(first_types))
        for target in ("physical", "stall"):
            for horizon in settings["label_horizons"]:
                key = f"{target}/h{horizon}"
                stats["labels"][key] = {name: sum(e["label_counts"][key][name] for e in selected)
                                        for name in ("positive", "negative", "censored", "history_samples", "history_positive")}
        result[partition] = stats
    return result


def validated_index(directory):
    """Verify dataset provenance before exposing either supervised or scoring data."""
    directory = Path(directory)
    index = json.loads((directory / "manifest.json").read_text())
    if index["status"] != "complete":
        raise ValueError("Training/evaluation requires a completed dataset version")
    validate_partitions(index["episodes"], index["settings"])
    if file_hash(directory / "episodes.h5") != index["dataset_sha256"]:
        raise ValueError("Dataset checksum mismatch")
    return index


def causal_features(group):
    observations, actions = group["observations"][:-1], group["base_actions"][:]
    if observations.shape != (len(actions), 48) or actions.shape[1:] != (4,):
        raise ValueError("Invalid causal feature dimensions")
    features = np.concatenate([observations, actions], axis=1).astype(np.float32)
    if not np.isfinite(features).all():
        raise ValueError("Non-finite causal input")
    return features


def iter_causal_episodes(directory, partition, history_steps=10, reference_only=False):
    """Full episode scoring inputs, independent of future labels and censor masks.

    All T decision rows are retained in `features`. GRU histories start after
    history_steps-1 warmup controls and continue through T-1, including the final
    H controls and post-event times. Evaluator/outcome fields never enter inputs.
    `reference_only` explicitly selects the declared nominal calibration subset;
    calling it on other partitions is rejected rather than silently filtering.
    """
    directory = Path(directory)
    index = validated_index(directory)
    if partition not in index["settings"]["partitions"]:
        raise ValueError("Unknown partition")
    if reference_only and partition != "calibration":
        raise ValueError("Reference filtering is only valid for calibration")
    with h5py.File(directory / "episodes.h5", "r") as dataset:
        if dataset.attrs["collection_id"] != index["collection_id"]:
            raise ValueError("Dataset and manifest collection identities differ")
        for entry in index["episodes"]:
            if entry["partition"] != partition:
                continue
            if reference_only and not entry.get("calibration_reference_eligible", False):
                continue
            group = dataset[entry["group"]]
            if group.attrs["partition"] != partition or group.attrs["environment_seed"] != entry["environment_seed"]:
                raise ValueError("Dataset group partition or seed differs from manifest")
            features = causal_features(group)
            history = history_indices(len(features), np.ones(len(features), dtype=bool), history_steps)
            yield {"case_id": entry["case_id"], "environment_seed": entry["environment_seed"],
                   "partition": partition, "features": features, "histories": features[history],
                   "decision_steps": history[:, -1], "total_control_steps": len(features)}


def load_rollout_windows(directory, partition="train", horizon=15, history_steps=10, target="physical"):
    """Supervised prediction inputs only; use iter_causal_episodes for alarm scoring.

    No phase labels, evaluator flags, outcomes, disturbance metadata or future
    observations are included in features. Fit any scaling on training data only.
    """
    directory = Path(directory)
    index = validated_index(directory)
    if partition not in index["settings"]["partitions"] or horizon not in index["settings"]["label_horizons"]:
        raise ValueError("Unknown partition or horizon")
    if target not in ("physical", "stall"):
        raise ValueError("Unknown prediction target")
    x, y, ids, times = [], [], [], []
    with h5py.File(directory / "episodes.h5", "r") as dataset:
        if dataset.attrs["collection_id"] != index["collection_id"]:
            raise ValueError("Dataset and manifest collection identities differ")
        for entry in index["episodes"]:
            if entry["partition"] != partition:
                continue
            group = dataset[entry["group"]]
            if group.attrs["partition"] != partition or group.attrs["environment_seed"] != entry["environment_seed"]:
                raise ValueError("Dataset group partition or seed differs from manifest")
            labels = group[f"labels/{target}/h{horizon}"]
            history = history_indices(len(group["base_actions"]), labels["valid"][:], history_steps)
            ends = history[:, -1]
            features = causal_features(group)
            x.append(features[history])
            y.append(labels["values"][:][ends])
            ids.extend([entry["case_id"]] * len(ends))
            times.extend(ends.tolist())
    if not x or not sum(len(values) for values in y):
        raise ValueError("Partition has no valid history windows")
    return np.concatenate(x), np.concatenate(y), np.asarray(ids), np.asarray(times)
