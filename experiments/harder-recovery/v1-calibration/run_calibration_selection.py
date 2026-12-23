"""Authorized harder-benchmark stages only. Reuse the guarded P1 baseline matrix."""

from time import perf_counter, process_time
START_WALL, START_CPU = perf_counter(), process_time()

from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import platform
import sys
import traceback

ROOT = Path(__file__).resolve().parent
AMENDED = ROOT.parents[1] / "p1" / "recovery-opportunity-v1a-workspace-guard"
sys.path.insert(0, str(AMENDED))
spec = importlib.util.spec_from_file_location("registered_p1_baselines", AMENDED / "run.py")
baseline = importlib.util.module_from_spec(spec)
spec.loader.exec_module(baseline)
baseline.ROOT = ROOT
baseline.START_WALL, baseline.START_CPU = START_WALL, START_CPU

import numpy as np
import torch
from failguard import snapshot
from harder_disturbances import experiment_for


class Runner(baseline.Runner):
    def reset(self, case):
        super().reset(case)
        self.experiment = experiment_for(case)
        self.experiment.reset(self.observation)

    def restore(self, state, case):
        if case["family"] == "none":
            super().restore(state, case)
            return
        self.experiment = experiment_for(case)
        self.observation = snapshot.restore(self.env, self.contract, self.generator, state["snapshot"], self.session,
                                            experiment=self.experiment, monitor=self.detector)
        self.restore_observation_delta = 0.
        if state["rows"]:
            captured = np.asarray(state["rows"][-1]["next_observation"], dtype=np.float32)
            self.restore_observation_delta = float(np.max(abs(self.observation.detach().cpu().numpy() - captured)))
            if self.restore_observation_delta > 1e-6:
                raise baseline.IntegrityError("Restored branch observation exceeds the declared numerical tolerance")
            self.observation = torch.as_tensor(captured).clone()
        self.step, self.pending, self.rows = state["step"], deepcopy(state["pending"]), deepcopy(state["rows"])
        self.timing, self.done = deepcopy(state["timing"]), state["done"]
        self.activated, self.previous_action, self.completed, self.decisions = False, None, False, 0


def protect(registration):
    require = baseline.require
    hash_file = baseline.file_digest
    for path, expected in registration["files_sha256"].items():
        require(hash_file(ROOT / path) == expected, "Frozen benchmark artifact changed", path)
    protected = baseline.read(ROOT / "protected-sha256.json")
    for path, expected in protected.items():
        require(hash_file(Path(path)) == expected, "Protected project artifact changed", path)
    parents = baseline.read(ROOT / "parent-trees.json")
    for key, parent in parents.items():
        directory = Path(parent["directory"])
        actual = {p.relative_to(directory).as_posix() for p in directory.rglob("*") if p.is_file()}
        require(actual == set(parent["files"]), "Preserved P1 directory inventory changed", key)
        for path, expected in parent["files"].items():
            require(hash_file(directory / path) == expected, "Preserved P1 file changed", str(directory / path))
    return {"protected_hashes": len(protected), "p1_tree_sha256": registration["parent_tree_sha256"],
            "p1_file_counts": {key: len(tree["files"]) for key, tree in parents.items()}, **registration["preservation"]}


def main():
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    read, write, require = baseline.read, baseline.write, baseline.require
    registration, executable = (read(ROOT / n) for n in ("registration.json", "executable.json"))
    require(registration["authorized_scope"] == ["clean_calibration", "reference_selection"], "Authorized scope differs")
    require(baseline.file_digest(ROOT / "registration.json") == executable["registration_sha256"], "Registration changed")
    for path, expected in executable["source_sha256"].items():
        require(baseline.file_digest(Path(path)) == expected, "Executable input changed", path)
    tests = read(ROOT / "schedule-tests.json")
    require(tests["status"] == "pass"
            and baseline.file_digest(ROOT / "schedule-tests.json") == executable["schedule_test_receipt_sha256"],
            "Required schedule tests are missing or changed")
    plan = read(ROOT / "planned-slots.json")
    require(len(plan) == len({tuple(row) for row in plan}) == 2240, "Operational plan differs")
    require(all(row[0] in ("calibration", "development") for row in plan), "Out-of-scope slot")
    budget = baseline.Budget(registration["caps"], baseline.file_digest(Path(__file__)), plan, tests["usage"])
    (ROOT / "traces").mkdir(exist_ok=False)
    runner = None
    selected = None
    status, error = "blocked", None
    try:
        write("preservation-before.json", {"status": "pass", **protect(registration), "utc": baseline.now()})
        cases = read(ROOT / "calibration-selection-cases.json")
        require(set(cases) == {"calibration", "development"} and len(cases["calibration"]) == 200
                and len(cases["development"]) == 204, "Calibration or development case list differs")
        require(not torch.cuda.is_available(), "Accelerator exposed during CPU-only benchmark")
        runner = Runner(budget)
        require(runner.contract["id"] == registration["runtime_contract_sha256"], "Frozen simulator contract differs")
        require(runner.executor.implementation_identity == registration["guarded_executor_identity"],
                "Guarded executor differs from amended P1")
        budget.runtime = {"contract_sha256": runner.contract["id"], "python": platform.python_version(),
                          "cpu_affinity": sorted(baseline.os.sched_getaffinity(0)), "threads": torch.get_num_threads(),
                          "interop_threads": torch.get_num_interop_threads(), "gpu": 0,
                          "executor_implementation_identity": runner.executor.implementation_identity}
        write("runtime.json", {**budget.runtime, "contract": runner.contract, "model_sha256": runner.base_sha,
                               "detector_identity": runner.detector.identity, "recovery_identity": runner.executor.identity,
                               "harder_disturbances_sha256": baseline.file_digest(ROOT / "harder_disturbances.py")})
        thresholds = baseline.run_calibration(runner, budget, cases["calibration"])
        selected = baseline.run_development(runner, budget, cases["development"], thresholds)
        require(budget.primary == 2240 and budget.engineering == 0, "Scheduled slot count differs")
        budget.clock_guard()
        status = "complete"
    except (Exception, KeyboardInterrupt) as failure:
        error = {"type": type(failure).__name__, "message": str(failure), "details": getattr(failure, "details", None)}
        baseline.append("errors.jsonl", {**error, "utc": baseline.now(), **budget.totals()})
        traceback.print_exc()
    finally:
        if runner:
            runner.close()
        try:
            write("preservation-after.json", {"status": "pass", **protect(registration), "utc": baseline.now()})
            budget.clock_guard()
        except (Exception, KeyboardInterrupt) as failure:
            status = "blocked"
            error = {"type": type(failure).__name__, "message": str(failure), "details": getattr(failure, "details", None)}
            baseline.append("errors.jsonl", {**error, "utc": baseline.now(), **budget.totals()})
        if status == "complete":
            write("reference-lock.json", {"status": "selected_and_locked", "trigger": selected[0], "selector": selected[1],
                                          "calibration_sha256": baseline.file_digest(ROOT / "calibration.json"),
                                          "selection_sha256": baseline.file_digest(ROOT / "baseline-selection.json"),
                                          "preregistration_sha256": registration["approved_preregistration_sha256"],
                                          "qualification_cases_sha256": registration["files_sha256"]["sealed-qualification-cases.json"],
                                          "qualification_executed": False, "utc": baseline.now()})
        receipt = {"status": status, "selected": selected if status == "complete" else None,
                   "failure": error, "scope": registration["authorized_scope"], "qualification_executed": False,
                   "compute": budget.totals(), "utc": baseline.now()}
        write("result.json", receipt)
        print(json.dumps(receipt), flush=True)
    return 0 if status == "complete" else 1


if __name__ == "__main__":
    raise SystemExit(main())
