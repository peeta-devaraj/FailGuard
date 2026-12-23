"""Run headroom qualification only, under the locked guard and reference."""

from time import perf_counter, process_time
START_WALL, START_CPU = perf_counter(), process_time()

from collections import Counter
from pathlib import Path
import sys
import traceback

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[2]
PARENT = ROOT.with_name("v1a-unsafe-descent-guard")
sys.path.insert(0, str(PARENT))

import run_amended_calibration as amended
from qualification_analysis import CLEAN_ARMS, DISTURBED_ARMS, REPEAT_ARMS, analyze
from verify_qualification import primary_plan, verify_run

baseline = amended.baseline
baseline.ROOT = amended.parent.ROOT = ROOT
baseline.START_WALL, baseline.START_CPU = START_WALL, START_CPU
require, read, write, file_sha = baseline.require, baseline.read, baseline.write, baseline.file_digest


def check_inputs(registration, executable):
    require(__debug__, "Qualification integrity assertions must be enabled")
    require(registration["status"] == "approved_and_frozen" and registration["scope"] == ["headroom_qualification"],
            "Unauthorized qualification scope")
    require(file_sha(ROOT / "registration.json") == executable["registration_sha256"], "Registration digest differs")
    for path, expected in executable["source_sha256"].items():
        require(file_sha(REPO / path) == expected, "Frozen qualification source changed", path)
    tests = read(ROOT / "offline-tests.json")
    require(tests["status"] == "pass" and tests["native_controls"] == 0
            and file_sha(ROOT / "offline-tests.json") == executable["offline_tests_sha256"], "Offline checks differ")
    original = read(PARENT / "reference-lock.json")
    reference = registration["reference"]
    require(file_sha(ROOT / "reference-lock-parent.json") == file_sha(PARENT / "reference-lock.json") == reference["lock_sha256"],
            "Locked reference changed")
    require(original["status"] == "selected_and_locked" and not original["qualification_executed"]
            and original["trigger"] == reference["trigger"] == "phase_geometry"
            and original["selector"] == reference["selector"] == "fixed_priority"
            and reference["alternate_selector"] == "geometry"
            and reference["threshold"] == read(PARENT / "calibration.json")["thresholds"][reference["trigger"]] == .5,
            "Locked pair or threshold differs")
    require(file_sha(ROOT / "qualification-cases.json") == original["qualification_cases_sha256"],
            "Qualification case list differs from lock")
    require(file_sha(PARENT / "sealed-confirmation-cases.json") == registration["sealed_confirmation_sha256"],
            "Sealed confirmation bytes changed")
    return tests


def check_cases(cases, plan, registration):
    require(set(cases) == {"clean", "disturbed"} and len(cases["clean"]) == 100 and len(cases["disturbed"]) == 288,
            "Qualification case counts differ")
    require(len({case["id"] for group in cases.values() for case in group}) == 388, "Duplicate case ID")
    require(Counter((case["seed"], case["layout"]) for case in cases["disturbed"]) == {
        (seed, "native" if seed < 3201024 else "shifted"): 6 for seed in range(3201000, 3201048)
    }, "Disturbed split differs")
    require(Counter((case["seed"], case["layout"]) for case in cases["clean"]) == {
        (seed, "native" if seed < 3201250 else "shifted"): 1 for seed in range(3201200, 3201300)
    }, "Clean split differs")
    require(plan == primary_plan(cases, registration["repeat_case_ids"])
            and len(plan) == len({tuple(row) for row in plan}) == registration["caps"]["primary_slots"] == 3088,
            "Frozen slot order differs")
    require(registration["repeat_case_ids"] == ["3201000-outward_workspace_displacement-high",
                                              "3201024-transport_grasp_disruption-high"], "Repeat cases differ")


def check_runtime(runner, registration, executable):
    runtime = amended.check_runtime(runner, registration, executable)
    parent_runtime = read(PARENT / "runtime.json")
    require(runner.base_sha == parent_runtime["model_sha256"] and runner.detector.identity == parent_runtime["detector_identity"]
            and runner.executor.identity == parent_runtime["recovery_identity"]
            and runner.executor.implementation_identity == registration["executor_implementation_identity"]
            == parent_runtime["executor_implementation_identity"], "Qualification model or guard differs")
    require(runtime["threads"] == runtime["interop_threads"] == len(runtime["cpu_affinity"]) == 1, "CPU allocation differs")
    return runtime


def run_disturbed(runner, budget, cases, reference):
    results = {}
    for index, case in enumerate(cases, 1):
        record = baseline.pilot_case(runner, budget, case, reference["trigger"], reference["threshold"], reference["selector"])
        require(tuple(record) == DISTURBED_ARMS, "Disturbed arm order differs", case["id"])
        baseline.append("live-anchors.jsonl", {"case": case["id"], "live_anchor": record["unprotected"].get("anchor")})
        results[case["id"]] = record
        if index % 24 == 0:
            print(baseline.encoded({"stage": "disturbed_qualification", "completed": index, **budget.totals()}).decode(),
                  flush=True)
    return results


def run_clean(runner, budget, cases, reference):
    for index, case in enumerate(cases, 1):
        state = runner.initial(case)
        for arm in CLEAN_ARMS:
            selector = reference["selector"] if arm == "reference" else None
            budget.run("qualification-clean", case, arm, lambda: runner.execute(
                case, arm, state, name=reference["trigger"], threshold=reference["threshold"], selector=selector))
        if index % 25 == 0:
            print(baseline.encoded({"stage": "clean_qualification", "completed": index, **budget.totals()}).decode(),
                  flush=True)


def run_repeats(runner, budget, cases, reference, originals, repeat_ids):
    by_id = {case["id"]: case for case in cases}
    count = 0
    for case_id in repeat_ids:
        case = by_id[case_id]
        records = baseline.pilot_case(runner, budget, case, reference["trigger"], reference["threshold"],
                                      reference["selector"], repeat=True)
        require(tuple(records) == REPEAT_ARMS, "Repeat arm order differs", case_id)
        for arm, trial in records.items():
            original = originals[case_id][arm]
            baseline.check_repeat(trial, original, case, arm)
            baseline.append("repeat-verification.jsonl", {"case": case_id, "arm": arm, "status": "pass",
                                                          "native_success": trial["success"],
                                                          "first_physical_step": trial["first_physical_step"],
                                                          "trace_sha256": trial["trace_sha256"]})
            count += 1
    return count


def main():
    amended.torch.set_num_threads(1)
    amended.torch.set_num_interop_threads(1)
    registration, executable = (read(ROOT / name) for name in ("registration.json", "executable.json"))
    tests = check_inputs(registration, executable)
    cases, plan = (read(ROOT / name) for name in ("qualification-cases.json", "planned-slots.json"))
    check_cases(cases, plan, registration)
    budget = baseline.Budget(registration["caps"], file_sha(Path(__file__)), plan, tests["usage"])
    (ROOT / "traces").mkdir(exist_ok=False)
    reference = registration["reference"]
    runner, failure, analysis = None, None, None
    verified_repeats = 0
    try:
        write("preservation-before.json", {"status": "pass", **amended.protect(registration), "utc": baseline.now()})
        require(not amended.torch.cuda.is_available(), "Accelerator exposed during CPU-only qualification")
        parent_registration = read(PARENT / "registration.json")
        runner = amended.Runner(budget, parent_registration["replay"])
        budget.runtime = check_runtime(runner, registration, executable)
        write("runtime.json", {**budget.runtime, "contract": runner.contract, "model_sha256": runner.base_sha,
                               "detector_identity": runner.detector.identity, "recovery_identity": runner.executor.identity,
                               "reference": reference})
        originals = run_disturbed(runner, budget, cases["disturbed"], reference)
        run_clean(runner, budget, cases["clean"], reference)
        verified_repeats = run_repeats(runner, budget, cases["disturbed"], reference, originals, registration["repeat_case_ids"])
        require(budget.primary == registration["caps"]["primary_slots"] and budget.engineering == 0 and verified_repeats == 8,
                "Qualification slot or repeat count differs")
    except (Exception, KeyboardInterrupt) as error:
        failure = amended.failure_record(error)
        baseline.append("errors.jsonl", {**failure, "utc": baseline.now(), **budget.totals()})
        traceback.print_exc()
    try:
        if runner:
            runner.close()
        write("preservation-after.json", {"status": "pass", **amended.protect(registration), "utc": baseline.now()})
        budget.clock_guard()
        if failure is None:
            config = read(REPO / "configs" / "recovery_v1.json")
            disturbed, clean, verification = verify_run(ROOT, cases, registration, plan, budget.totals(),
                                                         budget.runtime, budget.implementation, config)
            analysis = analyze(disturbed, clean, verified_repeats)
            write("disturbed-case-analysis.json", disturbed)
            write("clean-case-analysis.json", clean)
            write("qualification-analysis.json", analysis)
            write("independent-verification.json", {**verification, "utc": baseline.now(),
                                                    "analysis_sha256": file_sha(ROOT / "qualification-analysis.json")})
            budget.clock_guard()
    except (Exception, KeyboardInterrupt) as error:
        problem = amended.failure_record(error)
        if failure is None:
            failure = problem
        baseline.append("errors.jsonl", {**problem, "utc": baseline.now(), **budget.totals()})
        traceback.print_exc()

    status = "complete" if failure is None and analysis is not None else "blocked"
    gates = {track: analysis[track]["decision"] if status == "complete" else "BLOCKED"
             for track in ("timing", "action_selection")}
    receipt = {"status": status, "run_id": registration["run_id"], "scope": registration["scope"], "reference": reference,
               "gates": gates, "failure": failure, "compute": budget.totals(), "repeats_verified": verified_repeats,
               "confirmation_executed": False, "utc": baseline.now()}
    if status == "complete":
        receipt["qualification_analysis_sha256"] = file_sha(ROOT / "qualification-analysis.json")
    write("result.json", receipt)
    print(baseline.encoded(receipt).decode(), flush=True)
    return 0 if status == "complete" else 1


if __name__ == "__main__":
    raise SystemExit(main())
