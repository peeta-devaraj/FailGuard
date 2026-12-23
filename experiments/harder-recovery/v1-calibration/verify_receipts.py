"""Verify the archived calibration and reference selection without simulation."""

import gzip
import hashlib
import json
import math
from collections import Counter
from pathlib import Path
from time import perf_counter, process_time

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[2]
TRIGGERS = ("frozen", "phase_geometry", "classifier", "volatility")
SELECTORS = ("fixed_priority", "geometry")
SCORE_FIELDS = {"frozen": "combined", "classifier": "failure_classifier_score", "volatility": "volatility_score"}
ARMS = ("unprotected", "original_scheduling_guarded", *(f"{t}--{s}" for t in TRIGGERS for s in SELECTORS))
PHYSICAL_FAILURES = {"grasp_failure", "object_drop", "placement_failure"}


def read(name):
    return json.loads((ROOT / name).read_bytes())


def lines(name):
    path = ROOT / name
    return [json.loads(line) for line in path.read_bytes().splitlines()] if path.exists() else []


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(path):
    return sha(path.read_bytes())


def as_slot(row):
    return [row[k] for k in ("stage", "case", "arm")]


def maxima(controls, triggers):
    scores = {trigger: [] for trigger in triggers}
    for control in controls:
        for trigger in triggers:
            value = (control["phase_geometry_score"] if trigger == "phase_geometry"
                     else control["scores"]["detector_scores"][SCORE_FIELDS[trigger]])
            if value is not None:
                scores[trigger].append(value)
    return {trigger: max(values) for trigger, values in scores.items() if values}


def clean_eligible(record):
    return record["success"] and PHYSICAL_FAILURES.isdisjoint(
        event["type"] for event in record["experiment"]["failure_events"]
    )


def check_freeze(registration, executable):
    assert registration["status"] == "approved_and_frozen"
    assert digest(ROOT / "registration.json") == executable["registration_sha256"]
    assert read("schedule-tests.json")["status"] == "pass"
    assert digest(ROOT / "schedule-tests.json") == executable["schedule_test_receipt_sha256"]
    assert digest(REPO / "docs/p1_failure_audit_and_harder_benchmark_preregistration.md") == (
        registration["approved_preregistration_sha256"]
    )
    for name, expected in registration["files_sha256"].items():
        assert digest(ROOT / name) == expected, name
    for name, expected in executable["source_sha256"].items():
        assert digest(REPO / name) == expected, name
    protected = read("protected-sha256.json")
    for name, expected in protected.items():
        assert digest(REPO / name) == expected, name
    parents = {}
    for name, entry in read("parent-trees.json").items():
        directory = REPO / entry["directory"]
        inventory = {p.relative_to(directory).as_posix() for p in directory.rglob("*") if p.is_file()}
        assert inventory == set(entry["files"]), name
        tree = hashlib.sha256()
        for file, expected in sorted(entry["files"].items()):
            actual = digest(directory / file)
            assert actual == expected, file
            tree.update(file.encode() + bytes(1) + bytes.fromhex(actual))
        assert tree.hexdigest() == entry["tree_sha256"] == registration["parent_tree_sha256"][name], name
        parents[name] = {"file_count": len(inventory), "tree_sha256": tree.hexdigest()}
    for phase in ("before", "after"):
        receipt = read(f"preservation-{phase}.json")
        assert receipt["status"] == "pass" and receipt["protected_hashes"] == len(protected)
        assert receipt["p1_tree_sha256"] == registration["parent_tree_sha256"]
    return {"protected_files": len(protected), "p1_trees": parents}


def check_ledger(compute, caps, runtime, runner_sha):
    cases = read("calibration-selection-cases.json")
    case_index = {case["id"]: case for group in cases.values() for case in group}
    plan = read("planned-slots.json")
    assert {c["seed"]: c["layout"] for c in cases["calibration"]} == {
        seed: "native" if seed < 3200400 else "shifted" for seed in range(3200300, 3200500)
    }
    assert {c["seed"]: c["layout"] for c in cases["development"] if c["family"] == "none"} == {
        seed: "native" if seed < 3200630 else "shifted" for seed in range(3200600, 3200660)
    }
    assert Counter((c["seed"], c["layout"]) for c in cases["development"] if c["family"] != "none") == {
        (seed, "native" if seed < 3200512 else "shifted"): 6 for seed in range(3200500, 3200524)
    }
    assert len(case_index) == 404
    expected_plan = [["calibration", case["id"], "unprotected"] for case in cases["calibration"]]
    expected_plan.extend(["development", case["id"], arm] for case in cases["development"] for arm in ARMS)
    assert plan == expected_plan and len(plan) == len({tuple(row) for row in plan}) == caps["primary_slots"] == 2240
    assert compute["engineering_slots"] == 0
    for actual_key, cap_key in (("slots", "slots"), ("primary_slots", "primary_slots"),
                                ("retry_slots", "retries"), ("native_controls", "controls")):
        assert 0 <= compute[actual_key] <= caps[cap_key]
    for kind in ("wall", "cpu"):
        assert 0 <= compute[f"{kind}_seconds"] <= caps[f"{kind}_hours"] * 3600
    attempts = lines("attempts.jsonl")
    starts = [r for r in attempts if r["status"] == "started"]
    ends = {r["slot"]: r for r in attempts if r["status"] != "started"}
    assert len(starts) == len(ends) == compute["slots"] and len(attempts) == 2 * len(starts)
    assert [row["slot"] for row in starts] == list(range(1, len(starts) + 1))
    assert [as_slot(row) for row in starts if not row["retry"]] == plan[:compute["primary_slots"]]
    assert sum(row["retry"] for row in starts) == compute["retry_slots"]
    controls, last = 0, None
    for start in starts:
        end = ends[start["slot"]]
        assert as_slot(start) == as_slot(end) and end["retry"] == start["retry"]
        assert start["implementation_sha256"] == end["implementation_sha256"] == runner_sha
        assert start["runtime"] == end["runtime"] == {key: runtime[key] for key in start["runtime"]}
        assert start["native_controls"] == controls and 0 <= end["controls_this_slot"] <= 200
        controls += end["controls_this_slot"]
        assert end["native_controls"] == controls
        if start["retry"]:
            assert last is not None and not last["retry"] and last["status"] == "error" and as_slot(last) == as_slot(start)
        last = end
    assert controls == compute["native_controls"]
    return case_index, ends


def check_traces(case_index, ends, runtime, runner_sha):
    records = lines("records.jsonl")
    complete = {slot for slot, end in ends.items() if end["status"] == "completed"}
    assert {r["slot"] for r in records} == complete and len(records) == len(complete)
    guards = lines("workspace-guards.jsonl")
    guard_index = {(event["slot"], event["step"]): event for event in guards}
    assert len(guards) == len(guard_index)
    stages, cases = Counter(), Counter()
    counts = {arm: Counter() for arm in ARMS}
    disturbances = {}
    passive_maxima = []
    calibration_maxima = {"classifier": [], "volatility": []}
    eligible_calibration = 0
    for record in records:
        slot = record["slot"]
        end = ends[slot]
        case = case_index[record["case"]]
        assert as_slot(record) == as_slot(end) and all(record[k] == v for k, v in case.items()), slot
        assert record["implementation_sha256"] == runner_sha
        assert record["executor_implementation_identity"] == runtime["executor_implementation_identity"]
        assert record["engineering_stop"] is None and 0 <= record["interventions"] <= 2
        packed = (ROOT / record["trace"]).read_bytes()
        assert sha(packed) == record["trace_file_sha256"] == end["trace_file_sha256"], slot
        trace = json.loads(gzip.decompress(packed))
        assert all(record[key] == value for key, value in trace["summary"].items()), slot
        controls = trace["controls"]
        assert sha(json.dumps(controls, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()) == record["trace_sha256"]
        assert [row["step"] for row in controls] == list(range(len(controls))), slot
        assert record["start_step"] == 0 and 0 < len(controls) == record["episode_controls"] == end["controls_this_slot"] <= 200, slot
        assert record["restore_observation_delta"] <= 1e-6
        native = controls[-1]["evaluator_info"]["success"]
        assert (native[0] if isinstance(native, list) else native) == controls[-1]["success"] == record["success"], slot
        assert record["workspace_guard_steps"] == [row["step"] for row in controls if "workspace_guard" in row]
        for step in record["workspace_guard_steps"]:
            row = controls[step]
            event = row["workspace_guard"]
            assert guard_index.pop((slot, step)) == {"slot": slot, **event}
            assert row["executed_action"] == event["selected_action"] == event["dispatched_action"] == [0.0, 0.0, 0.0, 1.0]
            assert event["primitive_result"]["reason"] == "target_outside_workspace"
            assert not event["primitive_result"]["primitive_completed"]
        stage, arm = record["stage"], record["arm"]
        stages[stage] += 1
        cases[(stage, record["case"])] += 1
        if stage == "calibration":
            if clean_eligible(record):
                eligible_calibration += 1
                for trigger, maximum in maxima(controls, calibration_maxima).items():
                    calibration_maxima[trigger].append(maximum)
            continue
        split = "clean" if record["family"] == "none" else "disturbed"
        counts[arm][f"{split}_cases"] += 1
        counts[arm][f"{split}_success"] += int(record["success"])
        if split == "disturbed":
            counts[arm]["disturbed_cost_units"] += record["episode_controls"] + 50 * record["interventions"]
            if arm == "unprotected":
                treatment = disturbances.setdefault(record["treatment"], Counter())
                treatment["cases"] += 1
                treatment["fired"] += int(record["experiment"]["trigger_reached"])
        elif arm == "unprotected" and clean_eligible(record):
            passive_maxima.append(maxima(controls, TRIGGERS))
    assert all(slot in ends and ends[slot]["status"] != "completed" for slot, _ in guard_index)
    stats = {
        "completed_slots_by_stage": dict(stages),
        "development_cases_completed_on_all_arms": sum(s == "development" and n == 10 for (s, _), n in cases.items()),
        "traces_verified": len(records),
        "workspace_guard_events_verified": len(guards) - len(guard_index),
        "workspace_guard_events_in_unfinished_slots": len(guard_index),
        "unprotected_disturbances_reached": disturbances,
    }
    return stats, counts, passive_maxima, eligible_calibration, calibration_maxima


def check_selection(result, statistics, counts, passive_maxima, eligible_calibration, calibration_maxima):
    calibration_path = ROOT / "calibration.json"
    if not calibration_path.exists():
        assert result["status"] == "blocked"
        return
    calibration = read("calibration.json")
    assert statistics["completed_slots_by_stage"]["calibration"] == 200
    assert calibration["unprotected_eligible"] == eligible_calibration
    for trigger, values in calibration_maxima.items():
        signal = calibration["signals"][trigger]
        assert signal["maxima"] == values and signal["eligible"] == len(values)
        rank = math.ceil(0.95 * (len(values) + 1))
        threshold = sorted(values)[rank - 1] if len(values) >= 100 else None
        assert signal["rank"] == rank and signal["threshold"] == threshold
        assert threshold == calibration["thresholds"].get(trigger)
    statistics["calibration"] = {"episodes": 200, "eligible": eligible_calibration, "thresholds": calibration["thresholds"]}
    if not (ROOT / "baseline-selection.json").exists():
        assert result["status"] == "blocked"
        return

    selection = read("baseline-selection.json")
    assert statistics["completed_slots_by_stage"]["development"] == 2040
    assert statistics["development_cases_completed_on_all_arms"] == 204
    eligible_clean = len(passive_maxima)
    false_alerts = {t: sum(m.get(t, -math.inf) > calibration["thresholds"][t] for m in passive_maxima) for t in TRIGGERS}
    assert eligible_clean == selection["eligible_clean"] and false_alerts == selection["false_alerts"]
    rank = []
    for arm, stats in counts.items():
        assert stats["clean_cases"] == 60 and stats["disturbed_cases"] == 144
        reported = selection["counts"][arm]
        assert all(reported[key] == value for key, value in stats.items())
        assert math.isclose(reported["disturbed_cost"], stats["disturbed_cost_units"] / 144000)
        if "--" in arm:
            trigger, selector = arm.split("--")
            qualified = eligible_clean >= 40 and 20 * false_alerts[trigger] <= eligible_clean
            assert reported["qualified"] == qualified and reported["false_alerts"] == false_alerts[trigger]
            assert reported["eligible_clean"] == eligible_clean
            if qualified:
                rank.append([-stats["disturbed_success"], stats["disturbed_cost_units"],
                             TRIGGERS.index(trigger), SELECTORS.index(selector), trigger, selector])
    rank.sort()
    selected = rank[0][-2:] if rank else None
    assert selection["ranking"] == rank and selection["selected"] == selected
    statistics["reference_selection"] = {"selected": selected, "ranking": rank, "eligible_clean": eligible_clean,
                                        "false_alerts": false_alerts, "counts": counts}


def main():
    start_wall, start_cpu = perf_counter(), process_time()
    result, registration, executable, runtime = (read(file) for file in
                                                ("result.json", "registration.json", "executable.json", "runtime.json"))
    scope = ["clean_calibration", "reference_selection"]
    assert result["scope"] == registration["authorized_scope"] == executable["scope"] == scope
    assert result["qualification_executed"] is False
    assert runtime["contract_sha256"] == registration["runtime_contract_sha256"]
    assert runtime["executor_implementation_identity"] == registration["guarded_executor_identity"]
    assert runtime["gpu"] == 0 and runtime["threads"] == runtime["interop_threads"] == len(runtime["cpu_affinity"]) == 1
    preservation = check_freeze(registration, executable)
    runner_sha = executable["source_sha256"][(ROOT / "run_calibration_selection.py").relative_to(REPO).as_posix()]
    case_index, ends = check_ledger(result["compute"], registration["caps"], runtime, runner_sha)
    stats, counts, passive, eligible, calibration = check_traces(case_index, ends, runtime, runner_sha)
    check_selection(result, stats, counts, passive, eligible, calibration)
    if result["status"] == "complete":
        lock = read("reference-lock.json")
        assert lock["status"] == "selected_and_locked" and lock["qualification_executed"] is False
        assert [lock["trigger"], lock["selector"]] == result["selected"] == stats["reference_selection"]["selected"]
        for field, name in (("calibration_sha256", "calibration.json"), ("selection_sha256", "baseline-selection.json"),
                            ("preregistration_sha256", "preregistration.md"),
                            ("qualification_cases_sha256", "sealed-qualification-cases.json")):
            assert lock[field] == digest(ROOT / name)
    else:
        assert result["status"] == "blocked" and result["selected"] is None and not (ROOT / "reference-lock.json").exists()

    report = {
        "status": "pass",
        "run_status": result["status"],
        "run_failure": result["failure"],
        "scope": scope,
        "qualification_executed": False,
        "compute": result["compute"],
        "verification_usage": {"wall_seconds": perf_counter() - start_wall, "cpu_seconds": process_time() - start_cpu},
        **preservation,
        **stats,
    }
    with (ROOT / "independent-verification.json").open("x", encoding="utf-8") as handle:
        json.dump(report, handle, sort_keys=True, indent=2)
        handle.write("\n")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
