"""Prespecified qualification gates and within-layout paired intervals."""

from collections import Counter, defaultdict
import math
from statistics import NormalDist

import numpy as np

DELAYS = (0, 2, 5, 10, 20)
SCHEDULES = tuple(f"delay_{d}" for d in DELAYS)
FORCED = ("force_regrasp", "force_realign")
DISTURBED_ARMS = ("unprotected", "reference", "alternate", *SCHEDULES, *FORCED)
REPEAT_ARMS = ("unprotected", "reference", "delay_0", "force_regrasp")
CLEAN_ARMS = ("unprotected", "reference")


def wilson_upper(events, total):
    if total == 0:
        return None
    z = NormalDist().inv_cdf(.975)
    rate = events / total
    return (rate + z * z / (2 * total) + z * math.sqrt((rate * (1 - rate) + z * z / (4 * total)) / total)) / (
        1 + z * z / total
    )


def paired_intervals(disturbed, timing_wins, action_wins):
    rng = np.random.Generator(np.random.PCG64(3200901))
    draws = []
    for layout in ("native", "shifted"):
        seed_totals = defaultdict(lambda: [0, 0, 0])
        for case in disturbed:
            if case["layout"] == layout:
                counts = seed_totals[case["seed"]]
                counts[0] += int(case["id"] in timing_wins)
                counts[1] += int(case["id"] in action_wins)
                counts[2] += 1
        assert len(seed_totals) == 24 and all(values[2] == 6 for values in seed_totals.values())
        means = np.asarray([seed_totals[seed][:2] for seed in sorted(seed_totals)], dtype=float) / 6
        indices = rng.integers(0, len(means), size=(20000, len(means)))
        draws.append(means[indices].mean(axis=1))
    intervals = np.quantile(np.mean(draws, axis=0), [.025, .975], axis=0)
    return intervals.T.tolist()


def headroom(disturbed, wins, reference_successes, interval):
    total = len(disturbed)
    winning_cases = [case for case in disturbed if case["id"] in wins]
    seeds = sorted({case["seed"] for case in winning_cases})
    by_layout = {layout: len({case["seed"] for case in winning_cases if case["layout"] == layout})
                 for layout in ("native", "shifted")}
    by_family = {family: len({case["seed"] for case in winning_cases if case["family"] == family})
                 for family in ("source_impulse", "grasp_disruption")}
    oracle_successes = reference_successes + len(wins)
    return {"cases": total, "reference_successes": reference_successes, "oracle_successes": oracle_successes,
            "rescued_cases": sorted(wins), "rescue_count": len(wins), "gain": len(wins) / total,
            "interval_95": interval, "winning_seeds": seeds, "winning_seeds_by_layout": by_layout,
            "winning_seeds_by_family": by_family,
            "checks": {"oracle_success_at_least_75_percent": 4 * oracle_successes >= 3 * total,
                       "gain_at_least_15_points": 20 * len(wins) >= 3 * total,
                       "paired_lower_bound_at_least_5_points": interval[0] >= .05,
                       "at_least_12_winning_seeds": len(seeds) >= 12,
                       "at_least_4_winning_seeds_per_layout": min(by_layout.values()) >= 4,
                       "at_least_3_winning_seeds_per_family": min(by_family.values()) >= 3}}


def case_result(case, anchor, passive_legal_steps, arms, failed_open_realigns):
    reference = arms["reference"]
    timing = []
    for delay in DELAYS:
        candidate = arms[f"delay_{delay}"]
        scheduled = candidate["scheduled_activation_step"]
        actual = candidate["first_physical_step"]
        timing.append({"delay": delay, "scheduled_activation": scheduled, "actual_first_physical": actual,
                       "actual_first_action_changed": actual is not None and actual != reference["first_physical_step"],
                       "native_success": candidate["success"], "inherited": candidate.get("inherited")})
    counts = {arm: record["success"] for arm, record in arms.items()}
    return {**case, "live_anchor": anchor, "disturbance_fired": arms["unprotected"]["experiment"]["trigger_reached"],
            "passive_legal_steps_after_anchor": passive_legal_steps,
            "reference_first_physical": reference["first_physical_step"],
            "reference_scheduled_activation": reference["activation_step"],
            "alternate_first_physical": arms["alternate"]["first_physical_step"],
            "alternate_scheduled_activation": arms["alternate"]["activation_step"],
            "reference_timed_out": reference["truncated"] and reference["episode_controls"] == 200,
            "timing": timing, "successes": counts,
            "matched_both_actions_legal": all(not arms[arm].get("inherited") for arm in FORCED),
            "forced_actions": {arm: {"actual_first_physical": arms[arm]["first_physical_step"],
                                     "inherited": arms[arm].get("inherited")} for arm in FORCED},
            "diagnostics": {
                "workspace_rejections": sum(a["reason"] == "target_outside_workspace" for a in reference["primitive_outcomes"]),
                "unsafe_descent_rejections": sum(a["reason"] == "unsafe_descent_geometry" for a in reference["primitive_outcomes"]),
                "completed_lift_without_native_success": not reference["success"] and any(
                    a["name"] == "regrasp" and a["primitive_completed"] and a["reason"] == "observed_lift_proxy"
                    for a in reference["primitive_outcomes"]
                ),
                "open_gripper_realign_failures": failed_open_realigns,
            }}


def group_report(disturbed):
    groups = defaultdict(list)
    for case in disturbed:
        groups[(case["family"], case["dose"], case["layout"])].append(case)
    return [{"family": family, "dose": dose, "layout": layout, "cases": len(cases),
             "success_by_arm": {arm: sum(c["successes"][arm] for c in cases) for arm in DISTURBED_ARMS},
             "live_anchors": sum(c["live_anchor"] is not None for c in cases),
             "unreached_disturbances": sum(not c["disturbance_fired"] for c in cases),
             "no_legal_action_before_timeout": sum(c["live_anchor"] is not None and c["reference_timed_out"]
                                                  and not c["passive_legal_steps_after_anchor"] for c in cases),
             "reference_with_no_actual_physical_start": sum(c["reference_first_physical"] is None for c in cases),
             "reference_workspace_rejections": sum(c["diagnostics"]["workspace_rejections"] for c in cases),
             "reference_unsafe_descent_rejections": sum(c["diagnostics"]["unsafe_descent_rejections"] for c in cases),
             "reference_completed_lifts_without_native_success": sum(
                 c["diagnostics"]["completed_lift_without_native_success"] for c in cases
             ),
             "reference_open_gripper_realign_failures": sum(c["diagnostics"]["open_gripper_realign_failures"] for c in cases)}
            for (family, dose, layout), cases in sorted(groups.items())]


def analyze(disturbed, clean, repeats_verified):
    assert len(disturbed) == 288 and len(clean) == 100 and repeats_verified == 8
    total = len(disturbed)
    ref = sum(case["successes"]["reference"] for case in disturbed)
    alternate = sum(case["successes"]["alternate"] for case in disturbed)
    timing_wins, action_wins = set(), set()
    changed_winning_seeds, regrasp_only, realign_only = set(), set(), set()
    unchanged_cases = set()
    exposure = defaultdict(Counter)
    exposed_failures = with_legal_action = 0

    for case in disturbed:
        native = case["successes"]
        seed = case["seed"]
        group = exposure[(case["family"], case["layout"])]
        group["cases"] += 1
        anchor = case["live_anchor"]
        if anchor is not None:
            group["live_anchors"] += 1
            if not native["reference"]:
                exposed_failures += 1
                with_legal_action += bool(case["passive_legal_steps_after_anchor"])
        if not native["reference"]:
            winners = [entry for entry in case["timing"] if entry["native_success"]]
            if winners:
                timing_wins.add(case["id"])
                if any(entry["actual_first_action_changed"] for entry in winners):
                    changed_winning_seeds.add(seed)
            if any(native[arm] for arm in FORCED):
                action_wins.add(case["id"])
        if case["matched_both_actions_legal"]:
            if native["force_regrasp"] and not native["force_realign"]:
                regrasp_only.add(seed)
            if native["force_realign"] and not native["force_regrasp"]:
                realign_only.add(seed)
        if any(entry["scheduled_activation"] is not None and entry["scheduled_activation"] != case["reference_scheduled_activation"]
               and entry["actual_first_physical"] == case["reference_first_physical"] for entry in case["timing"]):
            unchanged_cases.add(case["id"])

    group_exposure = [{"family": family, "layout": layout, "live_anchors": counts["live_anchors"], "cases": counts["cases"]}
                      for (family, layout), counts in sorted(exposure.items())]
    assert len(group_exposure) == 4 and all(group["cases"] == 72 for group in group_exposure)
    live = sum(c["live_anchors"] for c in group_exposure)
    eligible = sum(case["eligible"] for case in clean)
    false_alerts = sum(case["eligible"] and case["false_alert"] for case in clean)
    upper = wilson_upper(false_alerts, eligible)
    clean_unprotected = sum(case["unprotected_success"] for case in clean)
    clean_reference = sum(case["reference_success"] for case in clean)
    comparator_stable = 20 * (alternate - ref) < total
    common_checks = {
        "live_anchors_at_least_90_percent": 10 * live >= 9 * total,
        "live_anchors_at_least_80_percent_per_family_layout": all(
            5 * group["live_anchors"] >= 4 * group["cases"] for group in group_exposure
        ),
        "reference_success_between_50_and_80_percent": 2 * ref >= total and 5 * ref <= 4 * total,
        "legal_action_for_half_of_reference_failures_with_anchor": exposed_failures > 0 and 2 * with_legal_action >= exposed_failures,
        "at_least_80_eligible_clean": eligible >= 80,
        "passive_clean_false_alerts_at_most_5_percent": eligible > 0 and 20 * false_alerts <= eligible,
        "clean_wilson_upper_at_most_10_percent": upper is not None and upper <= .10,
        "clean_success_loss_at_most_5_points": 20 * (clean_unprotected - clean_reference) <= len(clean),
        "alternate_improvement_below_5_points": comparator_stable,
        "contract_integrity": True,
    }
    timing_interval, action_interval = paired_intervals(disturbed, timing_wins, action_wins)
    timing = headroom(disturbed, timing_wins, ref, timing_interval)
    timing.update(changed_actual_start_winning_seeds=sorted(changed_winning_seeds),
                  cases_with_changed_schedule_same_actual_start=sorted(unchanged_cases))
    timing["checks"]["at_least_8_rescue_seeds_with_changed_actual_start"] = len(changed_winning_seeds) >= 8
    action = headroom(disturbed, action_wins, ref, action_interval)
    action.update(regrasp_only_seeds=sorted(regrasp_only), realign_only_seeds=sorted(realign_only),
                  distinct_action_only_seeds=len(regrasp_only | realign_only))
    action["checks"]["four_disjoint_seed_groups_for_each_action"] = (
        len(regrasp_only) >= 4 and len(realign_only) >= 4 and len(regrasp_only | realign_only) >= 8
    )
    for track in (timing, action):
        track["decision"] = ("BLOCKED" if not comparator_stable else
                             "GO" if all(common_checks.values()) and all(track["checks"].values()) else "NO-GO")
    return {"timing": timing, "action_selection": action, "common_checks": common_checks, "disturbed_cases": total,
            "reference_successes": ref, "alternate_successes": alternate, "alternate_gain": (alternate - ref) / total,
            "live_anchors": live, "exposure_by_family_layout": group_exposure,
            "reference_failures_with_anchor": exposed_failures,
            "reference_failures_with_anchor_and_passive_legal_action": with_legal_action,
            "clean": {"cases": len(clean), "eligible": eligible, "false_alerts": false_alerts, "wilson_upper_95": upper,
                      "unprotected_successes": clean_unprotected, "reference_successes": clean_reference},
            "repeats_verified": repeats_verified,
            "arm_success_counts": {arm: sum(c["successes"][arm] for c in disturbed) for arm in DISTURBED_ARMS},
            "by_family_dose_layout": group_report(disturbed)}
