"""Run only the amended clean calibration and reference selection."""

from time import perf_counter, process_time
START_WALL, START_CPU = perf_counter(), process_time()

import importlib.util
from pathlib import Path
import platform
import sys
import traceback

ROOT = Path(__file__).resolve().parent
PARENT = ROOT.with_name("v1-calibration")
REPO = ROOT.parents[2]
sys.path.insert(0, str(PARENT))

def load_parent_runner():
    spec = importlib.util.spec_from_file_location("blocked_harder_runner", PARENT / "run_calibration_selection.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


parent = load_parent_runner()
baseline = parent.baseline
baseline.ROOT = parent.ROOT = ROOT
baseline.START_WALL, baseline.START_CPU = START_WALL, START_CPU
require = baseline.require

import numpy as np
import torch
from unsafe_descent_guard import IMPLEMENTATION_IDENTITY, OPEN_IN_PLACE, REASONS, WORKSPACE_REJECTION, UnsafeDescentRegraspExecutor
from verify_amended_run import verify_run

baseline.GuardedRegraspExecutor = UnsafeDescentRegraspExecutor


class Runner(parent.Runner):
    def __init__(self, budget, replay):
        super().__init__(budget)
        self.replay = replay
        self.replaying = False
        self.regrasp_guard = None

    def restore(self, state, case):
        self.executor.validate_snapshot(state["snapshot"]["policy_state"]["executor"])
        super().restore(state, case)

    def audited_command(self, observation, base_action, step):
        self.regrasp_guard = self.workspace_guard = None
        active = self.executor.active
        if active and active["name"] in baseline.PHYSICAL:
            require(active["eligibility"][active["name"]]["eligible"], "Physical primitive started while ineligible",
                    {"case": self.case, "arm": self.arm, "step": step})

        action = self.original_command(observation, base_action, step)
        reason = active.get("guard_failure") if active else None
        if reason:
            details = {
                "case": self.case, "arm": self.arm, "step": step, "reason": reason,
                "primitive": baseline.json_value(active), "observation": baseline.json_value(observation),
                "selected_action": action.tolist(), "implementation_identity": self.executor.implementation_identity,
                "dispatched": False,
            }
            if active["name"] == "regrasp" and reason in REASONS:
                details["frozen_proposed_action"] = self.executor.proposed_guard_action
                require(details["frozen_proposed_action"] is not None and np.array_equal(action, OPEN_IN_PLACE),
                        "Rejected regrasp did not select the open command", details)
                self.regrasp_guard = details
                if reason == WORKSPACE_REJECTION:
                    self.workspace_guard = details
            else:
                require(np.all(action[:3] == 0) and not (active["stage"] == "close" and action[-1] < 0),
                        "Frozen primitive proposed a command rejected by its guard", details)

        if self.replaying and step == self.replay["rejection_step"]:
            event = self.regrasp_guard
            require(event is not None and reason == self.replay["reason"]
                    and active["start_step"] == self.replay["regrasp_start"] and active["stage"] == "close",
                    "Archived unsafe-close rejection did not reproduce before dispatch",
                    {"case": self.case, "arm": self.arm, "step": step, "event": event})
        require(self.executor.interventions <= 2 and 0 <= step < 200, "Episode budget violation")
        require(np.isfinite(action).all() and np.max(np.abs(action)) <= 1, "Invalid normalized control")
        return action

    def audited_dispatch(self, native_step, action):
        event = self.regrasp_guard
        if event is not None:
            require(np.array_equal(action, OPEN_IN_PLACE), "Regrasp guard response changed before dispatch",
                    {**event, "attempted_dispatch": action.tolist()})
            event["dispatched"] = True
            event["dispatched_action"] = action.tolist()
        return self.budget.step(native_step, action)

    def advance(self, method, trigger_state, video_writer=None):
        before = self.budget.controls
        super().advance(method, trigger_state, video_writer)
        event = self.regrasp_guard
        if event is None:
            return
        row = self.rows[-1]
        result = row["primitive_result"]
        cost = self.budget.controls - before
        returns = not (row["terminated"] or row["truncated"]) and self.step < 200
        require(event.get("dispatched_action") == row["executed_action"] == list(OPEN_IN_PLACE)
                and result is not None and result["reason"] == event["reason"]
                and not result["primitive_completed"] and self.executor.active is None
                and result["end_step"] == self.step == event["step"] + 1
                and result["return_to_policy"] == returns
                and result["duration"] == event["primitive"]["duration"] + 1
                and self.executor.interventions == row["interventions"] == event["primitive"]["intervention_index"]
                and cost == 1,
                "Rejected regrasp did not complete as a failed, charged attempt", {**event, "primitive_result": result})
        row["regrasp_guard"] = {**event, "primitive_result": result, "controls_charged": cost,
                                "additional_interventions": 0}
        baseline.append("regrasp-guards.jsonl", {"slot": self.budget.slots, **row["regrasp_guard"]})

    def execute(self, case, arm, state=None, **kwargs):
        self.replaying = case["id"] == self.replay["case"] and arm == self.replay["arm"]
        if self.replaying:
            require(self.budget.primary == self.replay["primary_slot"], "Archived replay is outside its primary slot")
        result, rows, captures = super().execute(case, arm, state, **kwargs)
        events = [row["regrasp_guard"] for row in rows if "regrasp_guard" in row]
        if self.replaying:
            event = next((entry for entry in events if entry["step"] == self.replay["rejection_step"]), None)
            require(event is not None and event["reason"] == self.replay["reason"]
                    and result["first_physical_step"] == self.replay["regrasp_start"],
                    "Archived native replay did not reach the original regrasp rejection",
                    {"case": case, "arm": arm, "first_physical_step": result["first_physical_step"]})
        if arm == "unprotected":
            require(result["interventions"] == 0 and not events, "Unprotected arm used recovery", case)
        result["regrasp_guard_steps"] = [{"step": entry["step"], "reason": entry["reason"]} for entry in events]
        return result, rows, captures


def check_plan(plan, caps):
    require(len(plan) == len({tuple(row) for row in plan}) == caps["primary_slots"] == 2240,
            "Operational plan differs")
    require(all(row[0] in ("calibration", "development") for row in plan), "Out-of-scope slot")


def check_completion(budget, registration):
    require(budget.primary == registration["caps"]["primary_slots"] and budget.engineering == 0,
            "Scheduled slot count differs")


def protect(registration):
    receipt = parent.protect(registration)
    receipt["historical_tree_sha256"] = receipt.pop("p1_tree_sha256")
    receipt["historical_file_counts"] = receipt.pop("p1_file_counts")
    return receipt


def check_inputs(registration, executable):
    require(registration["status"] == "approved_and_frozen"
            and registration["authorized_scope"] == ["clean_calibration", "reference_selection"], "Authorized scope differs")
    require(baseline.file_digest(ROOT / "registration.json") == executable["registration_sha256"], "Registration changed")
    require(baseline.file_digest(PARENT / "registration.json") == registration["parent_registration_sha256"],
            "Parent registration changed")
    for path, expected in executable["source_sha256"].items():
        require(baseline.file_digest(REPO / path) == expected, "Executable input changed", path)
    tests = baseline.read(ROOT / "regression-tests.json")
    require(tests["status"] == "pass" and tests["native_controls"] == 0
            and baseline.file_digest(ROOT / "regression-tests.json") == executable["regression_test_receipt_sha256"]
            and baseline.file_digest(ROOT / "regression-before.json") == executable["regression_before_sha256"],
            "Required offline tests are missing or changed")
    require(executable["executor_implementation_identity"] == IMPLEMENTATION_IDENTITY, "Executor identity changed")
    return tests


def check_runtime(runner, registration, executable):
    expected = baseline.read(PARENT / "runtime.json")
    require(runner.contract["id"] == registration["runtime_contract_sha256"] == expected["contract_sha256"],
            "Frozen simulator contract differs")
    require(runner.base_sha == expected["model_sha256"] and runner.detector.identity == expected["detector_identity"]
            and runner.executor.identity == expected["recovery_identity"] and runner.combined == 1.9143045213227383,
            "Frozen model, detector, or recovery configuration differs")
    require(runner.executor.implementation_identity == executable["executor_implementation_identity"],
            "Amended executor identity differs")
    return {"contract_sha256": runner.contract["id"], "python": platform.python_version(),
            "cpu_affinity": sorted(baseline.os.sched_getaffinity(0)), "threads": torch.get_num_threads(),
            "interop_threads": torch.get_num_interop_threads(), "gpu": 0,
            "executor_implementation_identity": runner.executor.implementation_identity}


def failure_record(error):
    return {"type": type(error).__name__, "message": str(error), "details": getattr(error, "details", None)}


def main():
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    read, write = baseline.read, baseline.write
    registration, executable = (read(ROOT / name) for name in ("registration.json", "executable.json"))
    tests = check_inputs(registration, executable)
    plan = read(ROOT / "planned-slots.json")
    check_plan(plan, registration["caps"])
    budget = baseline.Budget(registration["caps"], baseline.file_digest(Path(__file__)), plan, tests["usage"])
    (ROOT / "traces").mkdir(exist_ok=False)
    runner, selected, failure = None, None, None
    verification = None
    try:
        write("preservation-before.json", {"status": "pass", **protect(registration), "utc": baseline.now()})
        cases = read(ROOT / "calibration-selection-cases.json")
        require(set(cases) == {"calibration", "development"} and len(cases["calibration"]) == 200
                and len(cases["development"]) == 204, "Calibration or development case list differs")
        require(not torch.cuda.is_available(), "Accelerator exposed during CPU-only benchmark")
        runner = Runner(budget, registration["replay"])
        budget.runtime = check_runtime(runner, registration, executable)
        write("runtime.json", {**budget.runtime, "contract": runner.contract, "model_sha256": runner.base_sha,
                               "detector_identity": runner.detector.identity, "recovery_identity": runner.executor.identity,
                               "arm_labels": registration["arm_labels"]})
        thresholds = baseline.run_calibration(runner, budget, cases["calibration"])
        selected = baseline.run_development(runner, budget, cases["development"], thresholds)
        check_completion(budget, registration)
    except (Exception, KeyboardInterrupt) as error:
        failure = failure_record(error)
        baseline.append("errors.jsonl", {**failure, "utc": baseline.now(), **budget.totals()})
        traceback.print_exc()
    try:
        if runner:
            runner.close()
        write("preservation-after.json", {"status": "pass", **protect(registration), "utc": baseline.now()})
        budget.clock_guard()
        if budget.runtime is not None:
            verification = verify_run(ROOT, registration, budget.runtime, budget.implementation, budget.totals(),
                                      None if failure else selected)
            budget.clock_guard()
            write("independent-verification.json", verification)
    except (Exception, KeyboardInterrupt) as error:
        problem = failure_record(error)
        if failure is None:
            failure = problem
        baseline.append("errors.jsonl", {**problem, "utc": baseline.now(), **budget.totals()})
        traceback.print_exc()

    complete = failure is None and verification is not None and selected is not None
    receipt = {"status": "complete" if complete else "blocked", "selected": selected if complete else None,
               "failure": failure, "run_id": registration["run_id"], "scope": registration["authorized_scope"],
               "qualification_executed": False, "compute": budget.totals(), "utc": baseline.now()}
    write("result.json", receipt)
    if complete:
        bindings = {field: baseline.file_digest(ROOT / name) for field, name in (
            ("amendment_sha256", "amendment.md"), ("preregistration_sha256", "preregistration.md"),
            ("registration_sha256", "registration.json"), ("executable_sha256", "executable.json"),
            ("result_sha256", "result.json"), ("calibration_sha256", "calibration.json"),
            ("selection_sha256", "baseline-selection.json"), ("verification_sha256", "independent-verification.json"),
            ("qualification_cases_sha256", "sealed-qualification-cases.json"))}
        write("reference-lock.json", {**bindings, "status": "selected_and_locked", "trigger": selected[0],
                                      "selector": selected[1], "run_id": registration["run_id"],
                                      "qualification_executed": False, "utc": baseline.now()})
    print(baseline.encoded(receipt).decode(), flush=True)
    return 0 if complete else 1


if __name__ == "__main__":
    raise SystemExit(main())
