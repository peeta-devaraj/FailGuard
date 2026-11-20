from types import SimpleNamespace
import json

import numpy as np
import pytest

from failguard.disturbances import DisturbanceConfig, DisturbanceExperiment
from failguard.events import FailureEvents
from failguard.phases import PhaseTracker


def obs(source=(0, 0, .02), target=(.12, 0, .02), tcp=(0, 0, .06), width=.08):
    value = np.zeros((1, 48), dtype=np.float32)
    value[0, 7:9] = width / 2
    value[0, 18:21] = tcp
    value[0, 25:28] = source
    value[0, 32:35] = target
    return value


@pytest.mark.parametrize("settings", [
    {"slide_distances": (.01, float("nan"), .03)}, {"slide_distances": (.01, .02, .09)},
    {"disruption_steps": (1, 2, 9)}, {"disruption_steps": (1, 2, 2)},
    {"seed": True}, {"family": "teleport"},
])
def test_reject_unbounded_or_ambiguous_disturbances(settings):
    with pytest.raises(ValueError):
        DisturbanceConfig(**settings)


def test_impulse_applied_once_at_causal_pregrasp_boundary():
    forces = []
    actor = SimpleNamespace(_bodies=[SimpleNamespace(mass=.064)], apply_force=lambda f: forces.append(f.copy()))
    env = SimpleNamespace(unwrapped=SimpleNamespace(cubeA=actor, sim_freq=100))
    experiment = DisturbanceExperiment(DisturbanceConfig(family="source_impulse"))
    experiment.reset(obs(tcp=(0, 0, .2)))
    action = np.array([0., 0., -.1, -1.])
    _, events = experiment.before_step(env, obs(tcp=(0, 0, .2)), action, 0)
    assert not events and not forces
    experiment.after_step(obs(), action, {}, 0)
    _, events = experiment.before_step(env, obs(), action, 1)
    assert len(forces) == 1 and events[0]["observation_frame"] == 1
    assert forces[0][2] == 0 and np.isfinite(forces[0]).all()
    experiment.before_step(env, obs(), action, 2)
    assert len(forces) == 1


def test_burst_duration_and_restored_scheduler_preserve_exact_boundary():
    config = DisturbanceConfig(family="grasp_disruption", severity="medium")
    experiment = DisturbanceExperiment(config)
    lifted = obs(source=(0, 0, .06), tcp=(0, 0, .06), width=.04)
    experiment.reset(lifted)
    experiment.after_step(lifted, [0, 0, 0, -1], {}, 0)
    action = np.array([.2, .1, .3, -1.])
    first, _ = experiment.before_step(None, lifted, action, 1)
    np.testing.assert_array_equal(first, [0, 0, 0, 1])
    state = experiment.get_state()
    continuation = DisturbanceExperiment(config)
    continuation.set_state(state)
    second, _ = continuation.before_step(None, lifted, action, 2)
    third, _ = continuation.before_step(None, lifted, action, 3)
    np.testing.assert_array_equal(second, [0, 0, 0, 1])
    np.testing.assert_array_equal(third, action)
    np.testing.assert_array_equal(action, [.2, .1, .3, -1])


def test_phase_sequence_uses_only_observations_and_rejects_duplicate_frames():
    tracker = PhaseTracker()
    assert tracker.update(obs(tcp=(0, 0, .2)), 0) == "approach"
    assert tracker.update(obs(), 1) == "grasp"
    tracker.update(obs(width=.04), 2)
    assert tracker.update(obs(source=(0, 0, .08), tcp=(0, 0, .08), width=.04), 3) == "lift"
    aligned = obs(source=(.12, 0, .06), tcp=(.12, 0, .06), width=.04)
    assert tracker.update(aligned, 4) == "alignment"
    released = obs(source=(.12, 0, .06), tcp=(.12, 0, .08), width=.08)
    assert tracker.update(released, 5, [0, 0, 0, 1]) == "release"
    assert tracker.update(released, 6, [0, 0, 0, 1]) == "complete"
    with pytest.raises(ValueError, match="exactly once"):
        tracker.update(released, 6)


def test_closing_next_to_an_unmoved_object_does_not_enter_lift():
    tracker = PhaseTracker()
    tracker.update(obs(width=.04), 0)
    assert tracker.update(obs(width=.04), 1) == "grasp"
    assert tracker.update(obs(width=.04), 2) == "grasp"


def test_drop_onset_precedes_floor_confirmation_and_is_not_timeout():
    labels = FailureEvents()
    lifted = obs(source=(0, 0, .08), tcp=(0, 0, .08), width=.04)
    for frame in (1, 2):
        labels.update(lifted, [0, 0, 0, -1], {"is_cubeA_grasped": True}, frame)
    assert not labels.update(lifted, [0, 0, 0, -1], {}, 3)
    labels.update(obs(), [0, 0, 0, -1], {}, 4)
    events = labels.update(obs(), [0, 0, 0, -1], {}, 5)
    assert events[0]["type"] == "object_drop"
    assert events[0]["onset_frame"] == 3 and events[0]["confirmation_frame"] == 5
    events = labels.update(obs(), [0, 0, 0, -1], {}, 200, truncated=True)
    assert events[-1]["type"] == "timeout"


def test_intended_placement_release_is_not_a_drop_and_success_is_not_failure():
    labels = FailureEvents()
    aligned = obs(source=(.12, 0, .06), tcp=(.12, 0, .06), width=.04)
    for frame in (1, 2):
        labels.update(aligned, [0, 0, 0, -1], {"is_cubeA_grasped": True}, frame)
    for frame in range(3, 20):
        events = labels.update(aligned, [0, 0, 0, 1], {"success": True}, frame, truncated=frame == 19)
        assert not events
    assert not labels.events
    assert not labels.pending()


def test_json_false_flags_and_unconfirmed_window_are_not_failures():
    labels = FailureEvents()
    for frame in range(1, 8):
        assert not labels.update(obs(), [0, 0, 0, -1],
                                 {"success": [False], "is_cubeA_grasped": [False]}, frame)
    assert labels.pending() == {"grasp_failure": 1}
    assert not labels.was_held


def test_empty_yaml_and_unknown_options_are_rejected(tmp_path):
    path = tmp_path / "settings.yaml"
    path.write_text("")
    with pytest.raises(ValueError, match="mapping"):
        DisturbanceConfig.load(path)
    path.write_text("family: source_impulse\nteleport: true\n")
    with pytest.raises(TypeError):
        DisturbanceConfig.load(path)


def test_configuration_round_trip_preserves_snapshot_identity():
    supplied = [.01, .02, .03]
    config = DisturbanceConfig(slide_distances=supplied)
    supplied[0] = .08
    assert config.slide_distances == (.01, .02, .03)
    experiment = DisturbanceExperiment(config)
    experiment.reset(obs())
    saved = experiment.get_state()
    saved["config"] = json.loads(json.dumps(saved["config"]))
    restored = DisturbanceExperiment(DisturbanceConfig(**saved["config"]))
    restored.set_state(saved)
    assert restored.phases.frame == 0


def test_grasp_and_placement_labels_wait_for_full_confirmation_window():
    labels = FailureEvents()
    for frame in range(1, 16):
        assert not labels.update(obs(), [0, 0, 0, -1], {}, frame)
    events = labels.update(obs(), [0, 0, 0, -1], {}, 16)
    assert events[0]["type"] == "grasp_failure" and events[0]["onset_frame"] == 1
    labels = FailureEvents()
    aligned = obs(source=(.12, 0, .06), tcp=(.12, 0, .06), width=.04)
    for frame in (1, 2):
        labels.update(aligned, [0, 0, 0, -1], {"is_cubeA_grasped": True}, frame)
    for frame in range(3, 18):
        assert not labels.update(aligned, [0, 0, 0, 1], {}, frame)
    assert labels.update(aligned, [0, 0, 0, 1], {}, 18)[0]["type"] == "placement_failure"


def test_stall_requires_small_whole_window_extent_and_timeout_remains_separate():
    labels = FailureEvents()
    for frame in range(1, 22):
        # Oscillating endpoints cannot masquerade as a stationary interval.
        labels.update(obs(tcp=(.02 * (frame % 2), 0, .06)), [0, 0, 0, 1], {}, frame)
    assert not labels.events
    for frame in range(22, 43):
        labels.update(obs(), [0, 0, 0, 1], {}, frame)
    assert [e["type"] for e in labels.events] == ["stalled_execution"]
    assert labels.events[0]["onset_frame"] == 42
