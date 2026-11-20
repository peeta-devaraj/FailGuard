import json

import numpy as np
import pytest
import torch

from failguard.bc import BCPolicy
from failguard.failure_model import FailureGRU
from failguard import monitors


def observation():
    value = np.zeros(48, dtype=np.float32)
    value[7:9] = .02
    value[18:21] = [0, 0, .1]
    value[25:28] = [.02, 0, .02]
    value[32:35] = [.1, 0, .02]
    return value


def statistics():
    value = {"fit_partition": "train", "feature_mean": [0.] * 52, "feature_std": [1.] * 52,
             "action_std": [1.] * 4, "phase_energy": {phase: 1. for phase in monitors.PHASES},
             "history_steps": 10, "volatility_controls": 8, "horizon": 15, "target": "physical"}
    value["identity"] = monitors.content_identity(value)
    return value


class ConstantMember:
    def __init__(self, command):
        self.command = command

    def predict_actions(self, observation):
        return torch.tensor(self.command, dtype=torch.float32).reshape(1, 1, 4).repeat(len(observation), 8, 1)


def monitor(classifier=False):
    model = FailureGRU(np.zeros(52), np.ones(52)) if classifier else None
    return monitors.PassiveMonitor([ConstantMember([0.] * 4) for _ in range(3)], statistics(), model)


def test_decoded_predictions_are_bounded_deterministic_and_never_consume_queue():
    torch.manual_seed(3)
    policy = BCPolicy(np.zeros(48), np.ones(48), np.arange(32) / 100, np.ones(32),
                      -np.ones(32), np.ones(32), chunk_size=8)
    values = torch.from_numpy(observation()).unsqueeze(0)
    reference = [policy.act(values).clone() for _ in range(11)]
    policy.reset()
    actual = []
    for _ in range(11):
        before = policy.get_state()
        first = policy.predict_actions(values)
        torch.testing.assert_close(first, policy.predict_actions(values), rtol=0, atol=0)
        assert first.shape == (1, 8, 4) and torch.isfinite(first).all()
        assert torch.all(first >= -1) and torch.all(first <= 1)
        assert all(torch.equal(a, b) for a, b in zip(before["pending_actions"], policy.get_state()["pending_actions"]))
        actual.append(policy.act(values).clone())
    for left, right in zip(actual, reference):
        torch.testing.assert_close(left, right, rtol=0, atol=0)


def test_disagreement_has_analytic_scale_and_is_member_order_invariant():
    predictions = np.array([[0, 0, 0, 0], [1, 0, 0, 0], [-1, 0, 0, 0]])
    assert monitors.disagreement(predictions, np.ones(4)) == pytest.approx(1 / 6)
    assert monitors.disagreement(predictions[::-1], np.ones(4)) == pytest.approx(1 / 6)
    assert monitors.disagreement(predictions, np.array([2, 1, 1, 1])) == pytest.approx(1 / 24)
    assert monitors.disagreement(np.ones((3, 4)), np.ones(4)) == 0


def test_prediction_decodes_mean_and_std_before_clamping():
    policy = BCPolicy(np.zeros(48), np.ones(48), np.full(32, .25), np.full(32, .5),
                      -np.ones(32), np.ones(32), chunk_size=8)
    with torch.no_grad():
        for parameter in policy.parameters():
            parameter.zero_()
        policy.network[-1].bias.copy_(torch.tensor([-4., -1., 0., 4.]).repeat(8))
        predicted = policy.predict_actions(torch.zeros(2, 48))
    expected = torch.tensor([-1., -.25, .25, 1.]).repeat(2, 8, 1)
    torch.testing.assert_close(predicted, expected, rtol=0, atol=0)


def test_runtime_rejects_a_policy_other_than_the_monitor_frozen_base(tmp_path):
    from failguard.config import EpisodeConfig
    from failguard.runtime import run_episode

    session = monitor()
    session.base_policy_identity = {"checkpoint_sha256": "frozen", "contract_id": "controller"}
    config = EpisodeConfig(task="StackCube-v1", controller="pd_ee_delta_pos", output_dir=str(tmp_path))
    with pytest.raises(ValueError, match="frozen base checkpoint"):
        run_episode(config, policy=object(), policy_metadata={"checkpoint_sha256": "replacement",
                    "contract_id": "controller"}, monitor=session)
    assert not list(tmp_path.iterdir())


def test_volatility_uses_exactly_eight_commands_and_resets():
    session = monitor()
    rows = [session.observe(observation(), np.zeros(4), step) for step in range(7)]
    assert all(row["volatility_score"] is None for row in rows)
    row = session.observe(observation(), [1, 0, 0, 0], 7)
    assert row["volatility_score"] == pytest.approx(1 / 28)
    assert row["monitor_validity"]["volatility_score"]
    for step in range(8, 15):
        row = session.observe(observation(), [1, 0, 0, 0], step)
    assert row["volatility_score"] == 0
    session.reset()
    assert session.observe(observation(), [1, 0, 0, 0], 0)["volatility_score"] is None


def test_phase_uses_previous_command_and_does_not_reset_volatility():
    session = monitor()
    value = observation()
    value[18:21] = value[25:28] = [0, 0, .06]
    value[32:35] = [.1, 0, .02]
    assert session.observe(value, [0, 0, 0, -1], 0)["monitor_phase"] == "grasp"
    assert session.observe(value, [0, 0, 0, -1], 1)["monitor_phase"] == "lift"
    value[32:35] = [0, 0, .02]
    assert session.observe(value, [0, 0, 0, 1], 2)["monitor_phase"] == "alignment"
    assert session.observe(value, [0, 0, 0, 1], 3)["monitor_phase"] == "release"
    for step in range(4, 8):
        row = session.observe(value, [0, 0, 0, 1], step)
    assert row["volatility_score"] is not None


def test_volatility_normalizes_each_delta_by_its_receiving_phase():
    stats = statistics()
    stats["phase_energy"]["approach"] = 2.
    stats["action_std"] = [2., 1., 1., 1.]
    stats["identity"] = monitors.content_identity({k: v for k, v in stats.items() if k != "identity"})
    session = monitors.PassiveMonitor([ConstantMember([0.] * 4)] * 3, stats)
    for step in range(8):
        row = session.observe(observation(), [step / 7, 0, 0, 0], step)
    assert row["volatility_score"] == pytest.approx(1 / (49 * 4 * 4 * 2))


def test_gru_warmup_offline_online_equivalence_and_complete_tail():
    torch.manual_seed(4)
    session = monitor(classifier=True)
    features = np.tile(np.r_[observation(), np.zeros(4)], (23, 1)).astype(np.float32)
    rows = monitors.score_episode(session, features)
    assert len(rows) == 23
    assert all(row["failure_classifier_score"] is None for row in rows[:9])
    assert all(0 <= row["failure_classifier_score"] <= 1 for row in rows[9:])
    session.reset()
    online = [session.observe(feature[:48], feature[48:], step) for step, feature in enumerate(features)]
    assert rows == online
    changed = features.copy()
    changed[-1, 0] = 100
    changed_rows = monitors.score_episode(session, changed)
    assert changed_rows[:-1] == rows[:-1]


def test_snapshot_restores_history_phase_and_exact_next_scores():
    session = monitor(classifier=True)
    for step in range(11):
        session.observe(observation(), [step / 20, 0, 0, 0], step)
    state = session.get_state()
    expected = [session.observe(observation(), [step / 20, 0, 0, 0], step) for step in range(11, 15)]
    session.set_state(state)
    actual = [session.observe(observation(), [step / 20, 0, 0, 0], step) for step in range(11, 15)]
    assert actual == expected
    state["identity"] = "wrong-model"
    with pytest.raises(ValueError, match="different artifact"):
        session.set_state(state)


@pytest.mark.parametrize("mutation", ["nan", "shape", "gap", "bounds"])
def test_monitor_rejects_invalid_external_inputs(mutation):
    session, value, action, step = monitor(), observation(), np.zeros(4), 0
    if mutation == "nan":
        value[0] = np.nan
    elif mutation == "shape":
        value = value[:47]
    elif mutation == "gap":
        step = 1
    else:
        action[0] = 2
    with pytest.raises(ValueError):
        session.observe(value, action, step)


def test_statistics_fit_only_unique_training_rows_and_adjacent_commands(tmp_path, monkeypatch):
    path = tmp_path / "ensemble.json"
    path.write_text("{}")
    features = np.tile(np.r_[observation(), np.zeros(4)], (12, 1)).astype(np.float32)
    features[:, 0] = np.arange(12)
    features[:, 48] = np.arange(12) / 20
    monkeypatch.setattr(monitors, "registry_provenance", lambda _: ({"sources": {"train": ["one"]},
                          "datasets": {"one": "fixture"}}, {"train_only": True}))
    monkeypatch.setattr(monitors, "load_ensemble", lambda _: [])
    partitions = []
    def episodes(directory, partition):
        partitions.append(partition)
        yield {"features": features, "case_id": "training"}
    monkeypatch.setattr(monitors, "iter_causal_episodes", episodes)
    monkeypatch.setattr(monitors, "load_monitor_windows", lambda *args: (None, np.array([0, 0, 0, 1]), None, None))
    fitted = monitors.fit_monitor_statistics("registry", path)
    assert partitions == ["train"]
    assert fitted["feature_mean"][0] == 5.5
    assert fitted["training_rows"] == 12 and fitted["positive_weight"] == 3
    assert sum(fitted["phase_counts"].values()) == 11
    assert fitted["feature_std"][0] == pytest.approx(np.arange(12).std())
    assert fitted["action_std"][1:] == [.05, .05, .05]
    monitors.validate_statistics(fitted)


def test_absolute_registry_paths_require_the_frozen_manifest(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "configs").mkdir()
    registry = tmp_path / "configs/monitor_data_v2.json"
    registry.write_text("{}")
    monkeypatch.setattr(monitors, "validate_registry", lambda _: ({"datasets": {}}, {}))
    with pytest.raises(ValueError, match="manifest is missing"):
        monitors.registry_provenance(registry.resolve())
    (tmp_path / "experiments/manifests").mkdir(parents=True)
    (tmp_path / "experiments/manifests/monitor-data-v2.json").write_text(json.dumps({
        "status": "frozen", "registry": {"datasets": {}}, "datasets": {}}))
    _, provenance = monitors.registry_provenance(registry.resolve())
    assert provenance["datasets"] == {}
