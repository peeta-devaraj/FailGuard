"""P1-only actuator response for the frozen regrasp workspace guard."""

import hashlib
import json
from pathlib import Path

import numpy as np

from failguard import recovery


OPEN_IN_PLACE = (0.0, 0.0, 0.0, 1.0)
WORKSPACE_REJECTION = "target_outside_workspace"


def source_digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


SOURCE_SHA256 = {
    "p1_workspace_guard": source_digest(__file__),
    "frozen_recovery": source_digest(recovery.__file__),
}
IMPLEMENTATION_IDENTITY = hashlib.sha256(
    json.dumps(SOURCE_SHA256, sort_keys=True, separators=(",", ":")).encode()
).hexdigest()


class GuardedRegraspExecutor(recovery.RecoveryExecutor):
    implementation_identity = IMPLEMENTATION_IDENTITY

    def reset(self):
        super().reset()
        self.frozen_workspace_command = None

    def command(self, observation, base_action, step):
        self.frozen_workspace_command = None
        command = super().command(observation, base_action, step)
        active = self.active
        if (active is not None and active["name"] == "regrasp"
                and active.get("guard_failure") == WORKSPACE_REJECTION):
            self.frozen_workspace_command = command.tolist()
            return np.asarray(OPEN_IN_PLACE, dtype=command.dtype)
        return command

    def get_state(self):
        return {**super().get_state(), "implementation_identity": self.implementation_identity}

    def set_state(self, state):
        if state.get("implementation_identity") != self.implementation_identity:
            raise ValueError("Recovery snapshot implementation differs")
        super().set_state(state)
        self.frozen_workspace_command = None
