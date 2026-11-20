from copy import deepcopy
import json
from pathlib import Path

import numpy as np
import pytest

from failguard.labels import future_labels, history_indices
from failguard.rollouts import plan_collection, validate_partitions


def settings():
    return json.loads(Path("configs/rollouts_v1.json").read_text())


def event(kind="object_drop", onset=30, confirmation=32):
    return {"type": kind, "onset_frame": onset, "confirmation_frame": confirmation}


def test_plan_keeps_seed_groups_and_high_severity_out_of_development():
    spec = settings()
    cases = plan_collection(spec)
    audit = validate_partitions(cases, spec)
    assert audit["partitions"] == {"train": 300, "validation": 60, "calibration": 80, "test": 126}
    assert len({case["case_id"] for case in cases}) == 566
    assert all(case["partition"] == "test" for case in cases if case["disturbance"]["severity"] == "high")
    assert all(case["disturbance"]["family"] == "none" for case in cases if case["partition"] == "calibration")


def test_explicit_geometry_selected_seeds_are_preserved():
    spec = settings()
    spec["partitions"]["train"].update(seed_count=2, explicit_environment_seeds=[84001, 84079])
    cases = plan_collection(spec)
    assert {c["environment_seed"] for c in cases if c["partition"] == "train"} == {84001, 84079}
    spec["partitions"]["train"]["explicit_environment_seeds"] = [84001, 84001]
    with pytest.raises(ValueError, match="unique"):
        plan_collection(spec)


@pytest.mark.parametrize("mutation", ["seed_leak", "episode_duplicate", "prior_seed", "high_leak", "calibration_disturbance"])
def test_partition_audit_rejects_leakage(mutation):
    spec = settings()
    cases = deepcopy(plan_collection(spec))
    if mutation == "seed_leak":
        cases[-1]["environment_seed"] = cases[0]["environment_seed"]
    elif mutation == "episode_duplicate":
        cases.append(deepcopy(cases[0]))
    elif mutation == "prior_seed":
        cases[0]["environment_seed"] = 30000
    elif mutation == "high_leak":
        cases[1]["disturbance"]["severity"] = "high"
    else:
        next(c for c in cases if c["partition"] == "calibration")["disturbance"]["family"] = "source_impulse"
    with pytest.raises(ValueError):
        validate_partitions(cases, spec)


def test_label_boundaries_exclude_current_onset_and_post_failure_times():
    result = future_labels(70, [event()], {}, 15)
    values = result["values"]
    assert values[14] == 0 and values[15] == 1 and values[29] == 1
    assert values[30] == -1 and values[-1] == -1
    assert result["censor_reason"][30] == 2


def test_clean_short_windows_are_censored_even_on_success():
    result = future_labels(30, [], {}, 15)
    np.testing.assert_array_equal(result["values"], [0] * 16 + [-1] * 14)
    result = future_labels(30, [event(onset=29, confirmation=30)], {}, 15)
    assert result["values"][15] == 1 and result["values"][16] == -1


def test_confirmation_time_does_not_shift_the_failure_onset():
    result = future_labels(80, [event("grasp_failure", 25, 40)], {}, 10)
    assert result["values"][14] == 0 and result["values"][15] == 1
    assert result["first_onset_frame"] == 25


def test_timeout_and_stall_are_separate_from_physical_targets():
    events = [event("stalled_execution", 60, 60), event("timeout", 80, 80)]
    primary = future_labels(80, events, {}, 15)
    assert not (primary["values"] == 1).any()
    secondary = future_labels(80, events, {}, 15, ("stalled_execution",))
    assert secondary["values"][45] == 1
    assert secondary["values"][60] == -1


def test_pending_candidate_is_not_a_false_negative_even_with_complete_horizon():
    # Attempt starts at 38; episode ends at 45 before the 15-step confirmation.
    result = future_labels(45, [], {"grasp_failure": 38}, 10)
    assert result["values"][27] == 0 and result["values"][28] == -1
    assert result["censor_reason"][28] == 3


def test_later_event_does_not_reopen_primary_prediction_after_first_failure():
    result = future_labels(100, [event(onset=30, confirmation=32), event("placement_failure", 80, 95)], {}, 15)
    assert np.all(result["values"][30:] == -1)


def test_histories_stop_at_current_time_and_never_wrap_into_another_episode():
    first = history_indices(12, np.ones(12, dtype=bool), 10)
    np.testing.assert_array_equal(first, np.array([np.arange(i, i + 10) for i in range(3)]))
    second = history_indices(8, np.ones(8, dtype=bool), 10)
    assert second.shape == (0, 10)


@pytest.mark.parametrize("episode_event", [event(onset=0), event(onset=40, confirmation=30), event(onset=30, confirmation=201)])
def test_out_of_range_event_metadata_is_rejected(episode_event):
    with pytest.raises(ValueError):
        future_labels(100, [episode_event], {}, 15)
