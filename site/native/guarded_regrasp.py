"""Experimental pre-terminal handoff for a measured slip during transport."""

import numpy as np

from controller import GuardStop, TaskController, norm
from recovery import Lane, base_guard, motion
from workspace import Screen
from lq1_runtime import tensor


class GuardedRegrasp(Lane):
    def __init__(self, initial, limits, base):
        super().__init__(initial, limits, False)
        self.screen = Screen(base)
        self.previous_z = float(initial.source[2])
        self.previous_source = initial.source.copy()
        self.last_native_loss = -10
        self.clearance = None

    def inside_pickup_area(self, source, target):
        return (abs(source[0]) <= .16 and abs(source[1]) <= .23
                and norm((source-target)[:2]) >= .065)

    def path_preflight(self, obs, waypoints):
        q = self.screen.robot.get_qpos().clone()
        previous = obs.tcp
        for point in waypoints:
            steps = max(1, int(np.ceil(norm(point-previous)/.015)))
            for sample in np.linspace(previous,point,steps+1)[1:]:
                next_q,reason,margin = self.screen.solve(sample,q)
                if next_q is None or np.abs(tensor(next_q) - tensor(q)).max() > .42:
                    return False
                q = next_q
            previous = point
        return True

    def after_sample(self, obs, frame, native):
        base_guard(obs,self.anchor,self.limits)
        changed_z = self.previous_z - obs.source[2]
        if not native["is_cubeA_grasped"]:
            self.last_native_loss = frame
        self.previous_z = float(obs.source[2])
        if self.active == "settle":
            if (obs.upright < .978 or not self.inside_pickup_area(obs.source,obs.target)
                    or not .016 <= obs.source[2] <= .135
                    or norm((obs.tcp-self.clearance)[:2]) > .025):
                raise GuardStop("regrasp_clearance_or_drop_geometry")
            return
        try:
            self.task.check_geometry(obs)
        except GuardStop as stop:
            offset = self.task.offset
            if (str(stop)!="geometric_hold_lost" or self.event is not None or self.task.stage!="transport"
                    or offset is None or frame-self.last_native_loss>2
                    or not .070 <= obs.source[2] <= .135 or changed_z < .003
                    or obs.tcp[2]-obs.source[2] < .012 or obs.upright < .978
                    or not self.inside_pickup_area(obs.source,obs.target)
                    or norm((obs.tcp-obs.target)[:2]) <= .10):
                raise
            goal=np.r_[obs.tcp[:2],max(.155,obs.tcp[2]+.025)]
            if not self.path_preflight(obs,[goal]):
                raise GuardStop("regrasp_vertical_clearance_ik_rejected") from stop
            self.active="settle"
            self.clearance=goal
            self.previous_source=obs.source.copy()
            self.event={"start":frame,"trigger":"measured_transport_slip_before_terminal",
                        "geometry":{"source_z_m":float(obs.source[2]),
                                    "source_below_tcp_m":float(obs.tcp[2]-obs.source[2]),
                                    "offset_error_m":norm(obs.tcp-obs.source-offset),
                                    "downward_per_control_m":float(changed_z),
                                    "recent_native_grasp_loss_frame":self.last_native_loss},
                        "clearance_tcp_m":goal}

    def command(self, obs, step):
        base_guard(obs,self.anchor,self.limits)
        if self.active and step-self.event["start"]>=64:
            raise GuardStop("regrasp_total_timeout")
        if self.active=="settle":
            self.record(step,"recovery_settle","stop_transport_open_jaws_and_withdraw_vertical")
            if step-self.event["start"]>=20:
                raise GuardStop("regrasp_grounded_window_timeout")
            stable=(.018<=obs.source[2]<=.023 and norm(obs.source-self.previous_source)<.001
                    and self.inside_pickup_area(obs.source,obs.target) and obs.upright>=.978)
            self.previous_source=obs.source.copy()
            self.settled=self.settled+1 if stable else 0
            if self.settled<3 or norm(obs.tcp-self.clearance)>.008:
                return motion("recovery_settle",obs,self.clearance,.008),self.event["geometry"]
            x,y,z=obs.source
            path=[np.r_[x,y,obs.tcp[2]],np.r_[x,y,z+.058],np.r_[x,y,z+.0015],np.r_[x,y,.112]]
            if not self.screen.point(tuple(obs.source[:2]*100))["geometric"] or not self.path_preflight(obs,path):
                raise GuardStop("regrasp_grounded_ik_rejected")
            self.active="regrasp"
            self.event["reapproach"]=step
            self.event["stable_source_m"]=obs.source.copy()
            self.task=TaskController(obs,self.limits)
            self.task.entered=self.task.last_progress=step
        if not self.active:
            return super().command(obs,step)
        if not self.inside_pickup_area(obs.source,obs.target):
            raise GuardStop("regrasp_source_left_clearance")
        decision=self.task.command(obs,step)
        if decision.stage=="transport":
            self.event["resumed_transport"]=step
            self.event["completed"]=True
            self.active=None
        else:
            decision.stage="recovery_"+decision.stage
        self.record(step,decision.stage,self.task.transitions[-1]["reason"])
        return decision,None
