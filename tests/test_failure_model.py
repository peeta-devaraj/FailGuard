import json

import numpy as np
import pytest
import torch

from failguard import failure_model
from failguard.monitors import content_identity


def training_fixture(tmp_path, monkeypatch):
    rng = np.random.default_rng(5)
    x = rng.normal(0, .05, (48, 10, 52)).astype(np.float32)
    y = np.tile(np.array([0, 1], dtype=np.float32), 24)
    x[:, :, 0] = (2 * y - 1)[:, None]
    provenance = {"fixture": "frozen"}
    stats = {"fit_partition": "train", "feature_mean": [0.] * 52, "feature_std": [1.] * 52,
             "action_std": [1.] * 4, "phase_energy": {phase: 1. for phase in ("approach", "grasp", "lift", "alignment", "release", "complete")},
             "history_steps": 10, "volatility_controls": 8, "horizon": 15, "target": "physical",
             "provenance": provenance, "training_positive_histories": 24, "training_histories": 48,
             "positive_weight": 1.}
    stats["identity"] = content_identity(stats)
    path = tmp_path / "statistics.json"
    path.write_text(json.dumps(stats))
    monkeypatch.setattr(failure_model, "registry_provenance", lambda _: ({}, provenance))
    def windows(registry, partition, horizon, history):
        assert horizon == 15 and history == 10
        return x.copy(), y.copy(), np.array([partition + str(i // 12) for i in range(48)]), np.arange(48)
    monkeypatch.setattr(failure_model, "load_monitor_windows", windows)
    return path, x, y


def test_gru_learns_finite_aligned_targets_and_saved_predictions(tmp_path, monkeypatch):
    statistics, x, y = training_fixture(tmp_path, monkeypatch)
    output = tmp_path / "trained"
    receipt = failure_model.train_failure_model("registry", statistics, output, updates=30, batch_size=16, validation_interval=10)
    model, saved = failure_model.load_failure_model(output / "best.pt")
    with torch.inference_mode():
        logits = model(torch.from_numpy(x))
    assert torch.isfinite(logits).all()
    assert receipt["selected_validation_bce"] < receipt["baseline"]["bce"]
    assert float(logits[y == 1].mean()) > float(logits[y == 0].mean())
    assert saved["settings"]["normalization_partition"] == "train"
    assert saved["settings"]["positive_weight"] == 1.
    assert torch.equal(model.feature_mean, torch.zeros(52))
    again, _ = failure_model.load_failure_model(output / "best.pt")
    with torch.inference_mode():
        torch.testing.assert_close(logits, again(torch.from_numpy(x)), rtol=0, atol=0)


def test_training_resume_exactly_reproduces_updates(tmp_path, monkeypatch):
    statistics, _, _ = training_fixture(tmp_path, monkeypatch)
    full, resumed = tmp_path / "full", tmp_path / "resumed"
    failure_model.train_failure_model("registry", statistics, full, seed=3, updates=6, batch_size=8, validation_interval=2)
    failure_model.train_failure_model("registry", statistics, resumed, seed=3, updates=2, batch_size=8, validation_interval=2)
    failure_model.train_failure_model("registry", statistics, resumed, seed=3, updates=6, batch_size=8, validation_interval=2, resume=True)
    left = torch.load(full / "last.pt", map_location="cpu", weights_only=False)
    right = torch.load(resumed / "last.pt", map_location="cpu", weights_only=False)
    assert left["step"] == right["step"] == 6
    for key in left["model"]:
        torch.testing.assert_close(left["model"][key], right["model"][key], rtol=0, atol=0)
    assert torch.equal(left["sampler_rng"], right["sampler_rng"])
    with pytest.raises(ValueError, match="configuration"):
        failure_model.train_failure_model("registry", statistics, resumed, seed=3, updates=8, batch_size=16,
                                           validation_interval=2, resume=True)


def test_changed_training_statistics_or_class_weight_is_rejected(tmp_path, monkeypatch):
    statistics, _, _ = training_fixture(tmp_path, monkeypatch)
    value = json.loads(statistics.read_text())
    value["positive_weight"] = 5.
    value["identity"] = content_identity({k: v for k, v in value.items() if k != "identity"})
    statistics.write_text(json.dumps(value))
    with pytest.raises(ValueError, match="class weights"):
        failure_model.train_failure_model("registry", statistics, tmp_path / "wrong", updates=2)


def test_gru_has_no_hidden_state_between_ten_row_windows():
    torch.manual_seed(1)
    model = failure_model.FailureGRU(np.zeros(52), np.ones(52)).eval()
    first = torch.randn(1, 10, 52)
    with torch.inference_mode():
        expected = model(first)
        model(torch.randn(1, 10, 52) * 100)
        torch.testing.assert_close(model(first), expected, rtol=0, atol=0)


def test_snapshot_requires_a_monitor_and_paired_branches_receive_it(monkeypatch):
    from failguard import snapshot, verification
    with pytest.raises(ValueError, match="matching passive monitor"):
        snapshot.restore(None, {"id": "fixture"}, None,
                         {"version": 1, "contract_id": "fixture", "monitor_state": {"next_step": 10}})
    received = []
    def restore(env, contract, generator, state, policy, **options):
        received.append(options["monitor"])
        return 1
    monkeypatch.setattr(snapshot, "restore", restore)
    session = object()
    result = verification.paired_continuations(None, {}, None, {"elapsed_steps": torch.tensor([10])},
                                              {"a": lambda value: value, "b": lambda value: value}, monitor=session)
    assert result["branches"] == {"a": 1, "b": 1}
    assert received == [session, session]
