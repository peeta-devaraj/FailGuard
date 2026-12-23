"""Frozen source impulse and one explicitly injected gripper command fault."""

import numpy as np
from failguard.disturbances import DisturbanceConfig, DisturbanceExperiment
from worker import SEED,Tug,physical_digest,task_digest,tensor,norm


def admission(base,step,obs,native,task,kind):
    return {"kind":kind,"frame":step,"eligible":True,"applied_substeps":0,"applied_controls":0,
            "physical_state_sha256":physical_digest(base.get_state_dict()),
            "task_state_sha256":task_digest(task),"source_before_m":obs.source,
            "tcp_before_m":obs.tcp,"grasp_at_trigger":native["is_cubeA_grasped"]}


class SourcePush:
    def __init__(self,base,enabled):
        self.base,self.enabled=base,enabled
        self.attempt=None
        self.experiment=DisturbanceExperiment(DisturbanceConfig(family="source_impulse",severity="high",seed=SEED))

    def check(self,decision,step,obs,native,task):
        if self.attempt or decision.stage!="approach" or native["is_cubeA_grasped"]:
            return None
        pregrasp=(obs.source[2]<=.03 and obs.tcp[2]>.035 and obs.width>.065 and norm(obs.tcp-obs.source)<.07)
        if not pregrasp:
            return None
        self.attempt=admission(self.base,step,obs,native,task,"source_push")
        if self.enabled:
            # The retained source-impulse helper expects an object exposing .unwrapped.
            from types import SimpleNamespace
            observation=tensor(self.base.get_obs())
            _,events=self.experiment.before_step(SimpleNamespace(unwrapped=self.base),observation,decision.action,step)
            if events:
                self.attempt.update(events[0],applied_substeps=1)
        return None

    def close(self):
        pass


class JawFault:
    def __init__(self,base,enabled):
        self.base,self.enabled=base,enabled
        self.attempt=None
        self.transport=0

    def check(self,decision,step,obs,native,task):
        if self.attempt or decision.stage!="transport":
            return None
        self.transport+=1
        if self.transport!=4:
            return None
        self.attempt=admission(self.base,step,obs,native,task,"jaw_fault")
        self.attempt["eligible"]=bool(native["is_cubeA_grasped"] and .095<=obs.source[2]<=.135
                                      and norm((obs.source-obs.target)[:2])>.18 and decision.action[3]<0)
        if not self.enabled or not self.attempt["eligible"]:
            return None
        command=decision.action.copy()
        command[3]=1.
        self.attempt.update(applied_controls=1,nominal_jaw=float(decision.action[3]),executed_jaw=1.,
                            duration_seconds=.05)
        return command

    def close(self):
        pass


EXPERIMENTS={"held_tug":Tug,"source_push":SourcePush,"jaw_fault":JawFault}
