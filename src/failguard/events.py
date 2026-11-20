"""Evaluator-only event annotations; onset and confirmation use post-action frames."""

from copy import deepcopy

import numpy as np

from .phases import geometry


def flag(info, key):
    value = np.asarray(info.get(key, False)).reshape(-1)
    if value.size != 1:
        raise ValueError("Event evaluation requires exactly one environment")
    return bool(value[0])


class FailureEvents:
    def __init__(self):
        self.events = []
        self.seen = set()
        self.grasp_streak = 0
        self.was_held = False
        self.loss_onset = None
        self.floor_streak = 0
        self.attempt = None
        self.release = None
        self.history = []
        self.stalling = False

    def emit(self, kind, onset, confirmation, evidence):
        # One annotation per physical failure type per episode in protocol v1.
        if kind in self.seen:
            return None
        event = {"type": kind, "onset_frame": onset,
                 "confirmation_frame": confirmation, "evidence": evidence}
        self.events.append(event)
        self.seen.add(kind)
        return event

    def update(self, observation, base_action, info, frame, truncated=False):
        g = geometry(observation)
        new = []
        success = flag(info, "success")
        grasped = flag(info, "is_cubeA_grasped")
        self.grasp_streak = self.grasp_streak + 1 if grasped else 0
        stable_grasp = self.grasp_streak >= 2
        near = np.linalg.norm(g["tcp"] - g["source"]) < .065
        intended_release = (float(base_action[-1]) > 0 and self.was_held
                            and np.linalg.norm((g["source"] - g["target"])[:2]) < .045
                            and abs(g["source"][2] - g["target"][2] - .04) < .035)
        if float(base_action[-1]) < -.5 and near and self.attempt is None and not self.was_held:
            self.attempt = frame
        if stable_grasp:
            self.was_held = True
            self.loss_onset = None
            self.floor_streak = 0
            self.attempt = None
        if self.was_held and not grasped and not intended_release and self.release is None:
            if self.loss_onset is None:
                self.loss_onset = frame
            self.floor_streak = self.floor_streak + 1 if g["source"][2] <= .028 else 0
            if self.floor_streak >= 2:
                new.append(self.emit("object_drop", self.loss_onset, frame,
                                     {"source_height": float(g["source"][2]), "floor_frames": 2}))
        if self.attempt is not None and not self.was_held and frame - self.attempt >= 15:
            new.append(self.emit("grasp_failure", self.attempt, frame,
                                 {"unconfirmed_grasp_steps": frame - self.attempt}))
        if intended_release and self.release is None:
            self.release = frame
        if self.release is not None and frame - self.release >= 15 and not success:
            new.append(self.emit("placement_failure", self.release, frame,
                                 {"unsuccessful_steps_after_release": frame - self.release}))
        self.history.append((frame, g["tcp"].copy(), g["source"].copy()))
        self.history = self.history[-21:]
        if len(self.history) == 21 and not success:
            tcp = np.stack([v[1] for v in self.history])
            source = np.stack([v[2] for v in self.history])
            # Extent over the whole window, not endpoints of a possible oscillation.
            stalled = np.linalg.norm(np.ptp(tcp, axis=0)) < .01 and np.linalg.norm(np.ptp(source, axis=0)) < .005
            if stalled and not self.stalling:
                new.append(self.emit("stalled_execution", frame, frame,
                                     {"window_start_frame": self.history[0][0], "window_steps": 20}))
            self.stalling = stalled
        if truncated and not success:
            new.append(self.emit("timeout", frame, frame, {"episode_limit": 200}))
        if success:
            self.attempt = self.release = self.loss_onset = None
        return [event for event in new if event is not None]

    def pending(self):
        """Unconfirmed events are censored, never silently counted as negatives."""
        return {name: onset for name, onset in (("grasp_failure", self.attempt),
                                               ("object_drop", self.loss_onset),
                                               ("placement_failure", self.release))
                if onset is not None and name not in self.seen}

    def get_state(self):
        return deepcopy(self.__dict__)

    def set_state(self, state):
        self.__dict__ = deepcopy(state)
