"""Frozen harder-benchmark treatments, using the V1 simulator and event labels."""

from copy import deepcopy
import math

import numpy as np

from failguard.disturbances import DisturbanceConfig, DisturbanceExperiment, apply_logged_force
from failguard.evaluation_runtime import phase_eligible
from failguard.phases import geometry


TREATMENTS = {
    "source_impulse": ("outward_workspace_displacement", "v1_high_impulse_multiplier", (1., 1.25, 1.5)),
    "grasp_disruption": ("transport_grasp_disruption", "controls", (1, 2, 3)),
}
OPEN = (0., 0., 0., 1.)


class HarderDisturbance(DisturbanceExperiment):
    def __init__(self, config, case):
        super().__init__(config)
        self.spec = {k: case[k] for k in ("id", "seed", "family", "severity", "treatment", "dose", "dose_unit")}
        treatment, unit, allowed = TREATMENTS[config.family]
        index = ("low", "medium", "high").index(config.severity)
        if (case["seed"] != config.seed or case["family"] != config.family or case["severity"] != config.severity
                or (case["treatment"], case["dose_unit"], case["dose"]) != (treatment, unit, allowed[index])):
            raise ValueError("Harder disturbance case differs from the registered dose")
        self.first_lift_step = None

    def reset(self, observation):
        self.__init__(self.config, self.spec)
        self.phases.update(observation, 0)

    def get_state(self):
        return {**super().get_state(), "harder_spec": deepcopy(self.spec), "first_lift_step": self.first_lift_step}

    def set_state(self, state):
        state = dict(state)
        if state.pop("harder_spec", None) != self.spec:
            raise ValueError("Harder disturbance snapshot belongs to another case or dose")
        mark = state.pop("first_lift_step")
        super().set_state(state)
        self.first_lift_step = mark

    def summary(self):
        return {**super().summary(), "harder_treatment": deepcopy(self.spec), "first_causal_lift_step": self.first_lift_step}

    def transport_eligible(self, g, step):
        stable = self.phases.holding_frames >= 2
        if self.first_lift_step is None and stable and g["source"][2] > .05:
            self.first_lift_step = step
        gap = math.dist(g["source"][:2], g["target"][:2])
        return (self.first_lift_step is not None and step - self.first_lift_step >= 8
                and stable and g["source"][2] >= .055 and .045 < gap <= .20)

    def source_event_fields(self, env, source_y):
        base = env.unwrapped
        mass = float(base.cubeA._bodies[0].mass)
        dt = 1 / base.sim_freq
        reference_slide = self.config.slide_distances[2]
        delta_v = math.sqrt(2 * .5 * 9.81 * reference_slide) + .5 * 9.81 * dt
        if source_y == 0:
            sign = 1 if self.config.seed % 2 == 0 else -1
        else:
            sign = 1 if source_y > 0 else -1
        impulse_y = sign * mass * delta_v * self.spec["dose"]
        return {"force_newtons": [0., impulse_y / dt, 0.], "impulse_newton_seconds": [0., impulse_y, 0.],
                "reference_nominal_slide_metres": reference_slide, "mass_kg": mass,
                "force_physics_steps": 1, "physics_dt": dt}

    def before_step(self, env, observation, action, step):
        g = geometry(observation)
        family = self.config.family
        emitted = []
        if self.onset is None:
            eligible = (phase_eligible(self, observation) if family == "source_impulse"
                        else self.transport_eligible(g, step))
            if eligible:
                self.onset = step
                self.start_position = g["source"].copy()
                event = {"type": family, "step_index": step, "observation_frame": step,
                         "phase": self.phases.phase, "severity": self.config.severity,
                         "source_position": g["source"].tolist(), "treatment": self.spec["treatment"],
                         "dose": self.spec["dose"], "dose_unit": self.spec["dose_unit"]}
                if family == "source_impulse":
                    event.update(self.source_event_fields(env, g["source"][1]))
                    apply_logged_force(env, event)
                else:
                    event.update(duration_steps=self.spec["dose"], override_action=list(OPEN),
                                 first_causal_lift_step=self.first_lift_step)
                emitted.append(event)
                self.events.append(event)
        executed = np.asarray(action).copy()
        if family == "grasp_disruption" and self.onset is not None and 0 <= step - self.onset < self.spec["dose"]:
            executed[:] = OPEN
            emitted.append({"type": "control_override", "step_index": step,
                            "base_action": np.asarray(action).tolist(), "executed_action": executed.tolist()})
        return executed, emitted


def experiment_for(case):
    config = DisturbanceConfig(family=case["family"], severity="low" if case["severity"] == "none" else case["severity"],
                               seed=case["seed"])
    if case["family"] == "none":
        if case["severity"] != "none" or case["treatment"] != "none" or case["dose"] is not None:
            raise ValueError("Clean case contains a disturbance")
        return DisturbanceExperiment(config)
    return HarderDisturbance(config, case)
