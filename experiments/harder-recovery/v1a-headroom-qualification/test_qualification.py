"""Check registered gate arithmetic and qualification custody without simulation."""

from copy import deepcopy
import json
from pathlib import Path

import pytest

from qualification_analysis import DELAYS, DISTURBED_ARMS, analyze, wilson_upper
from verify_qualification import inheritance_matches, primary_plan
import run_qualification as run

ROOT = Path(__file__).resolve().parent


def fixture():
    cases = json.loads((ROOT / "qualification-cases.json").read_bytes())
    disturbed = []
    for idx, case in enumerate(cases["disturbed"]):
        within_seed = idx % 6
        base = within_seed not in (0, 3)
        outcomes = dict.fromkeys(DISTURBED_ARMS, base)
        outcomes.update(force_regrasp=base or within_seed == 0, force_realign=base or within_seed == 3)
        timing_rescue = within_seed == (0 if case["seed"] % 2 == 0 else 3)
        timing = [{"delay": delay, "scheduled_activation": 10 + delay, "actual_first_physical": 12 + delay,
                   "actual_first_action_changed": delay != 0, "native_success": base or (delay == 5 and timing_rescue)}
                  for delay in DELAYS]
        disturbed.append({**case, "live_anchor": 10, "disturbance_fired": True, "passive_legal_steps_after_anchor": [11],
                          "reference_first_physical": 12, "reference_scheduled_activation": 11, "reference_timed_out": False,
                          "timing": timing, "successes": outcomes, "matched_both_actions_legal": True,
                          "diagnostics": {"workspace_rejections": 0, "unsafe_descent_rejections": 0,
                                          "completed_lift_without_native_success": False, "open_gripper_realign_failures": 0}})
    clean = [{**case, "unprotected_success": True, "reference_success": True, "eligible": True, "false_alert": idx < 2}
             for idx, case in enumerate(cases["clean"])]
    return disturbed, clean


def test_registered_pair_and_case_plan():
    registration = json.loads((ROOT / "registration.json").read_bytes())
    cases = json.loads((ROOT / "qualification-cases.json").read_bytes())
    plan = json.loads((ROOT / "planned-slots.json").read_bytes())
    run.check_cases(cases, plan, registration)
    assert plan == primary_plan(cases, registration["repeat_case_ids"])
    assert registration["caps"] == {"primary_slots": 3088, "slots": 3120, "retries": 32, "controls": 624000,
                                    "wall_hours": 8, "cpu_hours": 8, "workers": 1, "gpu": 0}
    assert not (ROOT / "sealed-confirmation-cases.json").exists()
    altered = deepcopy(plan)
    altered[0][0] = "confirmation"
    with pytest.raises(run.baseline.IntegrityError, match="slot order"):
        run.check_cases(cases, altered, registration)


def test_two_oracles_and_fixed_bootstrap_pass_when_all_registered_checks_pass():
    disturbed, clean = fixture()
    result = analyze(disturbed, clean, 8)
    assert all(result["common_checks"].values())
    assert result["timing"]["decision"] == result["action_selection"]["decision"] == "GO"
    assert result["timing"]["gain"] == 48 / 288 and result["action_selection"]["gain"] == 96 / 288
    assert result["timing"]["interval_95"] == pytest.approx([1 / 6, 1 / 6])
    assert result["action_selection"]["interval_95"] == pytest.approx([1 / 3, 1 / 3])
    assert result["live_anchors"] == 288 and result["repeats_verified"] == 8
    assert len(result["by_family_dose_layout"]) == 12


def test_difficulty_above_upper_limit_yields_two_no_go_decisions():
    disturbed, clean = fixture()
    for case in disturbed[:120]:
        case["successes"]["reference"] = True
    result = analyze(disturbed, clean, 8)
    assert not result["common_checks"]["reference_success_between_50_and_80_percent"]
    assert result["timing"]["decision"] == result["action_selection"]["decision"] == "NO-GO"


def test_unstable_alternate_blocks_both_at_15_of_288_advantage():
    disturbed, clean = fixture()
    failures = [case for case in disturbed if not case["successes"]["reference"]]
    for case in failures[:14]:
        case["successes"]["alternate"] = True
    result = analyze(disturbed, clean, 8)
    assert result["common_checks"]["alternate_improvement_below_5_points"]
    failures[14]["successes"]["alternate"] = True
    result = analyze(disturbed, clean, 8)
    assert not result["common_checks"]["alternate_improvement_below_5_points"]
    assert result["timing"]["decision"] == result["action_selection"]["decision"] == "BLOCKED"


def test_wilson_can_fail_even_when_point_estimate_passes():
    assert wilson_upper(3, 80) > .10
    assert wilson_upper(2, 80) <= .10
    assert wilson_upper(0, 100) == pytest.approx(.0369934982)
    assert wilson_upper(0, 0) is None


def test_timing_gain_without_a_new_actual_start_fails_timing_specific_gate_only():
    disturbed, clean = fixture()
    for case in disturbed:
        for schedule in case["timing"]:
            schedule["actual_first_action_changed"] = False
    result = analyze(disturbed, clean, 8)
    assert result["timing"]["gain"] == 48 / 288
    assert result["timing"]["decision"] == "NO-GO" and result["action_selection"]["decision"] == "GO"


def test_action_only_groups_must_allow_disjoint_assignments():
    disturbed, clean = fixture()
    seeds = sorted({case["seed"] for case in disturbed})[:7]
    for case in disturbed:
        case["matched_both_actions_legal"] = case["seed"] in seeds
    result = analyze(disturbed, clean, 8)
    action = result["action_selection"]
    assert len(action["regrasp_only_seeds"]) == len(action["realign_only_seeds"]) == 7
    assert action["distinct_action_only_seeds"] == 7
    assert action["decision"] == "NO-GO"


def test_inherited_outcome_follows_original_and_carries_no_new_trace():
    original = {"success": False, "episode_controls": 200, "interventions": 0,
                "trace": "traces/0001.json.gz", "trace_sha256": "rows", "trace_file_sha256": "gzip", "physical_steps": []}
    inherited = {**original, "inherited": "assigned_action_ineligible"}
    inheritance_matches(inherited, original, "assigned_action_ineligible", "fixture")
    with pytest.raises(AssertionError):
        inheritance_matches({**inherited, "success": True}, original, "assigned_action_ineligible", "fixture")
