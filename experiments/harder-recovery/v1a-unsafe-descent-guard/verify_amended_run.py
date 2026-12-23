"""Read the new raw traces and recompute the amended benchmark decisions."""

from collections import Counter
from datetime import datetime, timezone
import gzip
import importlib.util
import json
from pathlib import Path

VERIFY_PARENT = Path(__file__).resolve().parent.with_name("v1-calibration") / "verify_receipts.py"
OPEN = [0., 0., 0., 1.]


def parent_checks(root):
    spec = importlib.util.spec_from_file_location("blocked_harder_verifier", VERIFY_PARENT)
    checks = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checks)
    checks.ROOT = root
    return checks


def check_regrasp_guards(checks, replay, ends, expected_executor, selected):
    starts = [row for row in checks.lines("attempts.jsonl") if row["status"] == "started" and not row["retry"]]
    primary_replay = starts[replay["primary_slot"] - 1] if len(starts) >= replay["primary_slot"] else None
    guards = checks.lines("regrasp-guards.jsonl")
    index = {(event["slot"], event["step"]): event for event in guards}
    assert len(index) == len(guards)
    workspace = {(event["slot"], event["step"]): event for event in checks.lines("workspace-guards.jsonl")}
    primary_receipt = None
    counts = Counter()
    shared = {}
    complete_guard_slots = set()
    for record in checks.lines("records.jsonl"):
        slot = record["slot"]
        start = shared.setdefault((record["stage"], record["case"]), record["start_snapshot_components"])
        assert record["start_snapshot_components"] == start, slot
        if record["arm"] == "unprotected":
            assert record["interventions"] == 0
        events = record["regrasp_guard_steps"]
        audited = [(event["step"], event["reason"]) for event in events]
        guard_results = [(attempt["end_step"] - 1, attempt["reason"]) for attempt in record["primitive_outcomes"]
                         if attempt["name"] == "regrasp"
                         and attempt["reason"] in ("target_outside_workspace", "unsafe_descent_geometry")]
        assert audited == guard_results, slot
        if not events:
            continue
        assert record["arm"] != "unprotected"
        complete_guard_slots.add(slot)
        trace = json.loads(gzip.decompress((checks.ROOT / record["trace"]).read_bytes()))
        for step, reason in audited:
            row = trace["controls"][step]
            event = row["regrasp_guard"]
            assert index.pop((slot, step)) == {"slot": slot, **event}
            assert event["reason"] == event["primitive"]["guard_failure"] == reason
            assert row["selected_action"] == row["executed_action"] == event["selected_action"] == event["dispatched_action"] == OPEN
            assert event["dispatched"] is True and event["controls_charged"] == 1 and event["additional_interventions"] == 0
            assert event["implementation_identity"] == expected_executor
            result = event["primitive_result"]
            assert row["primitive_result"] == result and result["reason"] == reason and not result["primitive_completed"]
            assert row["interventions"] == event["primitive"]["intervention_index"] == result["intervention_index"]
            assert result["end_step"] == step + 1 and result["duration"] == event["primitive"]["duration"] + 1
            assert result["return_to_policy"] == (not (row["terminated"] or row["truncated"]) and step < 199)
            if reason == "target_outside_workspace":
                assert workspace.pop((slot, step)) == {"slot": slot, **row["workspace_guard"]}
            counts[reason] += 1
            if (record["case"], record["arm"], step, reason) == (
                replay["case"], replay["arm"], replay["rejection_step"], replay["reason"]
            ):
                assert primary_replay is not None and primary_replay["case"] == record["case"] and primary_replay["arm"] == record["arm"]
                assert record["first_physical_step"] == event["primitive"]["start_step"] == replay["regrasp_start"]
                assert event["primitive"]["stage"] == "close" and event["frozen_proposed_action"] == [0., 0., 0., -1.]
                primary_receipt = {"status": "pass", "primary_slot": replay["primary_slot"], "actual_slot": slot,
                                   "case": record["case"], "arm": record["arm"], "regrasp_start": replay["regrasp_start"],
                                   "control": step, "reason": reason, "selected_action": OPEN, "dispatched_action": OPEN,
                                   "controls_charged": 1, "additional_interventions": 0, "native_success": record["success"]}
    assert all(ends[slot]["status"] != "completed" for slot, _ in index)
    assert all(ends[slot]["status"] != "completed" for slot, _ in workspace)
    if selected is not None:
        assert primary_receipt is not None
    return {"guard_events_by_reason": dict(counts), "slots_with_verified_guard_events": len(complete_guard_slots),
            "guard_events_in_unfinished_slots": len(index), "archived_stop_replay": primary_receipt}


def verify_run(root, registration, runtime, runner_sha, compute, selected):
    checks = parent_checks(root)
    assert runtime["gpu"] == 0 and runtime["threads"] == runtime["interop_threads"] == len(runtime["cpu_affinity"]) == 1
    for phase in ("before", "after"):
        receipt = checks.read(f"preservation-{phase}.json")
        assert receipt["status"] == "pass" and receipt["protected_hashes"] == 1813
        assert receipt["historical_tree_sha256"] == registration["parent_tree_sha256"]
    cases, ends = checks.check_ledger(compute, registration["caps"], runtime, runner_sha)
    stats, counts, passive, eligible, calibration = checks.check_traces(cases, ends, runtime, runner_sha)
    checks.check_selection({"status": "complete" if selected else "blocked"}, stats, counts, passive, eligible, calibration)
    guards = check_regrasp_guards(checks, registration["replay"], ends, runtime["executor_implementation_identity"], selected)
    if selected is not None:
        assert stats["reference_selection"]["selected"] == list(selected)
        assert compute["primary_slots"] == 2240 and stats["traces_verified"] == 2240
    analysis_counts = {arm: dict(values) for arm, values in counts.items()}
    return {"status": "pass", "recomputed_selection": selected, "run_id": registration["run_id"],
            "preservation": checks.read("preservation-after.json"), "arm_labels": registration["arm_labels"],
            "partial_arm_counts": analysis_counts if selected is None else None,
            "utc": datetime.now(timezone.utc).isoformat(), **stats, **guards}
