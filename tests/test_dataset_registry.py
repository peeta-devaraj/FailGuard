from copy import deepcopy
import json
from pathlib import Path

import h5py
import pytest

from failguard.dataset_registry import validate_registry
from failguard.demonstrations import file_hash
from failguard.rollouts import plan_collection


def source(directory, settings, entry):
    directory.mkdir()
    with h5py.File(directory / "episodes.h5", "w") as dataset:
        dataset.attrs["collection_id"] = "registry-fixture"
    index = {"status": "complete", "settings": settings, "episodes": [entry],
             "collection_id": "registry-fixture", "dataset_sha256": file_hash(directory / "episodes.h5")}
    (directory / "manifest.json").write_text(json.dumps(index))


def fixture(tmp_path, mutation=None):
    original = json.loads(Path("configs/rollouts_v1.json").read_text())
    extra = deepcopy(original)
    for spec in extra["partitions"].values():
        spec["start_seed"] += 500000
    first, second = plan_collection(original)[0], plan_collection(extra)[0]
    if mutation == "seed":
        second["environment_seed"] = first["environment_seed"]
    if mutation == "labels":
        extra["primary_events"] = ["grasp_failure"]
    source(tmp_path / "first", original, first)
    source(tmp_path / "second", extra, second)
    config = {"datasets": {"first": str(tmp_path / "first"), "second": str(tmp_path / "second")},
              "sources": {name: ["first", "second"] for name in ("train", "validation", "calibration")},
              "evaluation_groups": {"first": ["first"], "second": ["second"]}}
    path = tmp_path / "registry.json"
    path.write_text(json.dumps(config))
    return path


def test_registry_accepts_separate_populations_without_pooling_test_groups(tmp_path):
    settings, result = validate_registry(fixture(tmp_path))
    assert result["episodes"] == 2 and result["environment_seeds"] == 2
    assert settings["evaluation_groups"] == {"first": ["first"], "second": ["second"]}


def test_registry_rejects_cross_version_seed_reuse(tmp_path):
    with pytest.raises(ValueError, match="Seed crosses"):
        validate_registry(fixture(tmp_path, "seed"))


def test_registry_rejects_incompatible_failure_targets(tmp_path):
    with pytest.raises(ValueError, match="incompatible"):
        validate_registry(fixture(tmp_path, "labels"))
