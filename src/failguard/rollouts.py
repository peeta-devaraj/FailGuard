"""Frozen-policy collection plans and episode-level provenance checks."""

from collections import Counter
import hashlib
import json
from pathlib import Path

from .demonstrations import file_hash
from .disturbances import DisturbanceConfig, DisturbanceExperiment
from .runtime import run_episode, write_json
from .config import EpisodeConfig


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def plan_collection(settings):
    cases = []
    for partition, spec in settings["partitions"].items():
        cells = [("none", "low")] if spec["clean"] else []
        cells += [(family, severity) for family in ("source_impulse", "grasp_disruption")
                  for severity in spec["severities"]]
        seeds = spec.get("explicit_environment_seeds", list(range(spec["start_seed"], spec["start_seed"] + spec["seed_count"])))
        if (len(seeds) != spec["seed_count"] or len(set(seeds)) != len(seeds)
                or any(type(seed) is not int or not 0 <= seed < 2**32 for seed in seeds)):
            raise ValueError("Explicit environment seeds must be unique integers matching seed_count")
        for seed in seeds:
            for family, severity in cells:
                config = DisturbanceConfig(family=family, severity=severity, seed=seed)
                scenario = {"environment_seed": seed, "policy_seed": settings["policy_seed"],
                            "disturbance": config.to_dict()}
                cases.append({"case_id": digest(scenario)[:24], "partition": partition,
                              **scenario, "status": "pending", "attempts": []})
    validate_partitions(cases, settings)
    return cases


def validate_partitions(cases, settings):
    identifiers, seeds, scenarios = set(), {}, {}
    required = {"train", "validation", "calibration", "test"}
    if set(settings["partitions"]) != required:
        raise ValueError("Exactly train/validation/calibration/test partitions required")
    for case in cases:
        partition, seed = case["partition"], case["environment_seed"]
        if partition not in required or case["case_id"] in identifiers:
            raise ValueError("Duplicate episode or unknown partition")
        identifiers.add(case["case_id"])
        if seed in seeds and seeds[seed] != partition:
            raise ValueError("Environment seed crosses dataset partitions")
        seeds[seed] = partition
        if any(low <= seed <= high for low, high in settings["excluded_seed_ranges_inclusive"]):
            raise ValueError("Collection overlaps a prior development/evaluation seed")
        spec = DisturbanceConfig(**case["disturbance"])
        if partition != "test" and spec.severity in settings["reserved_configuration_severities"]:
            raise ValueError("Held-out disturbance configuration leaked outside test")
        if partition == "calibration" and spec.family != "none":
            raise ValueError("Calibration pool must be unperturbed")
        key = digest({"environment_seed": seed, "disturbance": spec.to_dict()})
        if key in scenarios:
            raise ValueError("Duplicate seed/disturbance scenario")
        scenarios[key] = partition
    return {"episodes": len(cases), "partitions": dict(Counter(c["partition"] for c in cases)),
            "unique_environment_seeds": len(seeds), "seed_overlap": False,
            "prior_seed_overlap": False, "held_out_high_severity": True}


def artifact_hashes(directory):
    return {name: file_hash(directory / name)
            for name in ("manifest.json", "contract.json", "initial-state.pt", "steps.jsonl", "summary.json")}


def validate_case_run(directory, case, settings, contract_id):
    metadata = json.loads((directory / "manifest.json").read_text())
    if metadata["status"] != "complete":
        raise ValueError("Rollout was not completed")
    config = metadata["config"]
    if (config["seed"] != case["environment_seed"] or config["policy_seed"] != case["policy_seed"]
            or config["task"] != "StackCube-v1" or config["controller"] != "pd_ee_delta_pos"
            or config["max_episode_steps"] != 200
            or DisturbanceConfig(**metadata["experiment"]) != DisturbanceConfig(**case["disturbance"])
            or metadata["policy"]["checkpoint_sha256"] != settings["checkpoint_sha256"]
            or metadata["contract_id"] != contract_id):
        raise ValueError("Completed rollout differs from requested scenario")
    summary = json.loads((directory / "summary.json").read_text())
    if not 1 <= summary["steps"] <= 200 or not (summary["terminated"] or summary["truncated"]):
        raise ValueError("Incomplete episode boundary")
    return summary


def collect(settings_path, output, resume=False, limit=None):
    import torch
    from .bc import policy_from_checkpoint

    settings_path, output = Path(settings_path), Path(output)
    settings = json.loads(settings_path.read_text())
    planned = plan_collection(settings)
    checkpoint_path = Path(settings["checkpoint"])
    if file_hash(checkpoint_path) != settings["checkpoint_sha256"]:
        raise ValueError("Frozen policy checksum differs")
    sources = {str(path): file_hash(path) for path in [Path(settings["protocol"]), *map(Path, (
        "src/failguard/runtime.py", "src/failguard/phases.py", "src/failguard/events.py",
        "src/failguard/disturbances.py", "src/failguard/rollouts.py", "src/failguard/simulation.py",
        "src/failguard/bc.py", "src/failguard/snapshot.py", "src/failguard/config.py"))]}
    identity = digest({"settings": settings, "sources": sources})
    manifest_path = output / "manifest.json"
    if resume:
        manifest = json.loads(manifest_path.read_text())
        if manifest["collection_id"] != identity:
            raise ValueError("Collection code/configuration changed; use a new dataset version")
        validate_partitions(manifest["episodes"], settings)
        keys = ("case_id", "partition", "environment_seed", "policy_seed", "disturbance")
        if digest([{key: case[key] for key in keys} for case in manifest["episodes"]]) != digest(
                [{key: case[key] for key in keys} for case in planned]):
            raise ValueError("Stored episode plan differs from frozen settings")
    else:
        output.mkdir(parents=True, exist_ok=False)
        manifest = {"schema_version": 1, "dataset": settings["dataset"], "status": "collecting",
                    "collection_id": identity, "settings": settings, "sources": sources,
                    "partition_audit": validate_partitions(planned, settings), "episodes": planned}
        write_json(manifest_path, manifest)
    torch.set_num_threads(1)
    checkpoint = torch.load(checkpoint_path, map_location="cpu", weights_only=False)
    policy = policy_from_checkpoint(checkpoint)
    contract_id = checkpoint["settings"]["contract"]["id"]
    metadata = {"kind": "behavior_cloning", "checkpoint": str(checkpoint_path.resolve()),
                "checkpoint_sha256": settings["checkpoint_sha256"], "training_seed": 0,
                "contract_id": contract_id}
    completed_this_run = 0
    for case in manifest["episodes"]:
        if case["status"] == "complete":
            directory = output / case["run_directory"]
            if artifact_hashes(directory) != case["artifact_sha256"]:
                raise ValueError("Previously completed rollout artifacts changed")
            continue
        if limit is not None and completed_this_run >= limit:
            break
        case_root = output / "raw" / case["case_id"]
        # Adopt a complete run if interrupted between runtime completion and the
        # atomic collection-manifest write. Failed attempts remain on disk.
        candidates = [path.parent for path in case_root.glob("*/manifest.json")
                      if json.loads(path.read_text())["status"] == "complete"]
        if len(candidates) > 1:
            raise ValueError("Ambiguous completed attempts for one scenario")
        if candidates:
            directory = candidates[0]
        else:
            case["status"] = "running"
            write_json(manifest_path, manifest)
            experiment = DisturbanceExperiment(DisturbanceConfig(**case["disturbance"]))
            config = EpisodeConfig(task="StackCube-v1", controller="pd_ee_delta_pos",
                                   seed=case["environment_seed"], policy_seed=case["policy_seed"],
                                   output_dir=str(case_root))
            try:
                directory, _ = run_episode(config, policy, metadata, experiment)
            except BaseException as error:
                case["status"] = "failed"
                case["attempts"].append({"status": "failed", "error": f"{type(error).__name__}: {error}"})
                write_json(manifest_path, manifest)
                raise
        summary = validate_case_run(directory, case, settings, contract_id)
        case.update(status="complete", run_directory=directory.relative_to(output).as_posix(),
                    artifact_sha256=artifact_hashes(directory), summary=summary,
                    video=None, calibration_reference_eligible=(case["partition"] == "calibration"
                    and summary["success"] and not summary["experiment"]["failure_events"]))
        case["attempts"].append({"status": "complete", "run_directory": case["run_directory"]})
        completed_this_run += 1
        manifest["completed_episodes"] = sum(c["status"] == "complete" for c in manifest["episodes"])
        write_json(manifest_path, manifest)
        print(json.dumps({"completed": manifest["completed_episodes"], "total": len(manifest["episodes"]),
                          "partition": case["partition"], "seed": case["environment_seed"],
                          "family": case["disturbance"]["family"], "severity": case["disturbance"]["severity"],
                          "success": summary["success"],
                          "events": [e["type"] for e in summary["experiment"]["failure_events"]]}), flush=True)
    manifest["status"] = "complete" if all(c["status"] == "complete" for c in manifest["episodes"]) else "collecting"
    write_json(manifest_path, manifest)
    return manifest
