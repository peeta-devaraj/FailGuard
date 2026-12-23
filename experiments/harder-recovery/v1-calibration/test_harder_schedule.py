"""Synthetic schedule and custody checks. No native simulator controls."""

from collections import Counter
import json
import math
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from harder_disturbances import OPEN, TREATMENTS, experiment_for

ROOT = Path(__file__).resolve().parent
BASE_ACTION = np.asarray([.1, .2, .3, -1.], dtype=np.float32)


def case(family, severity="high", seed=3200500):
    treatment, unit, doses = TREATMENTS[family]
    return {"id": f"{seed}-{treatment}-{severity}", "seed": seed, "layout": "native",
            "family": family, "severity": severity, "treatment": treatment, "dose_unit": unit,
            "dose": doses[("low", "medium", "high").index(severity)]}


def observation(y=.14, z=.02, width=.08, gap=.10):
    value = np.zeros(48, dtype=np.float64)
    value[7:9] = width / 2
    value[18:21] = (0., y, max(.06, z))
    value[25:28] = (0., y, z)
    value[32:35] = (gap, y, .02)
    return value.reshape(1, 48)


@pytest.mark.parametrize(("seed", "y", "sign"), (
    (3200500, .14, 1), (3200500, -.14, -1), (3200500, 0., 1), (3200501, 0., -1),
))
@pytest.mark.parametrize(("severity", "multiplier"), (("low", 1.), ("medium", 1.25), ("high", 1.5)))
def test_outward_impulse_uses_frozen_pregrasp_high_formula_once(seed, y, sign, severity, multiplier):
    exp = experiment_for(case("source_impulse", severity, seed))
    forces = []
    env = SimpleNamespace(unwrapped=SimpleNamespace(
        sim_freq=100, cubeA=SimpleNamespace(_bodies=[SimpleNamespace(mass=.05)], apply_force=forces.append)))
    exp.reset(observation(y=y))
    action, events = exp.before_step(env, observation(y=y, width=.06), BASE_ACTION, 5)
    assert events == [] and forces == []
    np.testing.assert_array_equal(action, BASE_ACTION)
    action, events = exp.before_step(env, observation(y=y), BASE_ACTION, 6)
    event, = events
    expected = sign * .05 * (math.sqrt(2 * .5 * 9.81 * .03) + .5 * 9.81 * .01) * multiplier
    assert event["step_index"] == 6 and event["force_physics_steps"] == 1 and event["dose"] == multiplier
    assert event["impulse_newton_seconds"] == pytest.approx([0., expected, 0.])
    assert event["force_newtons"] == pytest.approx([0., expected / .01, 0.])
    np.testing.assert_array_equal(action, BASE_ACTION)
    assert exp.before_step(env, observation(y=y), BASE_ACTION, 7)[1] == []
    assert len(forces) == 1
    np.testing.assert_allclose(forces[0], [0., expected / .01, 0.])


@pytest.mark.parametrize("severity", ("low", "medium", "high"))
def test_transport_requires_delay_height_and_gap_then_finishes_dose_after_hold_breaks(severity):
    spec = case("grasp_disruption", severity)
    exp = experiment_for(spec)
    exp.reset(observation())
    exp.phases.holding_frames = 2
    assert exp.before_step(None, observation(z=.051), BASE_ACTION, 20)[1] == []
    assert exp.first_lift_step == 20
    assert exp.before_step(None, observation(z=.10), BASE_ACTION, 27)[1] == []
    assert exp.before_step(None, observation(z=.054), BASE_ACTION, 28)[1] == []
    assert exp.before_step(None, observation(z=.10, gap=.045), BASE_ACTION, 29)[1] == []
    assert exp.before_step(None, observation(z=.10, gap=.201), BASE_ACTION, 30)[1] == []
    command, events = exp.before_step(None, observation(z=.055, gap=.20), BASE_ACTION, 31)
    assert [item["type"] for item in events] == ["grasp_disruption", "control_override"]
    assert events[0]["duration_steps"] == spec["dose"] and events[0]["first_causal_lift_step"] == 20
    np.testing.assert_array_equal(command, OPEN)
    exp.phases.holding_frames = 0
    restored = experiment_for(spec)
    restored.set_state(exp.get_state())
    for step in range(32, 31 + spec["dose"]):
        command, events = restored.before_step(None, observation(), BASE_ACTION, step)
        assert [item["type"] for item in events] == ["control_override"]
        np.testing.assert_array_equal(command, OPEN)
    command, events = restored.before_step(None, observation(), BASE_ACTION, 31 + spec["dose"])
    assert events == [] and restored.onset == 31
    np.testing.assert_array_equal(command, BASE_ACTION)


def test_snapshot_cannot_cross_dose_and_reset_clears_transport_clock():
    low = experiment_for(case("grasp_disruption", "low"))
    low.reset(observation())
    low.phases.holding_frames = 2
    low.before_step(None, observation(z=.06), BASE_ACTION, 14)
    assert low.first_lift_step == 14
    high = experiment_for(case("grasp_disruption", "high"))
    with pytest.raises(ValueError, match="case or dose"):
        high.set_state(low.get_state())
    low.reset(observation())
    assert low.first_lift_step is None and low.onset is None
    assert low.phases.frame == 0 and low.events == []


def test_clean_is_unperturbed():
    exp = experiment_for({"family": "none", "seed": 3200300, "severity": "none", "treatment": "none", "dose": None})
    exp.reset(observation())
    command, events = exp.before_step(None, observation(), BASE_ACTION, 0)
    np.testing.assert_array_equal(command, BASE_ACTION)
    assert events == [] and exp.onset is None and exp.config.family == "none"


def test_operational_slot_list_is_only_calibration_and_reference_selection():
    cases = json.loads((ROOT / "calibration-selection-cases.json").read_bytes())
    slots = json.loads((ROOT / "planned-slots.json").read_bytes())
    counts = Counter(item[0] for item in slots)
    assert set(cases) == {"calibration", "development"}
    assert counts == {"calibration": 200, "development": 2040}
    assert len(slots) == len(set(map(tuple, slots))) == 2240
    disturbed = [c for c in cases["development"] if c["family"] != "none"]
    assert len(disturbed) == 144 and len({x["seed"] for x in disturbed}) == 24
    assert set(Counter((x["family"], x["dose"], x["layout"]) for x in disturbed).values()) == {12}
    for c in disturbed:
        assert experiment_for(c).spec["dose"] == c["dose"]
