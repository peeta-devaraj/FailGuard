import json
from pathlib import Path

import h5py
import numpy as np
import pytest

from failguard.demonstrations import file_hash
from failguard.labels import future_labels
from failguard.rollout_dataset import iter_causal_episodes, load_rollout_windows
from failguard.rollouts import plan_collection


def dataset(tmp_path):
    settings = json.loads(Path("configs/rollouts_v1.json").read_text())
    planned = plan_collection(settings)
    cases = [planned[0], next(c for c in planned if c["partition"] == "validation")]
    with h5py.File(tmp_path / "episodes.h5", "w") as data:
        data.attrs["collection_id"] = "fixture"
        for offset, case in zip((1000, 2000), cases):
            case["group"] = case["case_id"]
            group = data.create_group(case["group"])
            group.attrs.update(partition=case["partition"], environment_seed=case["environment_seed"])
            observations = np.zeros((31, 48), dtype=np.float32)
            observations[:, 0] = np.arange(31) + offset
            group.create_dataset("observations", data=observations)
            actions = np.zeros((30, 4), dtype=np.float32)
            actions[:, 0] = np.arange(30) / 100
            group.create_dataset("base_actions", data=actions)
            group.create_dataset("evaluator_only/future_success", data=np.ones(30))
            labels = future_labels(30, [], {}, 15)
            group.create_dataset("labels/physical/h15/values", data=labels["values"])
            group.create_dataset("labels/physical/h15/valid", data=labels["valid"])
    index = {"status": "complete", "collection_id": "fixture", "settings": settings, "episodes": cases,
             "dataset_sha256": file_hash(tmp_path / "episodes.h5")}
    (tmp_path / "manifest.json").write_text(json.dumps(index))
    return index


def test_loader_excludes_future_frames_labels_and_other_partitions(tmp_path):
    dataset(tmp_path)
    x, y, ids, ends = load_rollout_windows(tmp_path, "train")
    assert x.shape == (7, 10, 52) and not y.any()
    np.testing.assert_array_equal(x[0, :, 0], np.arange(1000, 1010))
    np.testing.assert_allclose(x[0, :, 48], np.arange(10) / 100)
    assert x[:, :, 0].max() == 1015 and len(set(ids)) == 1
    assert ends.tolist() == list(range(9, 16))
    validation, *_ = load_rollout_windows(tmp_path, "validation")
    assert validation[:, :, 0].min() == 2000


def test_loader_rejects_changed_artifacts(tmp_path):
    dataset(tmp_path)
    with h5py.File(tmp_path / "episodes.h5", "r+") as data:
        data.attrs["changed"] = True
    with pytest.raises(ValueError, match="checksum"):
        load_rollout_windows(tmp_path)


def test_preflight_dataset_cannot_be_used_as_completed_training_data(tmp_path):
    index = dataset(tmp_path)
    index["status"] = "preflight"
    (tmp_path / "manifest.json").write_text(json.dumps(index))
    with pytest.raises(ValueError, match="completed dataset"):
        load_rollout_windows(tmp_path)


def test_loader_rejects_group_split_mismatch_even_with_new_checksum(tmp_path):
    index = dataset(tmp_path)
    with h5py.File(tmp_path / "episodes.h5", "r+") as data:
        data[index["episodes"][0]["group"]].attrs["partition"] = "test"
    index["dataset_sha256"] = file_hash(tmp_path / "episodes.h5")
    (tmp_path / "manifest.json").write_text(json.dumps(index))
    with pytest.raises(ValueError, match="partition"):
        load_rollout_windows(tmp_path)


def test_full_episode_scoring_preserves_tail_and_post_failure_rows(tmp_path):
    index = dataset(tmp_path)
    # A supervised validity mask deliberately rejects every time from t=10.
    with h5py.File(tmp_path / "episodes.h5", "r+") as data:
        group = data[index["episodes"][0]["group"]]
        group["labels/physical/h15/valid"][10:] = False
    index["dataset_sha256"] = file_hash(tmp_path / "episodes.h5")
    (tmp_path / "manifest.json").write_text(json.dumps(index))
    episode, = list(iter_causal_episodes(tmp_path, "train"))
    assert episode["features"].shape == (30, 52)
    assert episode["histories"].shape == (21, 10, 52)
    assert episode["decision_steps"].tolist() == list(range(9, 30))
    assert episode["histories"][-1, -1, 0] == 1029
    assert episode["histories"][-1, -1, 48] == pytest.approx(.29)
    assert set(episode) == {"case_id", "environment_seed", "partition", "features", "histories", "decision_steps", "total_control_steps"}


def test_calibration_reference_filter_cannot_silently_filter_training(tmp_path):
    dataset(tmp_path)
    with pytest.raises(ValueError, match="only valid for calibration"):
        list(iter_causal_episodes(tmp_path, "train", reference_only=True))
