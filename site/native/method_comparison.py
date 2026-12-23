"""Fresh, two-lane LQ4 comparison. Controller, treatment, and guard code are unchanged."""

from challenges import EXPERIMENTS
from guarded_regrasp import GuardedRegrasp
from lq1_runtime import save
from worker import method_run


def commands(run, count):
    return [record["action"] for record in run["records"][:count]]


def compare_methods(env, folder, point, condition):
    """Execute both lanes afresh and retain the complete result, including rejected evidence."""
    fault = condition == "jaw_fault"
    if condition not in ("clean", "jaw_fault"):
        raise ValueError("Use the clean protocol or the registered 50 ms jaw fault for both methods.")
    folder.mkdir()
    save(folder / "request.json", {
        "id": folder.name, "point_cm": point, "condition": condition,
        "mode": "methods", "same_fault": fault,
    })
    common = {"experiment": EXPERIMENTS.get(condition), "condition": condition}
    nominal = method_run(env, folder / "left", point, fault, "nominal", **common)
    recovery = method_run(
        env, folder / "right", point, fault, "recovery",
        recovery_factory=GuardedRegrasp, **common,
    )
    attempt = nominal["attempt"]
    boundary = attempt["frame"] if fault and attempt else None
    initial = nominal["initial"] == recovery["initial"]
    if fault:
        treatment = bool(
            attempt and attempt == recovery["attempt"] and attempt["eligible"]
            and attempt["applied_controls"] == 1 and attempt["duration_seconds"] == .05
            and attempt["executed_jaw"] == 1 and attempt["grasp_at_trigger"]
        )
        count = boundary + 1 if boundary is not None else 0
        prefix = bool(
            count and min(nominal["controls"], recovery["controls"]) >= count
            and nominal["frames"][:count + 1] == recovery["frames"][:count + 1]
            and commands(nominal, count) == commands(recovery, count)
        )
        clean_exact = None
    else:
        treatment = (
            attempt == recovery["attempt"] and not (attempt or {}).get("applied_controls")
            and not (attempt or {}).get("applied_substeps")
        )
        prefix = (
            nominal["controls"] == recovery["controls"]
            and nominal["frames"] == recovery["frames"]
            and commands(nominal, nominal["controls"]) == commands(recovery, recovery["controls"])
        )
        clean_exact = (
            prefix and nominal["terminal_reason"] == recovery["terminal_reason"]
            and nominal["first_success"] == recovery["first_success"]
            and nominal["stack_after_retreat"] == recovery["stack_after_retreat"]
            and recovery["event"] is None and recovery["recovery_controls"] == 0
        )
    valid = all((
        initial, treatment, prefix, fault or clean_exact,
        nominal["technical_valid"], recovery["technical_valid"],
    ))
    result = {
        "id": folder.name, "source_cm": point, "seed": 61023, "surface": "Original",
        "experiment": condition, "control_hz": 20, "comparison": "recovery_methods",
        "technical_valid": valid,
        "match": {
            "initial": initial, "treatment": treatment, "command_and_pose_prefix": prefix,
            "through_control": boundary, "clean_exact": clean_exact,
        },
        "runs": [{**nominal, "id": "left"}, {**recovery, "id": "right"}],
    }
    save(folder / "pair.json", result)
    return result
