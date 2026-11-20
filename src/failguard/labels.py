"""Retrospective event targets with explicit right-censoring and onset boundaries."""

import numpy as np


PHYSICAL_EVENTS = ("grasp_failure", "object_drop", "placement_failure")
REASONS = {"valid": 0, "incomplete_future": 1, "at_or_after_onset": 2,
           "unconfirmed_candidate": 3}


def future_labels(steps, events, pending, horizon=15, event_types=PHYSICAL_EVENTS):
    """Label decision t by first onset in (t, t+H], using complete windows.

    Times at/after the first target event are excluded from prediction. Pending
    onsets also censor windows: absence of confirmation is not a negative label.
    All windows extending beyond the recorded episode are excluded, including
    windows that contain a confirmed positive but do not span all H controls.
    """
    if type(steps) is not int or not 1 <= steps <= 200:
        raise ValueError("Episode length must be an integer in [1, 200]")
    if type(horizon) is not int or horizon < 1:
        raise ValueError("Horizon must be a positive integer")
    onsets = []
    for event in events:
        onset, confirmation = event["onset_frame"], event["confirmation_frame"]
        if type(onset) is not int or type(confirmation) is not int or not 1 <= onset <= confirmation <= steps:
            raise ValueError("Event onset/confirmation lies outside the recorded episode")
        if event["type"] in event_types:
            onsets.append(onset)
    first = min(onsets, default=steps + 1)
    candidates = []
    for kind, onset in pending.items():
        if type(onset) is not int or not 1 <= onset <= steps:
            raise ValueError("Pending event onset lies outside the episode")
        if kind in event_types:
            candidates.append(onset)
    times = np.arange(steps)
    reason = np.zeros(steps, dtype=np.uint8)
    labels = ((times < first) & (first <= times + horizon)).astype(np.int8)
    reason[times + horizon > steps] = REASONS["incomplete_future"]
    for onset in candidates:
        # Includes times already after a possible but unconfirmed failure.
        reason[times + horizon >= onset] = REASONS["unconfirmed_candidate"]
    reason[times >= first] = REASONS["at_or_after_onset"]
    labels[reason != REASONS["valid"]] = -1
    return {"values": labels, "valid": reason == REASONS["valid"], "censor_reason": reason,
            "first_onset_frame": first if onsets else None}


def history_indices(steps, valid, history_steps=10):
    """Return per-episode history indices; there is no cross-episode padding."""
    if type(history_steps) is not int or history_steps < 1 or len(valid) != steps:
        raise ValueError("Invalid history size or mask")
    ends = np.flatnonzero(np.asarray(valid) & (np.arange(steps) >= history_steps - 1))
    return ends[:, None] - np.arange(history_steps - 1, -1, -1)[None, :]
