"""Causal StackCube phases from the declared 48-element state observation."""

from copy import deepcopy

import numpy as np


def geometry(observation):
    if hasattr(observation, "detach"):
        observation = observation.detach().cpu().numpy()
    value = np.asarray(observation).reshape(-1)
    if value.size != 48 or not np.isfinite(value).all():
        raise ValueError("Phase tracking requires finite StackCube state (48 values)")
    return {"width": float(value[7:9].sum()), "tcp": value[18:21].copy(),
            "source": value[25:28].copy(), "target": value[32:35].copy()}


class PhaseTracker:
    """Geometry proxy only; evaluator contact/success flags are never read."""

    def __init__(self):
        self.phase = "approach"
        self.frame = -1
        self.holding_frames = 0
        self.ever_held = False
        self.ever_lifted = False
        self.previous_source = None
        self.transitions = []

    def update(self, observation, frame, previous_action=None):
        if frame != self.frame + 1:
            raise ValueError("Phases must receive each observation exactly once")
        g = geometry(observation)
        distance = np.linalg.norm(g["tcp"] - g["source"])
        holding = g["width"] < .07 and distance < .045
        self.holding_frames = self.holding_frames + 1 if holding else 0
        self.ever_held |= self.holding_frames >= 2
        self.ever_lifted |= self.ever_held and g["source"][2] > .05
        on_target = (np.linalg.norm((g["source"] - g["target"])[:2]) < .03
                     and abs(g["source"][2] - g["target"][2] - .04) < .008)
        settled = (self.previous_source is not None and
                   np.linalg.norm(g["source"] - self.previous_source) < .0005)
        release_intent = (previous_action is not None and previous_action[-1] > 0
                          and self.ever_lifted and on_target)
        # StackCube can terminate when fingers have cleared the 4 cm cube;
        # waiting for the full 8 cm opening would miss legitimate completion.
        if self.phase in ("release", "complete") and on_target and g["width"] > .041 and settled:
            phase = "complete"
        elif release_intent or (self.ever_lifted and g["width"] > .07):
            phase = "release"
        elif self.ever_lifted and np.linalg.norm((g["source"] - g["target"])[:2]) < .045:
            phase = "alignment"
        elif self.ever_held and g["source"][2] > .03:
            phase = "lift"
        elif distance < .065:
            phase = "grasp"
        else:
            phase = "approach"
        if phase != self.phase or frame == 0:
            self.transitions.append({"frame": frame, "phase": phase})
        self.phase, self.frame = phase, frame
        self.previous_source = g["source"]
        return phase

    def get_state(self):
        return deepcopy(self.__dict__)

    def set_state(self, state):
        self.__dict__ = deepcopy(state)
