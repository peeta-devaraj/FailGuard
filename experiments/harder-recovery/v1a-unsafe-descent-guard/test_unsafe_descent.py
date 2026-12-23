"""Offline regression checks for the harder-benchmark regrasp guards."""

from copy import deepcopy
import errno
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np
import pytest
from failguard.recovery import RecoveryExecutor

ROOT = Path(__file__).resolve().parent
BLOCKED = ROOT.with_name("v1-calibration")
P1 = ROOT.parents[1] / "p1" / "recovery-opportunity-v1a-workspace-guard"
sys.path.insert(0, str(P1))
from workspace_guard import GuardedRegraspExecutor as OldExecutor
from unsafe_descent_guard import UNSAFE_DESCENT, UnsafeDescentRegraspExecutor as ExecutorUnderTest
import run_amended_calibration as amended

CONFIG = json.loads(Path("configs/recovery_v1.json").read_bytes())
ZERO = np.zeros(4, dtype=np.float32)
OPEN = [0., 0., 0., 1.]


def archive():
    return json.loads((BLOCKED / "result.json").read_bytes())["failure"]["details"]


def restore_fixture(executor, details):
    active = deepcopy(details["primitive"])
    del active["guard_failure"]
    executor.set_state({**executor.get_state(), "active": active,
                        "interventions": active["intervention_index"], "next_step": details["step"]})
    return np.asarray(details["observation"], dtype=np.float32)


def test_archived_unsafe_close_holds_open():
    details = archive()
    executor = ExecutorUnderTest(CONFIG)
    observation = restore_fixture(executor, details)
    chosen = executor.command(observation, ZERO, details["step"])
    assert executor.active["guard_failure"] == "unsafe_descent_geometry"
    np.testing.assert_array_equal(chosen, OPEN)
    old = OldExecutor(CONFIG)
    restore_fixture(old, details)
    np.testing.assert_array_equal(old.command(observation, ZERO, details["step"]), details["selected_action"])
    assert old.active["guard_failure"] == UNSAFE_DESCENT



def observation(tcp=(0., 0., .03), source=(0., 0., .02), target=(.12, 0., .02), dtype=np.float32):
    state = np.zeros(48, dtype=dtype)
    state[7:9] = .04
    state[18:21], state[25:28], state[32:35] = tcp, source, target
    state[28] = state[35] = 1.
    return state


def executor_pair(name="regrasp", stage="close"):
    pair = OldExecutor(CONFIG), ExecutorUnderTest(CONFIG)
    if name:
        for executor in pair:
            executor.start(name, observation(), 0, "regression")
            if name == "regrasp":
                executor.active["stage"] = stage
    return pair


@pytest.mark.parametrize("stage", ("descend", "close"))
@pytest.mark.parametrize("axis, limit", (("clearance", .065), ("alignment", .025)))
@pytest.mark.parametrize("offset", (-1, 0, 1))
def test_geometry_comparisons_preserve_runtime_boundaries(stage, axis, limit, offset):
    point = np.float32(limit)
    if offset:
        point = np.nextafter(point, np.float32(np.inf if offset > 0 else -np.inf))
    old, new = executor_pair(stage=stage)
    obs = observation(target=(point, 0., .02)) if axis == "clearance" else observation(tcp=(point, 0., .03))
    expected_rejection = bool(point < limit if axis == "clearance" else point > limit)
    if offset:
        assert expected_rejection == (offset < 0 if axis == "clearance" else offset > 0)
    old_command = old.command(obs, ZERO, 0)
    new_command = new.command(obs, ZERO, 0)
    assert (old.active.get("guard_failure") == UNSAFE_DESCENT) is expected_rejection
    assert new.active == old.active
    np.testing.assert_array_equal(new_command, OPEN if expected_rejection else old_command)
    assert new_command.dtype == old_command.dtype


def test_overlapping_geometry_and_workspace_checks_keep_final_workspace_reason():
    old, new = executor_pair()
    obs = observation(tcp=(.301, 0., .03), source=(.29, 0., .02), target=(.285, 0., .02))
    for executor in (old, new):
        np.testing.assert_array_equal(executor.command(obs, ZERO, 0), OPEN)
        assert executor.active["guard_failure"] == "target_outside_workspace"


@pytest.mark.parametrize("stage", ("release", "retract", "hover", "descend", "close", "lift"))
def test_workspace_rejections_keep_open_equivalence(stage):
    old, new = executor_pair(stage=stage)
    for executor in (old, new):
        if stage == "retract":
            executor.active["height"] = .31
    obs = observation(tcp=(.05, -.301 if stage == "release" else -.298, .03),
                      source=(.05, -.301, .02), target=(.05, .15, .02))
    for executor in (old, new):
        np.testing.assert_array_equal(executor.command(obs, ZERO, 0), OPEN)
        assert executor.active["guard_failure"] == "target_outside_workspace"
    assert old.after_step(obs, 0) == new.after_step(obs, 0)


def test_archived_p1_workspace_close_preserves_result():
    details = json.loads((P1 / "archived-guard-fixture.jsonl").read_text(encoding="utf-8").splitlines()[-1])["details"]
    old, new = executor_pair()
    for executor in (old, new):
        obs = restore_fixture(executor, details)
        np.testing.assert_array_equal(executor.command(obs, ZERO, details["step"]), OPEN)
    assert new.after_step(obs, details["step"]) == old.after_step(obs, details["step"])


@pytest.mark.parametrize("name", ("regrasp", "realign", "continue", "abort", None))
def test_other_commands_and_successors_match_workspace_only_executor(name):
    old, new = executor_pair(name)
    obs = observation()
    np.testing.assert_array_equal(new.command(obs, ZERO, 0), old.command(obs, ZERO, 0))
    assert new.proposed_guard_action is None and new.active == old.active
    assert new.after_step(obs, 0) == old.after_step(obs, 0)
    assert new.active == old.active


class StandInBudget:
    controls = 0
    slots = 1

    def step(self, native, action):
        self.controls += 1
        return native(action)


def runner_with_executor(executor, fixture):
    runner = amended.Runner.__new__(amended.Runner)
    runner.executor, runner.budget = executor, StandInBudget()
    runner.case, runner.arm = fixture["case"], fixture["arm"]
    runner.replaying = False
    runner.original_command = executor.command
    executor.command = runner.audited_command
    return runner


@pytest.mark.parametrize("change", ("selected", "dispatched"))
def test_incorrect_guard_command_cannot_reach_dispatch(change):
    details = archive()
    executor = ExecutorUnderTest(CONFIG)
    obs = restore_fixture(executor, details)
    runner = runner_with_executor(executor, details)
    seen = []
    wrong = np.asarray([0., 0., 0., -1.], dtype=np.float32)
    if change == "selected":
        original = runner.original_command

        def wrong_command(*args):
            original(*args)
            return wrong

        runner.original_command = wrong_command
        with pytest.raises(amended.baseline.IntegrityError, match="did not select"):
            runner.audited_command(obs, ZERO, details["step"])
    else:
        runner.audited_command(obs, ZERO, details["step"])
        with pytest.raises(amended.baseline.IntegrityError, match="changed before dispatch"):
            runner.audited_dispatch(seen.append, wrong)
    assert seen == [] and runner.budget.controls == 0


@pytest.mark.parametrize("step, terminal, returns", ((66, False, True), (66, True, False), (199, False, False)))
def test_guard_result_in_real_advance_with_offline_dispatch_spy(monkeypatch, step, terminal, returns):
    details = {**archive(), "step": step}
    executor = ExecutorUnderTest(CONFIG)
    obs = restore_fixture(executor, details)
    runner = runner_with_executor(executor, details)
    native_calls, policy_resets, ledger = [], [], []

    def dispatch(action):
        native_calls.append(action.tolist())
        return obs, 0., terminal, False, {"success": terminal}

    runner.step, runner.observation = step, obs
    runner.env = SimpleNamespace(step=lambda action: runner.audited_dispatch(dispatch, action))
    runner.policy = SimpleNamespace(reset=lambda: policy_resets.append(True))
    runner.experiment = SimpleNamespace(phases=SimpleNamespace(phase="grasp"),
                                        before_step=lambda _e, _o, action, _s: (action, []),
                                        after_step=lambda *_args: [])
    runner.rows, runner.timing, runner.activated = [], {"physics_seconds": 0.}, False
    runner.pending = (ZERO, {"detector_scores": {name: None for name in amended.baseline.SIGNALS.values()}
                             | {"ensemble_score": None}, "detector_states": {}})
    trigger = amended.baseline.AlertState(1.)
    trigger.next_step = step
    monkeypatch.setattr(amended.baseline, "append", lambda name, entry: ledger.append((name, entry)))
    runner.advance("no_recovery", trigger)
    assert native_calls == [OPEN] and runner.budget.controls == 1
    assert len(ledger) == 1 and ledger[0][0] == "regrasp-guards.jsonl"
    row = runner.rows[0]
    assert row["success"] is terminal
    assert row["primitive_result"]["return_to_policy"] is returns
    assert row["primitive_result"]["reason"] == UNSAFE_DESCENT and not row["primitive_result"]["primitive_completed"]
    assert runner.step == step + 1 and runner.executor.interventions == 1 and runner.executor.active is None
    assert bool(policy_resets) is returns


def test_all_nine_recovery_arms_use_the_new_executor(monkeypatch):
    seen = []

    def initialize(self, _settings):
        self.executor = RecoveryExecutor(CONFIG)
        self.session = SimpleNamespace(executor=self.executor)
        self.detector = SimpleNamespace(bundle={"thresholds": {"combined": 1.}})
        self.env = SimpleNamespace(step=lambda action: seen.append(action.tolist()))

    monkeypatch.setattr(amended.baseline.EvaluationRunner, "__init__", initialize)
    runner = amended.Runner(StandInBudget(), {})
    assert isinstance(runner.executor, ExecutorUnderTest) and runner.session.executor is runner.executor
    arms = (amended.baseline.ORIGINAL_SCHEDULING, *(f"{t}--{s}" for t in amended.baseline.TRIGGERS
                                                   for s in amended.baseline.SELECTORS))
    for arm in arms:
        details = archive()
        runner.arm, runner.case = arm, details["case"]
        obs = restore_fixture(runner.session.executor, details)
        runner.env.step(runner.executor.command(obs, ZERO, details["step"]))
        assert runner.regrasp_guard["arm"] == arm
    assert len(arms) == 9 and seen == [OPEN] * 9


def test_restore_rejects_both_historical_implementations_and_wrong_config_before_native_restore(monkeypatch):
    executor = ExecutorUnderTest(CONFIG)
    preserved = executor.get_state()
    cloned = ExecutorUnderTest(CONFIG)
    cloned.set_state(preserved)
    assert cloned.get_state() == preserved
    runner = runner_with_executor(executor, archive())
    calls = []
    monkeypatch.setattr(amended.parent.Runner, "restore", lambda _r, _s, case: calls.append(case))
    for state, match in ((RecoveryExecutor(CONFIG).get_state(), "implementation"),
                         (OldExecutor(CONFIG).get_state(), "implementation"),
                         ({**preserved, "identity": "wrong"}, "configuration")):
        with pytest.raises(ValueError, match=match):
            runner.restore({"snapshot": {"policy_state": {"executor": state}}}, "test")
    assert calls == [] and executor.get_state() == preserved
    runner.restore({"snapshot": {"policy_state": {"executor": preserved}}}, "test")
    assert calls == ["test"]


class FixtureRunner:
    combined = .5

    def initial(self, _case):
        return None

    def execute(self, case, arm, _state=None, **_kwargs):
        result = {"success": True, "experiment": {"failure_events": []}, "episode_controls": 50, "interventions": 0}
        value = case.get("score", 0.)
        values = {field: value for field in amended.baseline.SIGNALS.values()}
        row = {"step": 0, "scores": {"detector_scores": values}, "phase_geometry_score": value}
        return result, [row], {}


class FixtureBudget:
    def run(self, _stage, _case, _arm, operation):
        return operation()

    def totals(self):
        return {}


@pytest.mark.parametrize("n", (99, 100))
def test_calibration_requires_100_ready_eligible_traces(tmp_path, monkeypatch, n):
    monkeypatch.setattr(amended.baseline, "ROOT", tmp_path)
    cases = [{"score": float(index)} for index in range(n)]
    if n < 100:
        with pytest.raises(amended.baseline.Blocked, match="fewer than 100"):
            amended.baseline.run_calibration(FixtureRunner(), FixtureBudget(), cases)
    else:
        thresholds = amended.baseline.run_calibration(FixtureRunner(), FixtureBudget(), cases)
        assert thresholds == {"frozen": .5, "phase_geometry": .5, "classifier": 95., "volatility": 95.}


@pytest.mark.parametrize("eligible, alerts, selected", ((39, 0, None), (40, 3, None), (40, 2, ("frozen", "fixed_priority"))))
def test_clean_development_gate_and_ties(tmp_path, monkeypatch, eligible, alerts, selected):
    monkeypatch.setattr(amended.baseline, "ROOT", tmp_path)
    cases = [{"family": "source_impulse"}, *({"family": "none", "score": float(index < alerts)}
                                            for index in range(eligible))]
    thresholds = dict.fromkeys(amended.baseline.TRIGGERS, .5)
    if selected is None:
        with pytest.raises(amended.baseline.Blocked, match="No registered causal"):
            amended.baseline.run_development(FixtureRunner(), FixtureBudget(), cases, thresholds)
    else:
        result = amended.baseline.run_development(FixtureRunner(), FixtureBudget(), cases, thresholds)
        assert result == selected
    receipt = amended.baseline.read(tmp_path / "baseline-selection.json")
    assert receipt["eligible_clean"] == eligible and set(receipt["false_alerts"].values()) == {alerts}


def test_frozen_plan_and_non_technical_retry_are_enforced(tmp_path, monkeypatch):
    plan = amended.baseline.read(ROOT / "planned-slots.json")
    registration = amended.baseline.read(ROOT / "registration.json")
    assert (ROOT / "planned-slots.json").read_bytes() == (BLOCKED / "planned-slots.json").read_bytes()
    assert (ROOT / "calibration-selection-cases.json").read_bytes() == (BLOCKED / "calibration-selection-cases.json").read_bytes()
    amended.check_plan(plan, registration["caps"])
    plan[0][0] = "qualification"
    with pytest.raises(amended.baseline.IntegrityError, match="Out-of-scope"):
        amended.check_plan(plan, registration["caps"])
    monkeypatch.setattr(amended.baseline, "ROOT", tmp_path)
    budget = amended.baseline.Budget(registration["caps"], "fixture", [["calibration", "first", "unprotected"]])
    with pytest.raises(amended.baseline.IntegrityError, match="frozen order"):
        budget.run("calibration", {"id": "after"}, "unprotected", lambda: None)
    with pytest.raises(amended.baseline.IntegrityError, match="slot count"):
        amended.check_completion(budget, registration)

    def nontechnical():
        raise OSError(errno.EINVAL, "nontechnical failure fixture")

    with pytest.raises(OSError, match="nontechnical"):
        budget.run("calibration", {"id": "first"}, "unprotected", nontechnical)
    assert budget.slots == 1 and budget.retries == 0
    assert [row["status"] for row in map(json.loads, (tmp_path / "attempts.jsonl").read_text().splitlines())] == ["started", "error"]


def test_changed_protected_digest_stops_before_archive_checks(tmp_path, monkeypatch):
    changed = tmp_path / "protected"
    changed.write_bytes(b"archived")
    frozen = {"files_sha256": {}, "parent_tree_sha256": {}, "preservation": {}}
    (tmp_path / "protected-sha256.json").write_text(json.dumps({str(changed): amended.baseline.file_digest(changed)}))
    monkeypatch.setattr(amended.parent, "ROOT", tmp_path)
    changed.write_bytes(b"altered")
    with pytest.raises(amended.baseline.IntegrityError, match="Protected project artifact changed"):
        amended.protect(frozen)
