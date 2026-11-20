"""Interpret frozen event timestamps without redefining the training labels."""

from .events import flag


def event_semantics(event, rows):
    onset, confirmation = event["onset_frame"], event["confirmation_frame"]
    if not 1 <= onset <= confirmation <= len(rows):
        raise ValueError("Event does not fit the recorded transition sequence")
    kind = event["type"]
    result = {"semantics_version": 1, "type": kind,
              "retrospective_onset_frame": onset, "criterion_met_frame": confirmation,
              "attempt_start_frame": onset if kind in ("grasp_failure", "placement_failure") else None,
              "first_grasp_loss_frame": onset if kind == "object_drop" else None,
              "lead_time_reference_rule": "Report attempt/onset and criterion-met lead times separately; criterion-met is the first time this event rule can be confirmed"}
    if kind == "placement_failure":
        interval = rows[onset-1:confirmation]
        released = next((row["step_index"]+1 for row in interval
                         if not flag(row["evaluator_info"], "is_cubeA_grasped")), None)
        stable_release = next((a["step_index"]+1 for a, b in zip(interval, interval[1:])
                               if not flag(a["evaluator_info"], "is_cubeA_grasped")
                               and not flag(b["evaluator_info"], "is_cubeA_grasped")), None)
        held = flag(rows[confirmation-1]["evaluator_info"], "is_cubeA_grasped")
        result.update(first_ungrasped_frame_after_attempt=released, held_at_confirmation=held,
                      first_two_frame_release_start=stable_release,
                      first_two_frame_release_confirmation=stable_release+1 if stable_release is not None else None,
                      subtype="release_not_achieved_by_deadline" if stable_release is None else "released_without_timely_task_success")
    if kind == "grasp_failure":
        result["subtype"] = "stable_grasp_not_achieved_by_deadline"
    return result


def placement_deadline_sensitivity(event, rows, deadlines=(10, 15, 20, 25)):
    """Development audit only; never silently replace the frozen v1 target."""
    if event["type"] != "placement_failure":
        raise ValueError("Placement sensitivity requires a placement event")
    onset = event["onset_frame"]
    result = {}
    for deadline in deadlines:
        end = onset + deadline
        success = next((row["step_index"]+1 for row in rows[onset-1:min(end, len(rows))]
                        if row["task_success"]), None)
        result[str(deadline)] = {"status": "resolved_before_deadline" if success is not None else
            "deadline_exceeded" if end <= len(rows) else "unconfirmed_at_episode_end",
            "first_success_frame": success}
    return result
