"""Open in place on either registered regrasp guard rejection."""

import hashlib
import json
from pathlib import Path
import sys

import numpy as np

P1 = Path(__file__).resolve().parents[2] / "p1" / "recovery-opportunity-v1a-workspace-guard"
sys.path.insert(0, str(P1))
from workspace_guard import GuardedRegraspExecutor, OPEN_IN_PLACE, SOURCE_SHA256 as P1_SOURCES, WORKSPACE_REJECTION

UNSAFE_DESCENT = "unsafe_descent_geometry"
REASONS = frozenset((WORKSPACE_REJECTION, UNSAFE_DESCENT))
SOURCE_SHA256 = {**P1_SOURCES, "unsafe_descent_guard": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
IMPLEMENTATION_IDENTITY = hashlib.sha256(
    json.dumps(SOURCE_SHA256, sort_keys=True, separators=(",", ":")).encode()
).hexdigest()


class UnsafeDescentRegraspExecutor(GuardedRegraspExecutor):
    implementation_identity = IMPLEMENTATION_IDENTITY

    def reset(self):
        super().reset()
        self.proposed_guard_action = None

    def command(self, observation, base_action, step):
        self.proposed_guard_action = None
        command = super().command(observation, base_action, step)
        active = self.active
        if active is not None and active["name"] == "regrasp":
            reason = active.get("guard_failure")
            if reason == UNSAFE_DESCENT:
                self.proposed_guard_action = command.tolist()
                return np.asarray(OPEN_IN_PLACE, dtype=command.dtype)
            if reason == WORKSPACE_REJECTION:
                self.proposed_guard_action = self.frozen_workspace_command
        return command

    def validate_snapshot(self, state):
        if state.get("implementation_identity") != self.implementation_identity:
            raise ValueError("Recovery snapshot implementation differs")
        if state.get("identity") != self.identity:
            raise ValueError("Recovery snapshot configuration differs")

    def set_state(self, state):
        self.validate_snapshot(state)
        super().set_state(state)
        self.proposed_guard_action = None
