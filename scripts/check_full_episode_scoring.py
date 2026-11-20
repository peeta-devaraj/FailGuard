"""Validate every scoreable time, including tails excluded by supervised masks."""

import json
from pathlib import Path

import numpy as np

from failguard.dataset_registry import validate_registry
from failguard.rollout_dataset import iter_causal_episodes, validated_index
from failguard.runtime import write_json


if __name__ == "__main__":
    registry, joint = validate_registry("configs/monitor_data_v2.json")
    results = []
    for name, directory in registry["datasets"].items():
        index = validated_index(directory)
        partitions = {}
        for partition in index["settings"]["partitions"]:
            episodes = controls = histories = 0
            for episode in iter_causal_episodes(directory, partition):
                count = episode["total_control_steps"]
                assert episode["features"].shape == (count, 52)
                assert np.isfinite(episode["features"]).all()
                assert len(episode["histories"]) == max(0, count-9)
                if count >= 10:
                    assert episode["decision_steps"][0] == 9 and episode["decision_steps"][-1] == count-1
                    np.testing.assert_array_equal(episode["histories"][-1, -1], episode["features"][-1])
                episodes += 1
                controls += count
                histories += len(episode["histories"])
            expected = index["statistics"][partition]
            assert episodes == expected["episodes"] and controls == expected["controls"]
            partitions[partition] = {"episodes": episodes, "controls_retained": controls,
                                     "full_history_windows": histories, "tail_present": True}
        references = list(iter_causal_episodes(directory, "calibration", reference_only=True))
        assert len(references) == index["statistics"]["calibration"]["calibration_reference_eligible"]
        results.append({"dataset": name, "partitions": partitions, "calibration_references": len(references),
                        "supervised_future_mask_used_for_scoring": False})
    report = {"status": "passed", "registry_audit": joint, "datasets": results,
              "features": "48 current/past state values plus 4 current/past base commands",
              "excluded_feature_fields": ["evaluator flags", "future labels", "final outcomes", "disturbance identity"],
              "calibration_scope": "Score full eligible nominal episodes; reference population is explicitly outcome-conditioned"}
    write_json(Path("experiments/results/full-episode-scoring.json"), report)
    print(json.dumps(report, indent=2))
