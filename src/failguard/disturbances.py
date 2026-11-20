"""One-shot, bounded physical perturbations for the StackCube development pilot."""

from copy import deepcopy
from dataclasses import asdict, dataclass
import math

import numpy as np
import yaml

from .events import FailureEvents, flag
from .phases import PhaseTracker, geometry


@dataclass(frozen=True)
class DisturbanceConfig:
    family: str = "none"
    severity: str = "low"
    seed: int = 0
    # Nominal free-slide distances; measured displacement is always logged separately.
    slide_distances: tuple = (.01, .02, .03)
    disruption_steps: tuple = (1, 2, 3)
    protocol: str = "stackcube-disturbances-v1"

    def __post_init__(self):
        object.__setattr__(self, "slide_distances", tuple(self.slide_distances))
        object.__setattr__(self, "disruption_steps", tuple(self.disruption_steps))
        if self.family not in ("none", "source_impulse", "grasp_disruption"):
            raise ValueError("Unknown disturbance family")
        if self.severity not in ("low", "medium", "high"):
            raise ValueError("Unknown disturbance severity")
        if type(self.seed) is not int or not 0 <= self.seed < 2**32:
            raise ValueError("Invalid disturbance seed")
        if len(self.slide_distances) != 3 or any(type(v) not in (int, float) or not math.isfinite(v) or not 0 < v <= .08 for v in self.slide_distances):
            raise ValueError("Three finite nominal slide distances in (0, .08] required")
        if len(self.disruption_steps) != 3 or any(type(v) is not int or not 1 <= v <= 8 for v in self.disruption_steps):
            raise ValueError("Three disruption durations in [1, 8] required")
        if any(a >= b for a, b in zip(self.slide_distances, self.slide_distances[1:])) or any(a >= b for a, b in zip(self.disruption_steps, self.disruption_steps[1:])):
            raise ValueError("Severity settings must strictly increase")

    @classmethod
    def load(cls, path):
        with open(path, encoding="utf-8") as stream:
            value = yaml.safe_load(stream)
        if not isinstance(value, dict):
            raise ValueError("Disturbance configuration must be a YAML mapping")
        return cls(**value)

    def to_dict(self):
        return asdict(self)


def apply_logged_force(env, event):
    if event.get("type") == "source_impulse":
        env.unwrapped.cubeA.apply_force(np.asarray(event["force_newtons"], dtype=np.float32))


class DisturbanceExperiment:
    def __init__(self, config):
        self.config = config
        self.phases = PhaseTracker()
        self.labels = FailureEvents()
        self.rng = np.random.default_rng(config.seed)
        self.onset = None
        self.events = []
        self.start_position = None
        self.measurement = None
        self.workspace_violations = []

    def reset(self, observation):
        self.__init__(self.config)
        self.phases.update(observation, 0)

    def before_step(self, env, observation, action, step):
        g = geometry(observation)
        emitted = []
        family = self.config.family
        level = ("low", "medium", "high").index(self.config.severity)
        if self.onset is None and family != "none":
            pregrasp = (not self.phases.ever_held and g["source"][2] <= .03
                        and .035 < g["tcp"][2] and g["width"] > .065
                        and np.linalg.norm(g["tcp"] - g["source"]) < .07)
            lifting = (self.phases.holding_frames >= 2 and g["source"][2] > .05
                       and self.phases.phase == "lift")
            if (family == "source_impulse" and pregrasp) or (family == "grasp_disruption" and lifting):
                self.onset = step
                self.start_position = g["source"].copy()
                event = {"type": family, "step_index": step, "observation_frame": step,
                         "phase": self.phases.phase, "severity": self.config.severity,
                         "source_position": g["source"].tolist()}
                if family == "source_impulse":
                    # Tangential kick limits change in radius from the robot base.
                    radial = g["source"][:2] - np.array([-.615, 0.])
                    direction = np.array([-radial[1], radial[0]]) / np.linalg.norm(radial)
                    toward = np.dot(direction, (g["source"] - g["target"])[:2])
                    sign = np.sign(toward) if abs(toward) > 1e-8 else self.rng.choice([-1, 1])
                    direction *= sign
                    distance = self.config.slide_distances[level]
                    mass = float(env.unwrapped.cubeA._bodies[0].mass)
                    dt = 1 / env.unwrapped.sim_freq
                    delta_v = math.sqrt(2 * .5 * 9.81 * distance) + .5 * 9.81 * dt
                    force = np.r_[direction * mass * delta_v / dt, 0.]
                    event.update(force_newtons=force.tolist(), nominal_slide_metres=distance,
                                 mass_kg=mass, force_physics_steps=1, physics_dt=dt,
                                 impulse_newton_seconds=(force * dt).tolist())
                    apply_logged_force(env, event)
                else:
                    event.update(duration_steps=self.config.disruption_steps[level],
                                 override_action=[0., 0., 0., 1.])
                emitted.append(event)
                self.events.append(event)
        executed = np.asarray(action).copy()
        if family == "grasp_disruption" and self.onset is not None and 0 <= step - self.onset < self.config.disruption_steps[level]:
            executed[:] = [0., 0., 0., 1.]
            emitted.append({"type": "control_override", "step_index": step,
                            "base_action": np.asarray(action).tolist(), "executed_action": executed.tolist()})
        return executed, emitted

    def after_step(self, observation, base_action, info, step, truncated=False):
        frame = step + 1
        self.phases.update(observation, frame, base_action)
        g = geometry(observation)
        if self.onset is not None and self.measurement is None and frame >= self.onset + 5:
            delta = g["source"] - self.start_position
            self.measurement = {"frame": frame, "delta_metres": delta.tolist(),
                                "horizontal_metres": float(np.linalg.norm(delta[:2])),
                                "window_control_steps": 5,
                                "grasp_contact_at_measurement": flag(info, "is_cubeA_grasped")}
        if abs(g["source"][0]) > .35 or abs(g["source"][1]) > .4 or g["source"][2] < 0:
            self.workspace_violations.append(frame)
        return self.labels.update(observation, base_action, info, frame, truncated)

    def summary(self):
        return {"config": self.config.to_dict(), "trigger_reached": self.onset is not None,
                "onset_step": self.onset, "disturbances": self.events,
                "measured_motion": self.measurement,
                "workspace_violation_frames": self.workspace_violations,
                "phase_transitions": self.phases.transitions, "failure_events": self.labels.events,
                "unconfirmed_at_end": self.labels.pending()}

    def get_state(self):
        return deepcopy({"config": self.config.to_dict(), "phases": self.phases.get_state(),
                         "labels": self.labels.get_state(), "rng": self.rng.bit_generator.state,
                         **{key: getattr(self, key) for key in ("onset", "events", "start_position", "measurement", "workspace_violations")}})

    def set_state(self, state):
        state = deepcopy(state)
        if DisturbanceConfig(**state.pop("config")).to_dict() != self.config.to_dict():
            raise ValueError("Disturbance snapshot configuration differs")
        self.phases.set_state(state.pop("phases"))
        self.labels.set_state(state.pop("labels"))
        self.rng.bit_generator.state = state.pop("rng")
        self.__dict__.update(state)
