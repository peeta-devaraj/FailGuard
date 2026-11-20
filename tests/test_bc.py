import json

import h5py
import numpy as np
import pytest
import torch

from failguard import bc
from failguard.demonstrations import file_hash, load_partition


def small_dataset(path):
    path.mkdir()
    entries = []
    with h5py.File(path / "episodes.h5", "w") as data:
        for index, split in enumerate(("train", "validation", "test")):
            group = data.create_group(f"traj_{index}")
            group.create_dataset("observations", data=np.arange(15, dtype=np.float32).reshape(5, 3) + 100 * index)
            group.create_dataset("actions", data=np.array([[0.0], [0.5], [1.0], [0.5]], dtype=np.float32))
            entries.append({"episode_id": index, "seed": index, "split": split, "replay_success": True, "steps": 4})
    manifest = {"task": "PickCube-v1", "episodes": entries,
                "dataset_sha256": file_hash(path / "episodes.h5"),
                "contract": {"action_low": [-1], "action_high": [1]},
                "development_seeds": [10], "held_out_seeds": [20]}
    (path / "manifest.json").write_text(json.dumps(manifest))


def test_episode_alignment_excludes_terminal_observation(tmp_path):
    small_dataset(tmp_path / "data")
    obs, actions, episodes, _ = load_partition(tmp_path / "data", "train", 1)
    assert obs.shape == (4, 3)
    assert np.array_equal(obs[-1], [9, 10, 11])
    assert len(actions) == 4 and episodes[0]["seed"] == 0


def test_evaluation_rebuilds_scene_for_every_seed(monkeypatch):
    resets = []

    class Env:
        def reset(self, *, seed, options):
            assert options == {"reconfigure": True}
            resets.append(seed)
            return torch.zeros(1, 2), {}

        def step(self, action):
            return torch.zeros(1, 2), torch.zeros(1), torch.tensor([True]), torch.tensor([False]), {"success": torch.tensor([True])}

        def close(self):
            pass

    monkeypatch.setattr(bc, "make_env", lambda config: Env())
    policy = bc.BCPolicy([0, 0], [1, 1], [0], [1], [-1], [1])
    results = bc.evaluate_policy(policy, "PickCube-v1", [10, 20])
    assert resets == [10, 20] and all(row["success"] for row in results)


def test_source_episodes_over_comparison_budget_are_excluded(tmp_path):
    small_dataset(tmp_path / "data")
    manifest_path = tmp_path / "data/manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["episodes"][0]["steps"] = 201
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="Empty partition"):
        load_partition(tmp_path / "data", "train")


def test_bc_bounds_and_saved_normalization():
    model = bc.BCPolicy([2, 3], [1, 2], [0], [1], [-0.5], [0.5])
    with torch.no_grad():
        model.network[-1].bias.fill_(100)
    loaded = bc.policy_from_checkpoint({"policy": model.state_dict()})
    assert loaded.act(torch.zeros(1, 2)).item() == 0.5
    assert torch.equal(loaded.observation_mean, torch.tensor([2.0, 3.0]))


def test_joint_offsets_preserve_external_absolute_action_contract():
    policy = bc.BCPolicy(np.zeros(9), np.ones(9), np.zeros(8), np.ones(8),
                         -np.ones(8), np.ones(8), residual_actions=True)
    with torch.no_grad():
        for parameter in policy.parameters():
            parameter.zero_()
    observation = torch.full((1, 9), 0.25)
    action = policy.act(observation)
    torch.testing.assert_close(action[0, :7], observation[0, :7])
    assert action[0, 7] == 0


def test_legacy_absolute_checkpoint_remains_loadable():
    original = bc.BCPolicy([0, 0], [1, 1], [0], [1], [-1], [1])
    state = dict(original.state_dict())
    state.pop("residual_actions")
    loaded = bc.policy_from_checkpoint({"policy": state})
    torch.testing.assert_close(original.act(torch.zeros(1, 2)), loaded.act(torch.zeros(1, 2)))


def test_future_actions_never_cross_episode_boundary():
    actions = np.array([[1], [2], [10], [20]], dtype=np.float32)
    result = bc.action_chunks(actions, [{"steps": 2}, {"steps": 2}], 3)
    np.testing.assert_array_equal(result, [[1, 2, 2], [2, 2, 2], [10, 20, 20], [20, 20, 20]])


def test_chunk_state_restores_and_resets_between_episodes():
    policy = bc.BCPolicy([0], [1], [0, 0], [1, 1], [-1, -1], [1, 1], chunk_size=2)
    with torch.no_grad():
        for parameter in policy.parameters():
            parameter.zero_()
        policy.network[-1].bias.copy_(torch.tensor([0.25, 0.75]))
    observation = torch.zeros(1, 1)
    assert policy.act(observation).item() == 0.25
    state = policy.get_state()
    assert policy.act(observation).item() == 0.75
    policy.set_state(state)
    assert policy.act(observation).item() == 0.75
    policy.reset()
    assert policy.act(observation).item() == 0.25


def test_simulator_snapshot_preserves_pending_policy_actions(tmp_path):
    from failguard import snapshot
    from failguard.config import EpisodeConfig
    from failguard.simulation import environment_contract, hold_action, make_env

    config = EpisodeConfig()
    env = make_env(config)
    try:
        obs, _ = env.reset(seed=0)
        contract = environment_contract(env, config)
        action = hold_action(env)
        targets = np.tile(action, 2)
        targets[-1] = -0.5
        policy = bc.BCPolicy(np.zeros(42), np.ones(42), targets, np.ones(16),
                             np.tile(env.action_space.low, 2), np.tile(env.action_space.high, 2), chunk_size=2)
        with torch.no_grad():
            for parameter in policy.parameters():
                parameter.zero_()
        policy.act(obs)
        generator = np.random.default_rng(0)
        saved = snapshot.capture(env, contract, generator, policy)
        expected = policy.act(obs)
        path = tmp_path / "policy-snapshot.pt"
        snapshot.save(path, saved)
        restored = snapshot.restore(env, contract, generator, snapshot.load(path), policy)
        torch.testing.assert_close(policy.act(restored), expected)
    finally:
        env.close()


def test_training_only_normalization_and_exact_resume(tmp_path, monkeypatch):
    dataset = tmp_path / "data"
    small_dataset(dataset)
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    monkeypatch.setattr(bc, "evaluate_policy", lambda *args, **kwargs: [{"success": False}])
    full, resumed = tmp_path / "full", tmp_path / "resumed"
    bc.fit_bc(dataset, full, demonstrations=1, updates=2)
    bc.fit_bc(dataset, resumed, demonstrations=1, updates=1)
    bc.fit_bc(dataset, resumed, demonstrations=1, updates=2, resume=True)
    complete = torch.load(full / "last.pt", weights_only=False)
    continued = torch.load(resumed / "last.pt", weights_only=False)
    assert torch.equal(continued["policy"]["observation_mean"], torch.tensor([4.5, 5.5, 6.5]))
    for key in complete["policy"]:
        torch.testing.assert_close(complete["policy"][key], continued["policy"][key], rtol=0, atol=0)
