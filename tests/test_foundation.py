import json

import pytest

from failguard.config import EpisodeConfig
from failguard import runtime
from failguard.verification import verify_snapshot


@pytest.mark.parametrize("settings", [
    {"task": "Unknown-v1"}, {"controller": "invalid"}, {"seed": -1},
    {"seed": True}, {"max_episode_steps": 201}, {"render": "false"},
])
def test_reject_invalid_comparison_config(settings):
    with pytest.raises(ValueError):
        EpisodeConfig(**settings)


def test_unknown_yaml_field_is_rejected(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("unrecognized_option: 1")
    with pytest.raises(TypeError):
        EpisodeConfig.load(path)


def test_failed_environment_leaves_reviewable_manifest(tmp_path, monkeypatch):
    def fail(config):
        raise RuntimeError("environment unavailable")

    monkeypatch.setattr(runtime, "make_env", fail)
    with pytest.raises(RuntimeError, match="unavailable"):
        runtime.run_episode(EpisodeConfig(output_dir=str(tmp_path)))
    manifest = next(tmp_path.glob("*/manifest.json"))
    result = json.loads(manifest.read_text())
    assert result["status"] == "failed"
    assert result["completed_steps"] == 0


@pytest.mark.parametrize("task", ["PickCube-v1", "StackCube-v1"])
def test_branch_replay_preserves_rng_and_time_limit(task, tmp_path):
    result = verify_snapshot(EpisodeConfig(task=task), tmp_path / "state.pt")
    assert result["max_absolute_observation_drift"] <= 1e-3
