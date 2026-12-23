"""Regression checks for the amended P1 executor without native simulation."""

from copy import deepcopy
import errno
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from failguard.recovery import RecoveryExecutor
import run as pilot
from workspace_guard import GuardedRegraspExecutor, OPEN_IN_PLACE, WORKSPACE_REJECTION

ROOT = Path(__file__).resolve().parent
ZERO = np.zeros(4, dtype=np.float32)
CONFIG = json.loads(Path("configs/recovery_v1.json").read_bytes())


def observation(tcp=(.05, -.16, .03), source=(.05, -.15, .02), target=(.05, .15, .02)):
    obs = np.zeros(48, dtype=np.float64)
    obs[7:9] = .04
    obs[18:21] = tcp
    obs[25:28] = source
    obs[28] = 1.
    obs[32:35] = target
    obs[35] = 1.
    return obs


def active_pair(name="regrasp", stage="close"):
    frozen, guarded = RecoveryExecutor(CONFIG), GuardedRegraspExecutor(CONFIG)
    for executor in (frozen, guarded):
        executor.start(name, observation(), 0, "unit_test")
        executor.active["stage"] = stage
    return frozen, guarded


def archived_pair():
    archived = json.loads((ROOT / "archived-guard-fixture.jsonl").read_text(encoding="utf-8").splitlines()[-1])["details"]
    frozen, guarded = RecoveryExecutor(CONFIG), GuardedRegraspExecutor(CONFIG)
    for executor in (frozen, guarded):
        active = deepcopy(archived["primitive"])
        active.pop("guard_failure")
        executor.set_state({**executor.get_state(), "active": active, "interventions": 1, "next_step": archived["step"]})
    return frozen, guarded, archived, np.asarray(archived["observation"], dtype=np.float32)


def comparable_state(executor):
    state = executor.get_state()
    state.pop("implementation_identity", None)
    return state


def assert_workspace_rejection(frozen, guarded, obs, step=0):
    old = frozen.command(obs, ZERO, step)
    action = guarded.command(obs, ZERO, step)
    assert frozen.active["guard_failure"] == guarded.active["guard_failure"] == WORKSPACE_REJECTION
    assert comparable_state(guarded) == comparable_state(frozen)
    assert action.dtype == old.dtype and guarded.frozen_workspace_command == old.tolist()
    np.testing.assert_array_equal(action, OPEN_IN_PLACE)


def test_archived_eighth_close_control_opens():
    frozen, guarded, archived, obs = archived_pair()
    assert archived["step"] == 87 and archived["primitive"]["stage_controls"] == 7
    assert_workspace_rejection(frozen, guarded, obs, archived["step"])
    assert guarded.frozen_workspace_command == archived["selected_action"] == [0., 0., 0., -1.]


@pytest.mark.parametrize("stage", ("release", "retract", "hover", "descend", "close", "lift"))
def test_workspace_rejections_on_each_regrasp_stage(stage):
    frozen, guarded = active_pair(stage=stage)
    for executor in (frozen, guarded):
        if stage == "retract":
            # A synthetic out-of-bounds stored target exercises the existing retract check.
            executor.active["height"] = .31
    obs = observation(tcp=(.05, -.301 if stage == "release" else -.298, .03), source=(.05, -.301, .02))
    assert_workspace_rejection(frozen, guarded, obs)


@pytest.mark.parametrize("axis", (0, 1))
@pytest.mark.parametrize("sign", (-1., 1.))
@pytest.mark.parametrize("inside", (True, False))
def test_horizontal_boundary_preserves_frozen_comparison(axis, sign, inside):
    source = np.asarray([.04, .04, .02], dtype=np.float64)
    edge = sign * .3
    source[axis] = np.nextafter(edge, 0. if inside else sign * np.inf)
    tcp = source.copy()
    tcp[axis] = sign * .295
    obs = observation(tcp=tcp, source=source, target=(0., 0., .02))
    frozen, guarded = active_pair()
    if inside:
        np.testing.assert_array_equal(guarded.command(obs, ZERO, 0), frozen.command(obs, ZERO, 0))
        assert "guard_failure" not in guarded.active
        assert comparable_state(guarded) == comparable_state(frozen)
    else:
        assert_workspace_rejection(frozen, guarded, obs)


@pytest.mark.parametrize("inside", (True, False))
def test_hover_height_boundary(inside):
    frozen, guarded = active_pair(stage="hover")
    for executor in (frozen, guarded):
        executor.active["height"] = np.nextafter(.30, 0. if inside else np.inf)
    obs = observation()
    if inside:
        np.testing.assert_array_equal(guarded.command(obs, ZERO, 0), frozen.command(obs, ZERO, 0))
        assert "guard_failure" not in guarded.active
    else:
        assert_workspace_rejection(frozen, guarded, obs)


@pytest.mark.parametrize(("step", "terminal", "returns_to_policy"), (
    (87, False, True), (87, True, False), (199, False, False),
))
def test_guard_exit_charges_one_control_and_retains_the_original_attempt(step, terminal, returns_to_policy):
    frozen, guarded, _, obs = archived_pair()
    for executor in (frozen, guarded):
        executor.next_step = step
    assert_workspace_rejection(frozen, guarded, obs, step)
    result = guarded.after_step(obs, step, native_ended=terminal)
    assert result == frozen.after_step(obs, step, native_ended=terminal)
    assert result["reason"] == WORKSPACE_REJECTION and not result["primitive_completed"]
    assert result["return_to_policy"] is returns_to_policy
    assert result["end_step"] == guarded.next_step == step + 1
    assert result["duration"] == 48
    assert guarded.interventions == 1 and guarded.active is None
    if step == 199:
        assert not guarded.eligibility(obs, 200)["regrasp"]["eligible"]


@pytest.mark.parametrize(("name", "stage", "lost_clearance"), (
    ("regrasp", "close", False), ("realign", "realign", False), ("continue", "continue", False),
    ("regrasp", "close", True),
))
def test_branches_outside_the_amendment_match_frozen_behavior(name, stage, lost_clearance):
    frozen, guarded = active_pair(name=name, stage=stage)
    obs = observation(target=(.05, -.12, .02)) if lost_clearance else observation()
    np.testing.assert_array_equal(guarded.command(obs, ZERO, 0), frozen.command(obs, ZERO, 0))
    assert comparable_state(guarded) == comparable_state(frozen)
    assert guarded.frozen_workspace_command is None
    assert guarded.after_step(obs, 0) == frozen.after_step(obs, 0)
    assert comparable_state(guarded) == comparable_state(frozen)


def audit_runner(executor):
    runner = pilot.Runner.__new__(pilot.Runner)
    runner.case, runner.arm = {"id": "synthetic"}, "reference"
    runner.executor = executor
    runner.original_command = executor.command
    runner.workspace_guard = None
    runner.budget = SimpleNamespace(step=lambda native, action: native(action))
    return runner


def test_open_workspace_response_reaches_native_dispatch_while_another_rejected_close_stops():
    _, guarded, archived, obs = archived_pair()
    runner = audit_runner(guarded)
    seen = []
    action = runner.audited_command(obs, ZERO, archived["step"])
    with pytest.raises(pilot.IntegrityError, match="changed before dispatch"):
        runner.audited_dispatch(seen.append, np.asarray([0., 0., 0., -1.]))
    assert seen == []
    runner.audited_dispatch(seen.append, action)
    assert len(seen) == 1
    np.testing.assert_array_equal(seen[0], OPEN_IN_PLACE)
    assert runner.workspace_guard["dispatched_action"] == list(OPEN_IN_PLACE)

    _, guarded = active_pair()
    runner = audit_runner(guarded)
    too_close = observation(target=(.05, -.12, .02))
    with pytest.raises(pilot.IntegrityError, match="command rejected by its guard") as stop:
        runner.audited_dispatch(seen.append, runner.audited_command(too_close, ZERO, 0))
    assert stop.value.details["primitive"]["guard_failure"] == "unsafe_descent_geometry"
    assert stop.value.details["dispatched"] is False and len(seen) == 1


def test_runner_routes_physical_arms_to_the_same_executor(monkeypatch):
    seen = []
    def stub(self, _settings):
        self.executor = RecoveryExecutor(CONFIG)
        self.session = SimpleNamespace(executor=self.executor)
        self.detector = SimpleNamespace(bundle={"thresholds": {"combined": 1.0}})
        self.env = SimpleNamespace(step=seen.append)

    monkeypatch.setattr(pilot.EvaluationRunner, "__init__", stub)
    budget = SimpleNamespace(step=lambda native, action: native(action))
    runner = pilot.Runner(budget)
    assert isinstance(runner.executor, GuardedRegraspExecutor)
    assert runner.session.executor is runner.executor
    for arm in (pilot.ORIGINAL_SCHEDULING, "frozen--fixed_priority", "reference", "alternate",
                "delay_0", "delay_2", "delay_5", "delay_10", "delay_20", "force_regrasp", "force_realign"):
        _, executor, archived, obs = archived_pair()
        runner.arm = arm
        runner.executor.set_state(executor.get_state())
        action = runner.session.executor.command(obs, ZERO, archived["step"])
        runner.env.step(action)
        assert runner.workspace_guard["arm"] == arm
    np.testing.assert_array_equal(seen, np.tile(OPEN_IN_PLACE, (11, 1)))


def test_snapshot_rejects_wrong_executor_or_config_before_mutating_state():
    frozen, guarded, _, _ = archived_pair()
    current = guarded.get_state()
    for state, match in ((frozen.get_state(), "implementation"), ({**current, "identity": "other"}, "configuration"),
                         ({**current, "implementation_identity": "other"}, "implementation")):
        with pytest.raises(ValueError, match=match):
            guarded.set_state(state)
        assert guarded.get_state() == current
    cloned = GuardedRegraspExecutor(CONFIG)
    cloned.set_state(current)
    assert cloned.get_state() == current


def test_frozen_slots_caps_and_blocked_receipts():
    caps = pilot.read(ROOT / "registration.json")["caps"]
    plan = pilot.read(ROOT / "planned-slots.json")
    assert len(plan) == len({tuple(x) for x in plan}) == caps["primary_slots"] == 2970
    assert caps["scored_primary_slots"] == 2968 and caps["engineering_slots"] == 2
    assert caps["slots"] - caps["primary_slots"] == caps["retries"] == 30
    budget = pilot.Budget(caps, "test", plan)
    with pytest.raises(pilot.IntegrityError, match="frozen order"):
        budget.run("opportunity", {"id": "unexpected"}, "reference", lambda: None)
    assert budget.slots == 0
    with pytest.raises(pilot.IntegrityError, match="slot count"):
        pilot.check_completion(budget, 8)
    budget.primary, budget.engineering = 2970, 2
    pilot.check_completion(budget, 8)
    with pytest.raises(pilot.IntegrityError, match="repeat"):
        pilot.check_repeat({"success": False}, {"success": True}, "case", "reference")
    assert all(x["decision"] == "BLOCKED" for x in pilot.final_gates("blocked", None).values())


def test_one_identical_retry_is_charged_and_retry_cap_is_enforced(tmp_path, monkeypatch):
    monkeypatch.setattr(pilot, "ROOT", tmp_path)
    caps = {"slots": 3, "primary_slots": 2, "retries": 1, "controls": 600, "wall_hours": 8, "cpu_hours": 8}
    budget = pilot.Budget(caps, "test", [["engineering", "case", "one"], ["engineering", "case", "two"]])
    calls = 0
    def transient():
        nonlocal calls
        calls += 1
        if calls != 2:
            raise OSError(errno.EAGAIN, "transient test")
        return {"trace_file_sha256": "inherited-test"}, None, {}

    budget.run("engineering", {"id": "case"}, "one", transient)
    with pytest.raises(pilot.Blocked, match="slot cap|retry cap"):
        budget.run("engineering", {"id": "case"}, "two", transient)
    assert (budget.slots, budget.primary, budget.retries, budget.controls, calls) == (3, 2, 1, 0, 3)


def synthetic_opportunity(state_dependent):
    cases = {}
    for i in range(12):
        for j in range(6):
            base = {"seed": 3100000 + i, "layout": "native" if i < 6 else "shifted",
                    "success": j > 1, "first_physical_step": 45}
            passive = {**base, "experiment": {"failure_events": [{"type": "grasp_failure", "onset_frame": 40}]},
                       "disturbance_onset": 26, "reference_alert_steps": [42]}
            arms = {"reference": base, "unprotected": passive, "alternate": base}
            for d in pilot.DELAYS:
                arms[f"delay_{d}"] = {**base, "arm": f"delay_{d}", "success": base["success"] or (j == 0 and d == 0),
                                      "first_physical_step": 35}
            arms["force_regrasp"] = {**base, "success": base["success"] or (j == 0 and (i < 6 or not state_dependent))}
            arms["force_realign"] = {**base, "success": base["success"] or (j == 0 and i >= 6 and state_dependent)}
            cases[f"{i}-{j}"] = arms
    return cases


@pytest.mark.parametrize("state_dependent", (True, False))
def test_registered_gate_recovers_known_paired_wins_and_state_dependent_choice(state_dependent):
    result = pilot.analyze(synthetic_opportunity(state_dependent), 8)
    for name in ("timing", "action_selection"):
        measured = result[name]
        assert measured["lift"] == pytest.approx(12 / 72)
        assert measured["interval_95"] == pytest.approx([1 / 6, 1 / 6])
        assert len(measured["winning_seeds"]) == 12
    assert result["timing"]["decision"] == "GO"
    assert result["action_selection"]["decision"] == ("GO" if state_dependent else "NO-GO")
