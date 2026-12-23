"""Observation-only nominal StackCube controller for the LQ1 pilot."""

from dataclasses import dataclass

import numpy as np


WORKSPACE_LOW = np.array([-.30, -.30, .013])
WORKSPACE_HIGH = np.array([.30, .30, .30])
DEADLINES = {
    "approach": 52, "grasp": 18, "lift": 25, "transport": 44,
    "alignment": 16, "descent": 62, "release": 10, "verification": 16,
}
MOTION_STAGES = {"approach", "lift", "transport", "alignment", "descent"}
HELD_STAGES = {"lift", "transport", "alignment", "descent"}
TRANSLATION_SCALE = .1


def norm(vector):
    return float(np.linalg.norm(vector))


def capped(vector, limit):
    return vector * min(1., limit / max(norm(vector), 1e-12))


def in_workspace(point):
    return bool(np.all(point >= WORKSPACE_LOW) and np.all(point <= WORKSPACE_HIGH))


@dataclass
class Observation:
    q: np.ndarray
    tcp: np.ndarray
    source: np.ndarray
    target: np.ndarray
    upright: float
    width: float

    @classmethod
    def read(cls, observation):
        value = np.asarray(observation, dtype=np.float64).reshape(-1)
        if value.size != 48 or not np.isfinite(value).all():
            raise ValueError("Expected one finite 48-value StackCube observation")
        cube_q = value[28:32]
        if abs(norm(cube_q) - 1.) > .01:
            raise ValueError("Source cube orientation is not a unit quaternion")
        return cls(value[:7], value[18:21], value[25:28], value[32:35],
                   float(1 - 2 * np.dot(cube_q[1:3], cube_q[1:3])), float(sum(value[7:9])))


@dataclass
class Decision:
    stage: str
    action: np.ndarray
    waypoint: np.ndarray
    requested_tcp: np.ndarray
    progress: float
    stalled: bool
    approach_leg: str


class GuardStop(Exception):
    """The pilot records a terminal guard and stops sending commands."""


class TaskController:
    def __init__(self, initial, joint_limits):
        self.stage = "approach"
        self.approach_leg = "hover"
        self.entered = 0
        self.transitions = [{"frame": 0, "stage": self.stage, "reason": "reset"}]
        self.target_anchor = initial.target.copy()
        self.previous_source = initial.source.copy()
        self.joint_limits = joint_limits
        self.offset = None
        self.column = None
        self.release_tcp = None
        self.stable = 0
        self.best = float("inf")
        self.last_progress = 0

    def transition(self, stage, step, reason):
        self.stage, self.entered, self.stable = stage, step, 0
        self.reset_progress(step)
        self.transitions.append({"frame": step, "stage": stage, "reason": reason})

    def reset_progress(self, step):
        self.best, self.last_progress = float("inf"), step

    def stable_for(self, condition, frames):
        self.stable = self.stable + 1 if condition else 0
        return self.stable >= frames

    def check_geometry(self, obs):
        if not all(in_workspace(p) for p in (obs.tcp, obs.source, obs.target)):
            raise GuardStop("measured_workspace")
        margin = np.minimum(obs.q - self.joint_limits[:, 0], self.joint_limits[:, 1] - obs.q)
        if min(margin) < .015:
            raise GuardStop("measured_joint_margin")
        if norm(obs.target - self.target_anchor) > .003:
            raise GuardStop("target_displaced_3mm")
        if self.stage not in {"release", "verification"} and obs.upright < .978:
            raise GuardStop("source_tilt_12deg")
        if self.stage in HELD_STAGES:
            offset_error = norm(obs.tcp - obs.source - self.offset)
            if not .025 <= obs.width <= .065 or offset_error > .014:
                raise GuardStop("geometric_hold_lost")
        if self.stage == "descent":
            if norm(obs.tcp[:2] - self.column) > .003:
                raise GuardStop("tcp_descent_column_3mm")
            if norm((obs.source - obs.target)[:2]) > .008:
                raise GuardStop("source_descent_alignment_8mm")

    def command(self, obs, step):
        self.check_geometry(obs)
        source, target, tcp = obs.source, obs.target, obs.tcp
        source_error = source - tcp
        gap = norm((target - source)[:2])
        source_speed = norm(source - self.previous_source)
        self.previous_source = source.copy()
        hover = source + [0., 0., .058]
        close = source + [0., 0., .0015]
        height = max(.112, float(target[2]) + .092)
        seat_height = float(target[2]) + .041

        if self.stage == "approach":
            if self.approach_leg == "lower" and (source_speed > .002 or norm(source_error[:2]) > .012):
                self.approach_leg, self.stable = "hover", 0
                self.reset_progress(step)
            if self.approach_leg == "hover":
                if self.stable_for(norm(hover - tcp) < .004 and source_speed < .001, 4):
                    self.approach_leg, self.stable = "lower", 0
                    self.reset_progress(step)
            elif self.stable_for(norm(close - tcp) < .0035 and source_speed < .001, 2):
                self.transition("grasp", step, "open_jaws_at_settled_source")
        elif self.stage == "grasp":
            if norm(source_error) > .013:
                raise GuardStop("source_moved_during_grasp")
            if self.stable_for(.029 <= obs.width <= .063 and norm(source_error) < .010, 3):
                self.offset = tcp - source
                self.transition("lift", step, "jaw_width_and_pose_consistent_with_hold")
        elif self.stage == "lift":
            if abs(height - source[2]) < .006:
                self.transition("transport", step, "source_followed_tcp_to_clearance")
        elif self.stage == "transport":
            if gap < .018 and abs(height - source[2]) < .009:
                self.transition("alignment", step, "entered_target_neighborhood")
        elif self.stage == "alignment":
            if self.stable_for(gap < .0016 and abs(height - source[2]) < .004, 3):
                self.column = target[:2] + (tcp - source)[:2]
                self.transition("descent", step, "aligned_and_settled_over_target")
        elif self.stage == "descent":
            clearance = float(source[2] - seat_height)
            if self.stable_for(gap < .0025 and -.0015 <= clearance <= .0025 and source_speed < .0012, 2):
                self.release_tcp = tcp.copy()
                self.transition("release", step, "source_centered_at_stack_height_and_quiet")
        elif self.stage == "release":
            if obs.width > .058:
                self.transition("verification", step, "jaw_opening_observed")

        if step - self.entered >= DEADLINES[self.stage]:
            raise GuardStop(self.stage + "_timeout")

        if self.stage == "approach":
            waypoint = hover if self.approach_leg == "hover" else close
            delta = capped(1.5 * (waypoint - tcp), .034 if self.approach_leg == "hover" else .013)
        elif self.stage == "grasp":
            waypoint, delta = close, capped(close - tcp, .003)
        elif self.stage == "lift":
            waypoint = np.r_[tcp[:2], height + self.offset[2]]
            delta = capped(1.5 * (waypoint - tcp), .024)
        elif self.stage in {"transport", "alignment"}:
            waypoint = tcp + np.r_[target[:2] - source[:2], height - source[2]]
            travel = waypoint - tcp
            if self.stage == "transport" and source[2] < height - .010:
                travel[:2] = 0.
            delta = capped(1.65 * travel, .043 if self.stage == "transport" else .012)
        elif self.stage == "descent":
            waypoint = np.r_[self.column, tcp[2] + seat_height - source[2]]
            xy = 1.2 * (target[:2] - source[:2]) + .7 * (self.column - tcp[:2])
            vertical = np.clip(1.25 * (seat_height - source[2]), -.008, .002)
            if gap > .0035 or norm(tcp[:2] - self.column) > .0022:
                vertical = max(0., vertical)
            delta = np.r_[capped(xy, .003), vertical]
        else:
            waypoint = self.release_tcp + [0., 0., .018 if self.stage == "verification" else 0.]
            delta = capped(waypoint - tcp, .010)

        progress = norm(waypoint - tcp)
        if progress < self.best - .00075:
            self.best, self.last_progress = progress, step
        stalled = self.stage in MOTION_STAGES and progress > .004 and step - self.last_progress >= 9
        if stalled and step - self.last_progress >= 14:
            raise GuardStop(self.stage + "_no_progress")
        goal = tcp + delta
        if not in_workspace(goal):
            raise GuardStop("requested_workspace")
        if goal[2] < .075 and norm(goal[:2] - target[:2]) < .057 and self.stage in {"approach", "grasp", "lift"}:
            raise GuardStop("target_clearance_during_source_pickup")
        grip = 1. if self.stage in {"approach", "release", "verification"} else -1.
        action = np.r_[delta / TRANSLATION_SCALE, grip].astype(np.float32)
        return Decision(self.stage, action, waypoint, goal, progress, stalled, self.approach_leg)
