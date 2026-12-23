"""A single observation-gated grounded regrasp around the unchanged LQ1 controller."""

import numpy as np

from controller import Decision, GuardStop, TaskController, capped, in_workspace, norm


def base_guard(obs, anchor, limits):
    if not all(in_workspace(point) for point in (obs.tcp, obs.source, obs.target)):
        raise GuardStop("measured_workspace")
    if min(np.minimum(obs.q-limits[:,0], limits[:,1]-obs.q)) < .015:
        raise GuardStop("measured_joint_margin")
    if norm(obs.target-anchor) > .003:
        raise GuardStop("target_displaced_3mm")


def motion(stage, obs, goal, limit, open_jaws=True):
    delta = capped(goal-obs.tcp, limit)
    requested = obs.tcp+delta
    if not in_workspace(requested):
        raise GuardStop("requested_workspace")
    return Decision(stage,np.r_[delta/.1, 1. if open_jaws else -1.].astype(np.float32),
                    goal, requested, norm(goal-obs.tcp), False, "hover")


class Lane:
    def __init__(self, initial, limits, recovery_enabled):
        self.task = TaskController(initial, limits)
        self.anchor, self.limits = initial.target.copy(), limits
        self.enabled = recovery_enabled
        self.event = None
        self.active = None
        self.events = [{"frame":0,"stage":"approach","reason":"reset"}]
        self.previous = initial.source.copy()
        self.settled = 0

    def eligibility(self, obs):
        if self.task.stage not in {"transport","alignment"} or self.event:
            return None
        offset_error = norm(obs.tcp-obs.source-self.task.offset)
        hold_rejected = not .025 <= obs.width <= .065 or offset_error > .014
        drop = obs.source[2] < .085 or obs.tcp[2]-obs.source[2] >= .020
        if hold_rejected and drop:
            return {"offset_error_m":offset_error,"jaw_width_m":obs.width,
                    "source_z_m":float(obs.source[2]),"source_below_tcp_m":float(obs.tcp[2]-obs.source[2])}
        return None

    def record(self, step, stage, reason):
        if self.events[-1]["stage"] != stage:
            self.events.append({"frame":step,"stage":stage,"reason":reason})

    def command(self, obs, step):
        base_guard(obs,self.anchor,self.limits)
        eligibility = self.eligibility(obs) if self.active is None else None
        speed = norm(obs.source-self.previous)
        self.previous = obs.source.copy()
        if self.enabled and eligibility:
            self.active = "settle"
            self.event = {"start":step,"trigger":"lost_hold_and_source_drop","geometry":eligibility}
        if self.active and step-self.event["start"] >= 64:
            raise GuardStop("regrasp_total_timeout")
        if self.active == "settle":
            self.record(step,"recovery_settle","withdraw_and_wait_for_grounded_cube")
            if step-self.event["start"] >= 20:
                raise GuardStop("regrasp_grounded_window_timeout")
            grounded = .016 <= obs.source[2] <= .026 and speed < .001
            clear = (abs(obs.source[0]) <= .12 and abs(obs.source[1]) <= .20
                     and norm((obs.source-obs.target)[:2]) >= .065)
            self.settled = self.settled+1 if grounded and clear and obs.upright >= .978 else 0
            if self.settled < 3 or obs.tcp[2] < .133:
                return motion("recovery_settle",obs,np.r_[obs.tcp[:2],max(.145,obs.tcp[2])],.012),eligibility
            self.active = "regrasp"
            self.event["reapproach"] = step
            self.task = TaskController(obs,self.limits)
            self.task.entered = step
            self.task.last_progress = step
        decision = self.task.command(obs,step)
        if self.active == "regrasp" and decision.stage == "transport":
            self.event["resumed_transport"] = step
            self.event["completed"] = True
            self.active = None
        if self.active == "regrasp":
            decision.stage = "recovery_" + decision.stage
        self.record(step,decision.stage,self.task.transitions[-1]["reason"])
        return decision,eligibility

    def after(self, obs):
        base_guard(obs,self.anchor,self.limits)
        if self.active != "settle":
            try:
                self.task.check_geometry(obs)
            except GuardStop as stop:
                can_regrasp = self.enabled and self.eligibility(obs)
                if not can_regrasp or str(stop) not in {"geometric_hold_lost","source_tilt_12deg"}:
                    raise
