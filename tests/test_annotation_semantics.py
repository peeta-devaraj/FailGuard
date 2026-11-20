import pytest

from failguard.annotation_semantics import event_semantics, placement_deadline_sensitivity


def rows(flags):
    return [{"step_index": index, "evaluator_info": {"is_cubeA_grasped": [value]}}
            for index, value in enumerate(flags)]


def test_attempt_and_confirmation_are_not_conflated():
    result = event_semantics({"type": "grasp_failure", "onset_frame": 2, "confirmation_frame": 17}, rows([False]*20))
    assert result["attempt_start_frame"] == 2 and result["criterion_met_frame"] == 17
    assert result["first_grasp_loss_frame"] is None


def test_blocked_release_is_explicit_even_when_cube_remains_held():
    result = event_semantics({"type": "placement_failure", "onset_frame": 2, "confirmation_frame": 17}, rows([True]*20))
    assert result["first_ungrasped_frame_after_attempt"] is None
    assert result["subtype"] == "release_not_achieved_by_deadline" and result["held_at_confirmation"]


def test_actual_release_is_stored_separately_from_release_command():
    result = event_semantics({"type": "placement_failure", "onset_frame": 2, "confirmation_frame": 17}, rows([True]*5+[False]*15))
    assert result["attempt_start_frame"] == 2 and result["first_ungrasped_frame_after_attempt"] == 6
    assert result["criterion_met_frame"] == 17 and not result["held_at_confirmation"]
    assert result["first_two_frame_release_start"] == 6 and result["first_two_frame_release_confirmation"] == 7


def test_single_contact_query_blip_is_not_a_confirmed_release():
    result = event_semantics({"type": "placement_failure", "onset_frame": 2, "confirmation_frame": 17}, rows([True]*5+[False]+[True]*14))
    assert result["first_ungrasped_frame_after_attempt"] == 6
    assert result["first_two_frame_release_start"] is None
    assert result["subtype"] == "release_not_achieved_by_deadline"


def test_drop_onset_is_loss_and_confirmation_can_be_later():
    result = event_semantics({"type": "object_drop", "onset_frame": 6, "confirmation_frame": 8}, rows([True]*5+[False]*15))
    assert result["first_grasp_loss_frame"] == 6 and result["criterion_met_frame"] == 8


def test_event_outside_available_frames_is_rejected():
    with pytest.raises(ValueError):
        event_semantics({"type": "object_drop", "onset_frame": 6, "confirmation_frame": 8}, rows([True]*5))


def test_late_success_is_a_deadline_sensitive_operational_label():
    trace = rows([True]*19)
    for row in trace:
        row["task_success"] = row["step_index"] == 18
    result = placement_deadline_sensitivity({"type": "placement_failure", "onset_frame": 2, "confirmation_frame": 17}, trace)
    assert result["15"]["status"] == "deadline_exceeded"
    assert result["20"]["status"] == "resolved_before_deadline"
    assert result["20"]["first_success_frame"] == 19
