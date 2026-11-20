"""Frozen passive scores from causal observations and base commands only."""

from collections import deque
from copy import deepcopy
import hashlib
import json
from pathlib import Path

import numpy as np
import torch

from .bc import policy_from_checkpoint
from .dataset_registry import load_monitor_windows, validate_registry
from .demonstrations import file_hash
from .phases import PhaseTracker
from .rollout_dataset import PHASES, iter_causal_episodes


SIGNALS = ("ensemble_score", "volatility_score", "failure_classifier_score")


def content_identity(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def registry_provenance(registry_path):
    settings, audit = validate_registry(registry_path)
    datasets = {name: {"manifest_sha256": file_hash(Path(path) / "manifest.json"),
                       "dataset_sha256": file_hash(Path(path) / "episodes.h5")}
                for name, path in settings["datasets"].items()}
    frozen_path = Path("experiments/manifests/monitor-data-v2.json")
    if Path(registry_path).resolve() == Path("configs/monitor_data_v2.json").resolve():
        if not frozen_path.is_file():
            raise ValueError("Frozen monitor registry manifest is missing")
        frozen = json.loads(frozen_path.read_text())
        if frozen["status"] != "frozen" or frozen["registry"] != settings or frozen["datasets"] != datasets:
            raise ValueError("Frozen monitor registry identities changed")
    return settings, {"registry_sha256": file_hash(registry_path), "datasets": datasets, "audit": audit}


def load_ensemble(path):
    config = json.loads(Path(path).read_text())
    members = config["members"]
    if sorted(row["seed"] for row in members) != [0, 1, 2] or len({row["checkpoint_sha256"] for row in members}) != 3:
        raise ValueError("Exactly three distinct frozen BC replicas required")
    if file_hash(config["base_checkpoint"]) != config["base_checkpoint_sha256"]:
        raise ValueError("Frozen base checkpoint changed")
    policies = []
    for row in members:
        if file_hash(row["checkpoint"]) != row["checkpoint_sha256"]:
            raise ValueError("Ensemble member checksum mismatch")
        saved = torch.load(row["checkpoint"], map_location="cpu", weights_only=False)
        settings = saved["settings"]
        if (saved["step"] != 10000 or settings["seed"] != row["seed"] or settings["demonstrations"] != 200
                or settings["controller"] != "pd_ee_delta_pos" or settings["task"] != "StackCube-v1"
                or settings["features"] != "gated" or settings["chunk_size"] != 8
                or settings["contract"]["id"] != config["contract_id"]):
            raise ValueError("Ensemble member prediction contract differs")
        policy = policy_from_checkpoint(saved)
        policy.requires_grad_(False)
        policies.append(policy)
    return policies


def fit_monitor_statistics(registry_path, ensemble_path):
    settings, provenance = registry_provenance(registry_path)
    load_ensemble(ensemble_path)
    rows, energies, phase_names, cases = [], [], [], []
    for name in settings["sources"]["train"]:
        for episode in iter_causal_episodes(settings["datasets"][name], "train"):
            features = episode["features"]
            rows.append(features)
            cases.append(f"{name}:{episode['case_id']}")
            tracker, previous = PhaseTracker(), None
            for step, feature in enumerate(features):
                phase = tracker.update(feature[:48], step, previous)
                if previous is not None:
                    energies.append(feature[48:] - previous)
                    phase_names.append(phase)
                previous = feature[48:].copy()
    values = np.concatenate(rows).astype(np.float64)
    mean, std = values.mean(0), np.maximum(values.std(0), 1e-3)
    action_std = np.maximum(values[:, 48:].std(0), .05)
    delta_energies = np.square(np.asarray(energies, dtype=np.float64) / action_std).mean(1)
    global_energy = float(delta_energies.mean())
    floor = max(.01 * global_energy, 1e-6)
    phase_names = np.asarray(phase_names)
    phase_counts = {phase: int((phase_names == phase).sum()) for phase in PHASES}
    phase_energy = {phase: max(float(delta_energies[phase_names == phase].mean())
                                if phase_counts[phase] >= 32 else global_energy, floor) for phase in PHASES}
    _, labels, _, _ = load_monitor_windows(registry_path, "train", 15, 10)
    positives = int(labels.sum())
    if positives == 0 or positives == len(labels):
        raise ValueError("Physical target requires both training classes")
    result = {"schema_version": 1, "fit_partition": "train", "registry": str(registry_path),
              "provenance": provenance, "ensemble_sha256": file_hash(ensemble_path),
              "feature_mean": mean.tolist(), "feature_std": std.tolist(), "action_std": action_std.tolist(),
              "phase_energy": phase_energy, "phase_counts": phase_counts, "global_delta_energy": global_energy,
              "phase_energy_floor": floor, "phase_minimum_transitions": 32, "action_std_floor": .05,
              "phase_source_sha256": file_hash("src/failguard/phases.py"),
              "training_case_ids": cases, "training_rows": len(values), "training_histories": len(labels),
              "training_positive_histories": positives, "positive_weight": (len(labels) - positives) / positives,
              "history_steps": 10, "volatility_controls": 8, "horizon": 15, "target": "physical",
              "statistics_rule": "Unique complete causal training rows and within-episode transitions only",
              "volatility_rule": "Mean of seven squared dimension-scaled command deltas divided by receiving-phase training mean energy"}
    result["identity"] = content_identity(result)
    return result


def validate_statistics(statistics):
    value = dict(statistics)
    identity = value.pop("identity")
    if identity != content_identity(value) or value["fit_partition"] != "train":
        raise ValueError("Training statistics identity or partition differs")
    for field, shape in (("feature_mean", (52,)), ("feature_std", (52,)), ("action_std", (4,))):
        array = np.asarray(value[field])
        if array.shape != shape or not np.isfinite(array).all() or (field.endswith("std") and np.any(array <= 0)):
            raise ValueError("Invalid monitor scaling")
    if (value["history_steps"] != 10 or value["volatility_controls"] != 8 or value["horizon"] != 15
            or value["target"] != "physical" or set(value["phase_energy"]) != set(PHASES)
            or any(not np.isfinite(x) or x <= 0 for x in value["phase_energy"].values())):
        raise ValueError("Unsupported monitor score contract")


def disagreement(predictions, action_std):
    return float(np.var(np.asarray(predictions, dtype=np.float64) / action_std, axis=0).mean())


class PassiveMonitor:
    def __init__(self, ensemble, statistics, classifier=None, identity=None, base_policy_identity=None):
        validate_statistics(statistics)
        if len(ensemble) != 3:
            raise ValueError("Three ensemble members required")
        self.ensemble = ensemble
        self.statistics = deepcopy(statistics)
        self.classifier = classifier.eval() if classifier is not None else None
        self.identity = identity or statistics["identity"]
        self.base_policy_identity = deepcopy(base_policy_identity)
        self.action_std = np.asarray(statistics["action_std"], dtype=np.float64)
        self.reset()

    def reset(self):
        self.phases = PhaseTracker()
        self.previous_action = None
        self.histories = deque(maxlen=10)
        self.energies = deque(maxlen=7)
        self.next_step = 0

    def observe(self, observation, base_action, step):
        if hasattr(observation, "detach"):
            observation = observation.detach().cpu().numpy()
        observation = np.asarray(observation, dtype=np.float32).reshape(-1)
        action = np.asarray(base_action, dtype=np.float32).reshape(-1)
        if (step != self.next_step or observation.shape != (48,) or action.shape != (4,)
                or not np.isfinite(observation).all() or not np.isfinite(action).all()
                or np.any(abs(action) > 1)):
            raise ValueError("Monitor requires contiguous finite causal StackCube decisions")
        phase = self.phases.update(observation, step, self.previous_action)
        self.histories.append(np.concatenate((observation, action)))
        if self.previous_action is not None:
            energy = float(np.square((action - self.previous_action) / self.action_std).mean())
            self.energies.append(energy / self.statistics["phase_energy"][phase])
        with torch.inference_mode():
            tensor = torch.from_numpy(observation).unsqueeze(0)
            predictions = np.stack([member.predict_actions(tensor)[0, 0].cpu().numpy() for member in self.ensemble])
            ensemble_score = disagreement(predictions, self.action_std)
            volatility = float(np.mean(self.energies)) if len(self.energies) == 7 else None
            classifier_score = None
            if self.classifier is not None and len(self.histories) == 10:
                history = torch.from_numpy(np.stack(self.histories)).unsqueeze(0)
                classifier_score = float(torch.sigmoid(self.classifier(history)).item())
        scores = {"ensemble_score": ensemble_score, "volatility_score": volatility,
                  "failure_classifier_score": classifier_score}
        if any(value is not None and not np.isfinite(value) for value in scores.values()):
            raise ValueError("Non-finite passive monitor output")
        self.previous_action = action.copy()
        self.next_step += 1
        return {**scores, "monitor_phase": phase,
                "monitor_validity": {key: value is not None for key, value in scores.items()}}

    def get_state(self):
        return deepcopy({"version": 1, "identity": self.identity, "phase": self.phases.get_state(),
                         "previous_action": self.previous_action, "histories": list(self.histories),
                         "energies": list(self.energies), "next_step": self.next_step})

    def set_state(self, state):
        if state["version"] != 1 or state["identity"] != self.identity:
            raise ValueError("Monitor snapshot belongs to a different artifact")
        state = deepcopy(state)
        self.phases.set_state(state["phase"])
        self.previous_action = state["previous_action"]
        self.histories = deque(state["histories"], maxlen=10)
        self.energies = deque(state["energies"], maxlen=7)
        self.next_step = state["next_step"]


def score_episode(monitor, features):
    monitor.reset()
    return [monitor.observe(row[:48], row[48:], step) for step, row in enumerate(features)]


def load_monitor(config_path):
    from .failure_model import load_failure_model

    config = json.loads(Path(config_path).read_text())
    statistics = json.loads(Path(config["statistics"]).read_text())
    validate_statistics(statistics)
    _, provenance = registry_provenance(statistics["registry"])
    if statistics["provenance"] != provenance or file_hash(config["ensemble"]) != statistics["ensemble_sha256"]:
        raise ValueError("Monitor training provenance changed")
    if file_hash("src/failguard/phases.py") != statistics["phase_source_sha256"]:
        raise ValueError("Causal phase implementation changed")
    classifier, saved = load_failure_model(config["classifier"])
    if (saved["statistics_identity"] != statistics["identity"]
            or saved["settings"]["statistics_identity"] != statistics["identity"]
            or saved["settings"]["provenance"] != statistics["provenance"]
            or saved["settings"]["normalization_partition"] != "train"):
        raise ValueError("Classifier normalization differs from monitor statistics")
    if (not torch.equal(classifier.feature_mean, torch.tensor(statistics["feature_mean"], dtype=torch.float32))
            or not torch.equal(classifier.feature_std, torch.tensor(statistics["feature_std"], dtype=torch.float32))):
        raise ValueError("Classifier scaling buffers differ from frozen statistics")
    if "classifier_sha256" in config and file_hash(config["classifier"]) != config["classifier_sha256"]:
        raise ValueError("Frozen classifier checksum mismatch")
    identity = content_identity({"config": config, "statistics": statistics["identity"],
                                 "classifier_sha256": file_hash(config["classifier"]),
                                 "ensemble_sha256": file_hash(config["ensemble"])})
    ensemble_config = json.loads(Path(config["ensemble"]).read_text())
    base_identity = {"checkpoint_sha256": ensemble_config["base_checkpoint_sha256"],
                     "contract_id": ensemble_config["contract_id"]}
    return PassiveMonitor(load_ensemble(config["ensemble"]), statistics, classifier, identity, base_identity)
