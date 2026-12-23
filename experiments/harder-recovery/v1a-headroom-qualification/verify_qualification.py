"""Verify attempted slots and native traces before scoring qualification."""

from collections import Counter
import gzip
import hashlib
import json

from failguard.evaluation import PHYSICAL as PHYSICAL_FAILURES
from failguard.recovery import RecoveryExecutor

from qualification_analysis import CLEAN_ARMS, DELAYS, DISTURBED_ARMS, FORCED, REPEAT_ARMS, case_result

OPEN = [0., 0., 0., 1.]
PHYSICAL_ACTIONS = ("regrasp", "realign")
GUARD_REASONS = ("target_outside_workspace", "unsafe_descent_geometry")
HISTORY = ("observation", "base_action", "selected_action", "executed_action", "next_observation", "scores", "success",
           "terminated", "truncated", "evaluator_info", "failure_event", "disturbance_event")
REPEAT_FIELDS = ("success", "physical_steps", "trace_sha256", "start_snapshot_components", "inherited")


def read_json(path):
    return json.loads(path.read_bytes())


def read_lines(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()] if path.exists() else []


def digest(data):
    return hashlib.sha256(data).hexdigest()


def control_sha(controls):
    return digest(json.dumps(controls, sort_keys=True, allow_nan=False, separators=(",", ":")).encode())


def slot_key(row):
    return [row["stage"], row["case"], row["arm"]]


def primary_plan(cases, repeat_ids):
    plan = [["opportunity", case["id"], arm] for case in cases["disturbed"] for arm in DISTURBED_ARMS]
    plan.extend(["qualification-clean", case["id"], arm] for case in cases["clean"] for arm in CLEAN_ARMS)
    plan.extend(["opportunity-repeat", case_id, "repeat--" + arm] for case_id in repeat_ids for arm in REPEAT_ARMS)
    return plan


def check_ledger(root, plan, compute, caps, executable_sha, runtime):
    job_rows = read_lines(root / "attempts.jsonl")
    starts = [row for row in job_rows if row["status"] == "started"]
    ends = {row["slot"]: row for row in job_rows if row["status"] != "started"}
    assert len(starts) == len(ends) == compute["slots"] and len(job_rows) == 2 * len(starts)
    assert [row["slot"] for row in starts] == list(range(1, len(starts) + 1))
    assert [slot_key(row) for row in starts if not row["retry"]] == plan
    assert len(plan) == compute["primary_slots"] == caps["primary_slots"] == 3088
    assert sum(row["retry"] for row in starts) == compute["retry_slots"] <= caps["retries"]
    assert len(starts) <= caps["slots"] and compute["engineering_slots"] == 0
    for kind in ("wall", "cpu"):
        assert compute[f"{kind}_seconds"] <= caps[f"{kind}_hours"] * 3600
    charged = 0
    for row in starts:
        end = ends[row["slot"]]
        assert slot_key(end) == slot_key(row) and end["retry"] == row["retry"]
        assert end["implementation_sha256"] == row["implementation_sha256"] == executable_sha
        assert end["runtime"] == row["runtime"] == runtime
        assert row["native_controls"] == charged and 0 <= end["controls_this_slot"] <= 200
        charged += end["controls_this_slot"]
        assert end["native_controls"] == charged
        if row["retry"]:
            previous = ends[row["slot"] - 1]
            assert slot_key(previous) == slot_key(row) and previous["status"] == "error" and not previous["retry"]
        assert end["status"] in ("completed", "error")
    assert charged == compute["native_controls"] <= caps["controls"]
    candidate_records = read_lines(root / "records.jsonl")
    assert all(row["slot"] in ends and slot_key(row) == slot_key(ends[row["slot"]]) for row in candidate_records)
    records = [row for row in candidate_records if ends[row["slot"]]["status"] == "completed"]
    assert len(records) == len(plan)
    assert {tuple(slot_key(row)) for row in records} == set(map(tuple, plan))
    assert {row["slot"] for row in records} == {slot for slot, end in ends.items() if end["status"] == "completed"}
    inventory = {path.relative_to(root).as_posix() for path in (root / "traces").glob("*.json.gz")}
    traces = {record["trace"] for record in records}
    failed_attempt_paths = {f"traces/{slot:04d}.json.gz" for slot, end in ends.items() if end["status"] == "error"}
    assert traces <= inventory <= traces | failed_attempt_paths, "Trace inventory differs"
    return {tuple(slot_key(row)): (row, ends[row["slot"]]) for row in records}, ends


def verify_guards(record, controls, guard_index, counts):
    slot = record["slot"]
    guards = [(row["step"], row["regrasp_guard"]["reason"]) for row in controls if "regrasp_guard" in row]
    expected = [(row["step"], row["primitive_result"]["reason"]) for row in controls
                if row["primitive_result"] and row["primitive_result"]["name"] == "regrasp"
                and row["primitive_result"]["reason"] in GUARD_REASONS]
    assert expected == guards
    assert record["regrasp_guard_steps"] == [{"step": step, "reason": reason} for step, reason in guards]
    for step, reason in guards:
        row = controls[step]
        event = row["regrasp_guard"]
        # A continuation trace may include a prior branch history. Only charge its own controls.
        if step >= record["start_step"]:
            assert guard_index.pop((slot, step)) == {"slot": slot, **event}
            counts[reason] += 1
        assert row["selected_action"] == row["executed_action"] == event["selected_action"] == event["dispatched_action"] == OPEN
        assert event["primitive"]["guard_failure"] == reason and event["dispatched"] is True
        assert event["controls_charged"] == 1 and event["additional_interventions"] == 0
        assert event["implementation_identity"] == record["executor_implementation_identity"]
        result = event["primitive_result"]
        assert result == row["primitive_result"] and not result["primitive_completed"] and result["reason"] == reason
        assert result["end_step"] == step + 1 and result["duration"] == event["primitive"]["duration"] + 1
        assert result["intervention_index"] == row["interventions"] == event["primitive"]["intervention_index"]
        assert result["return_to_policy"] == (not (row["terminated"] or row["truncated"]) and step < 199)


def check_trace(root, entry, case, runtime, runner_sha, guard_index, guard_counts):
    record, end = entry
    assert all(record[k] == value for k, value in case.items()), record["slot"]
    assert record["implementation_sha256"] == runner_sha and record["runtime"] == runtime
    assert record["executor_implementation_identity"] == runtime["executor_implementation_identity"]
    assert 0 <= record["interventions"] <= 2 and record["restore_observation_delta"] <= 1e-6
    assert record["engineering_stop"] is None
    assert record["trace_file_sha256"] == end["trace_file_sha256"]
    assert slot_key(record) == slot_key(end)
    if record.get("inherited"):
        assert end["controls_this_slot"] == 0
        return record, None

    packed = (root / record["trace"]).read_bytes()
    assert digest(packed) == record["trace_file_sha256"]
    trace = json.loads(gzip.decompress(packed))
    summary = trace["summary"]
    executed_arm = record["arm"].removeprefix("repeat--")
    assert summary["arm"] == executed_arm and all(record[key] == value for key, value in summary.items() if key != "arm")
    rows = trace["controls"]
    assert [row["step"] for row in rows] == list(range(len(rows)))
    start, stop = record["start_step"], len(rows)
    assert 0 <= start < stop == record["episode_controls"] <= 200 and stop - start == end["controls_this_slot"]
    assert control_sha(rows) == record["trace_sha256"]
    native = rows[-1]["evaluator_info"]["success"]
    assert (native[0] if isinstance(native, list) else native) == rows[-1]["success"] == record["success"]
    assert rows[-1]["terminated"] == record["terminated"] and rows[-1]["truncated"] == record["truncated"]
    decisions = [row["step"] for row in rows if row["decision"] and row["decision"]["action"] in PHYSICAL_ACTIONS]
    assert decisions == record["physical_steps"]
    assert record["first_physical_step"] == (decisions[0] if decisions else None)
    assert rows[-1]["interventions"] == record["interventions"] and all(0 <= row["interventions"] <= 2 for row in rows)
    verify_guards(record, rows, guard_index, guard_counts)
    return record, rows


def inheritance_matches(child, source, expected_reason, label):
    assert child.get("inherited") == expected_reason, (label, child.get("inherited"))
    inherited_fields = ("success", "episode_controls", "interventions", "trace", "trace_sha256", "trace_file_sha256", "physical_steps")
    assert all(child[key] == source[key] for key in inherited_fields), label


def paired_prefix(rows, passive, start, first_physical):
    pre_end = first_physical if first_physical is not None else len(rows)
    assert pre_end <= len(passive)
    for step in range(start, pre_end):
        assert all(rows[step][key] == passive[step][key] for key in HISTORY), step


def verify_disturbed(case, checked, executor, anchor_receipts):
    records = {arm: item[0] for arm, item in checked.items()}
    passive, rows = checked["unprotected"]
    reference, reference_rows = checked["reference"]
    assert passive["interventions"] == 0 and passive["start_step"] == 0 and rows
    onset = passive["disturbance_onset"]
    duration = 1 if case["family"] == "source_impulse" else case["dose"]
    end = onset + duration if onset is not None else None
    anchor = end if end is not None and end < len(rows) else None
    assert anchor_receipts[case["id"]] == anchor, case["id"]
    legal_steps = []
    open_realign_failures = 0
    if anchor is None:
        for arm in DISTURBED_ARMS[1:]:
            reason = "assigned_action_ineligible" if arm in FORCED else "no_live_post_disturbance_anchor"
            parent = reference if arm in FORCED else passive
            inheritance_matches(records[arm], parent, reason, (case["id"], arm))
    else:
        legal_steps = [row["step"] for row in rows[anchor:] if any(
            choice["eligible"] for name, choice in executor.eligibility(row["observation"], row["step"]).items()
            if name in PHYSICAL_ACTIONS
        )]
        for arm in DISTURBED_ARMS[1:-2]:
            trial, trial_rows = checked[arm]
            assert trial_rows and trial["start_step"] == anchor
            assert trial["start_snapshot_components"] == reference["start_snapshot_components"]
            assert trial_rows[:anchor] == rows[:anchor]
            paired_prefix(trial_rows, rows, anchor, trial["first_physical_step"])
            assert not any(row["disturbance_event"] for row in trial_rows[anchor:])
        for delay in DELAYS:
            trial = records[f"delay_{delay}"]
            assert trial["scheduled_activation_step"] == anchor + delay
            assert trial["first_physical_step"] is None or trial["first_physical_step"] >= anchor + delay
        first = reference["first_physical_step"]
        eligible = reference_rows[first]["decision"]["eligible"] if first is not None else []
        forcings = []
        for arm in FORCED:
            trial, trial_rows = checked[arm]
            requested = arm.removeprefix("force_")
            if requested in eligible:
                assert trial_rows and trial["start_step"] == trial["first_physical_step"] == first
                assert trial_rows[:first] == reference_rows[:first]
                assert trial_rows[first]["observation"] == reference_rows[first]["observation"]
                assert trial_rows[first]["decision"]["action"] == requested
                assert trial_rows[first]["decision"]["eligible"] == eligible
                forcings.append(trial["start_snapshot_components"])
            else:
                inheritance_matches(trial, reference, "assigned_action_ineligible", (case["id"], arm))
        if len(forcings) == 2:
            assert forcings[0] == forcings[1]
        open_realign_failures = sum(attempt["name"] == "realign" and not attempt["primitive_completed"]
                                   and reference_rows[attempt["end_step"] - 1]["executed_action"][-1] == 1.
                                   for attempt in reference["primitive_outcomes"])
    return case_result(case, anchor, legal_steps, records, open_realign_failures)


def verify_clean(case, checked, threshold):
    passive, passive_rows = checked["unprotected"]
    reference, reference_rows = checked["reference"]
    assert passive_rows and reference_rows and passive["interventions"] == 0
    assert passive["start_step"] == reference["start_step"] == 0
    assert passive["start_snapshot_components"] == reference["start_snapshot_components"]
    assert not passive["experiment"]["disturbances"] and not reference["experiment"]["disturbances"]
    paired_prefix(reference_rows, passive_rows, 0, reference["first_physical_step"])
    eligible = passive["success"] and not any(event["type"] in PHYSICAL_FAILURES
                                               for event in passive["experiment"]["failure_events"])
    actual = any(row["phase_geometry_score"] > threshold for row in passive_rows)
    assert actual == bool(passive["reference_alert_steps"])
    return {**case, "eligible": eligible, "false_alert": actual, "unprotected_success": passive["success"],
            "reference_success": reference["success"]}


def verify_run(root, cases, registration, plan, compute, runtime, runner_sha, recovery_config):
    assert runtime["threads"] == runtime["interop_threads"] == len(runtime["cpu_affinity"]) == 1 and runtime["gpu"] == 0
    records, ends = check_ledger(root, plan, compute, registration["caps"], runner_sha, runtime)
    guards = read_lines(root / "regrasp-guards.jsonl")
    guard_index = {(guard["slot"], guard["step"]): guard for guard in guards}
    assert len(guard_index) == len(guards)
    guard_counts = Counter()
    receipts = read_lines(root / "live-anchors.jsonl")
    anchors = {row["case"]: row["live_anchor"] for row in receipts}
    assert len(anchors) == len(receipts) == len(cases["disturbed"])
    repeats = read_lines(root / "repeat-verification.jsonl")
    expected_repeats = {(case, arm) for case in registration["repeat_case_ids"] for arm in REPEAT_ARMS}
    assert {(r["case"], r["arm"]) for r in repeats if r["status"] == "pass"} == expected_repeats and len(repeats) == 8

    def checked(stage, case, arms, prefix=""):
        return {arm: check_trace(root, records[(stage, case["id"], prefix + arm)], case, runtime, runner_sha,
                                 guard_index, guard_counts) for arm in arms}

    eligibility_executor = RecoveryExecutor(recovery_config)
    case_index = {case["id"]: case for case in cases["disturbed"]}
    disturbed = [verify_disturbed(case, checked("opportunity", case, DISTURBED_ARMS), eligibility_executor, anchors)
                 for case in cases["disturbed"]]
    clean = [verify_clean(case, checked("qualification-clean", case, CLEAN_ARMS), registration["reference"]["threshold"])
             for case in cases["clean"]]

    for case_id in registration["repeat_case_ids"]:
        case = case_index[case_id]
        for arm, (repeat, _) in checked("opportunity-repeat", case, REPEAT_ARMS, prefix="repeat--").items():
            original, _ = records[("opportunity", case_id, arm)]
            assert all(repeat.get(key) == original.get(key) for key in REPEAT_FIELDS)

    assert all(ends[slot]["status"] != "completed" for slot, _ in guard_index)
    return disturbed, clean, {"status": "pass", "primary_slots_verified": len(records),
                              "distinct_trace_files_verified": len({rec["trace"] for rec, _ in records.values()}),
                              "inherited_slots_verified": sum(bool(rec.get("inherited")) for rec, _ in records.values()),
                              "guard_events_by_reason": dict(guard_counts),
                              "guard_events_in_unfinished_slots": len(guard_index), "repeats_verified": len(repeats)}
