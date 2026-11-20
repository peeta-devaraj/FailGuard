import numpy as np

from failguard.verification import paired_continuations


def test_both_experimental_branches_restore_including_first(monkeypatch):
    restored = []
    def restore(env, contract, generator, state, policy, experiment):
        restored.append((state, policy, experiment))
        return np.array([10.])
    monkeypatch.setattr("failguard.verification.snapshot.restore", restore)
    def baseline(observation):
        initial = float(observation[0])
        observation[0] = 999
        return initial
    def alternative(observation):
        return float(observation[0])
    state = {"elapsed_steps": np.array([5])}
    policy, experiment = object(), object()
    result = paired_continuations(object(), {"id": "fixture"}, np.random.default_rng(0), state,
                                  {"baseline": baseline, "alternative": alternative}, policy, experiment)
    assert result["branches"] == {"baseline": 10., "alternative": 10.}
    assert len(restored) == 2 and all(row == (state, policy, experiment) for row in restored)
    assert result["snapshot_frame"] == 5
    assert result["protocol"] == "cold_restore_before_each_continuation_v1"
