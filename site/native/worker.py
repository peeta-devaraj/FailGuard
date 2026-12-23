"""LQ2's matched CPU pair entry point, used by the pilot and the live lab."""

import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import resource
import sys
import time
import traceback

import numpy as np
import torch
from mani_skill.utils.structs.pose import Pose
from failguard.events import flag

from lq1_runtime import (CASES, LIMIT, REVIEW, SEED, EpisodeConfig, NativeDiagnostics, Observation,
                         checked_environment, exclusive_log, flags, frame, json_value, make_env,
                         physical_digest, read, save, seed_everything, sha, tensor)
from controller import GuardStop, norm
from recovery import Lane, base_guard, motion


ROOT = Path(__file__).resolve().parents[1]
LQ1 = REVIEW/"LQ1-Outputs/20261206-LQ1"
FORCE = np.array([0,0,-32],dtype=np.float32)
METHODS = ("nominal","recovery")


def digest(value):
    return hashlib.sha256(json.dumps(json_value(value),sort_keys=True,allow_nan=False).encode()).hexdigest()


def task_digest(task):
    state = dict(task.__dict__)
    if state["best"] == float("inf"):
        state["best"] = "initial_unbounded_error"
    return digest(state)


def validate(point):
    if len(point)!=2 or any(type(n) not in (int,float) or not np.isfinite(n) for n in point):
        raise ValueError("Coordinates must be finite centimetre values")
    x,y = point
    if not -12 <= x <= 12 or not -20 <= y <= 20:
        raise ValueError("Use X from −12 to 12 cm and Y from −20 to 20 cm")
    target = read(LQ1/"native/runs/environment-02.json")["initial_frame"]["target"]
    if norm(np.array(point)-100*np.array(target[:2])) < 6:
        raise ValueError("Keep the source at least 6 cm from the target")
    return point


class Tug:
    def __init__(self, base, enabled):
        self.base, self.enabled = base, enabled
        self.before = base._before_simulation_step
        self.remaining, self.transport_count = 0, 0
        self.attempt = None
        base._before_simulation_step = self.substep

    def substep(self):
        self.before()
        if self.remaining:
            self.base.cubeA.apply_force(FORCE)
            self.remaining -= 1
            self.attempt["applied_substeps"] += 1

    def check(self, decision, step, obs, native, task):
        if self.attempt is not None or decision.stage != "transport":
            return
        self.transport_count += 1
        if self.transport_count != 4:
            return
        permitted = (native["is_cubeA_grasped"] and .095 <= obs.source[2] <= .135
                     and norm((obs.source-obs.target)[:2]) > .18)
        self.attempt = {
            "frame":step,"eligible":bool(permitted),"applied_substeps":0,
            "physical_state_sha256":physical_digest(self.base.get_state_dict()),
            "task_state_sha256":task_digest(task),"force_n":FORCE if self.enabled else np.zeros(3),
            "source_before_m":obs.source,"tcp_before_m":obs.tcp,"grasp_at_trigger":native["is_cubeA_grasped"],
        }
        if self.enabled and permitted:
            self.remaining = 2

    def close(self):
        self.base._before_simulation_step = self.before


def method_run(env, directory, point, disturbed, method, experiment=None, condition="held_tug", recovery_factory=None):
    directory.mkdir()
    seed_everything(0)
    env.reset(seed=SEED,options={"reconfigure":True})
    base = env.unwrapped
    xyz = base.cubeA.pose.p.clone()
    xyz[0,:2] = xyz.new_tensor(point)/100
    base.cubeA.set_pose(Pose.create_from_pq(xyz,base.cubeA.pose.q))
    diagnostics = NativeDiagnostics(base)
    tug = (experiment or Tug)(base,disturbed)
    obs = tensor(base.get_obs())[0]
    initial_geometry = Observation.read(obs)
    lane = (recovery_factory(initial_geometry,diagnostics.limits,base) if recovery_factory
            else Lane(initial_geometry,diagnostics.limits,method=="recovery"))
    native = flags(base.evaluate())
    frames = [dict(frame(env),observation=obs,native=native)]
    records = []
    first = None
    release_anchor = None
    technical = True
    terminal = "control_limit_200"
    issued = 0
    initial = {"physical_sha256":physical_digest(base.get_state_dict()),
               "observation_sha256":digest(obs),"task_state_sha256":task_digest(lane.task)}
    save(directory/"start.json",{"point_cm":point,"disturbed":disturbed,"method":method,"initial":initial})
    exclusive_log(directory/"frames.jsonl",frames[0])
    try:
        for step in range(LIMIT):
            if first is not None and step-first >= 8:
                terminal = "success_retreat_observed"
                break
            geom = Observation.read(obs)
            override = None
            try:
                if first is None:
                    decision,eligibility = lane.command(geom,step)
                    override = tug.check(decision,step,geom,native,lane.task)
                else:
                    base_guard(geom,lane.anchor,lane.limits)
                    goal = release_anchor + [0,0,.040 if step-first >= 1 else 0]
                    decision = motion("retreat",geom,goal,.015)
                    lane.record(step,"retreat","open_jaws_and_clear_stack_after_first_success")
                    eligibility = None
            except GuardStop as stop:
                terminal = str(stop)
                break
            action = decision.action if override is None else override
            exclusive_log(directory/"issued.jsonl",{"control":step,"stage":decision.stage,"action":action})
            issued += 1
            diagnostics.begin()
            value,_,terminated,truncated,info = env.step(action)
            obs = tensor(value)[0]
            native = flags(info)
            next_frame = dict(frame(env),observation=obs,native=native)
            frames.append(next_frame)
            exclusive_log(directory/"frames.jsonl",next_frame)
            row = {"control":step,"stage":decision.stage,"action":action,"nominal_action":decision.action,
                   "approach_leg":decision.approach_leg,"progress_m":decision.progress,"stalled":decision.stalled,
                   "recovery_eligibility":eligibility,**diagnostics.diagnostics(decision)}
            records.append(row)
            exclusive_log(directory/"controls.jsonl",row)
            if tug.attempt and step == tug.attempt["frame"]:
                tug.attempt["source_after_control_m"] = obs[25:28]
                tug.attempt["grasp_after_control"] = native["is_cubeA_grasped"]
            if row["guard"]:
                terminal = row["guard"]
                technical = terminal != "cartesian_target_frame_mismatch"
                break
            if recovery_factory and (flag({"end":truncated},"end") or
                                     (flag({"end":terminated},"end") and not native["success"])):
                terminal = "native_episode_ended"
                break
            try:
                if first is None:
                    observed = Observation.read(obs)
                    if recovery_factory:
                        lane.after_sample(observed,step+1,native)
                    else:
                        lane.after(observed)
                else:
                    base_guard(Observation.read(obs),lane.anchor,lane.limits)
            except GuardStop as stop:
                terminal = str(stop)
                break
            if first is None and native["success"]:
                if decision.stage not in {"release","verification"}:
                    terminal,technical = "unexpected_native_success",False
                    break
                first = step+1
                release_anchor = obs[18:21].copy()
            if first is not None and not native["success"]:
                terminal = "stack_became_unstable_during_retreat"
                break
    except Exception as error:
        terminal,technical = repr(error),False
        traceback.print_exc()
    finally:
        tug.close()
        diagnostics.close()
    delivered = tug.attempt and (tug.attempt.get("applied_controls")==1
                                 if condition=="jaw_fault" else
                                 tug.attempt["applied_substeps"]==(1 if condition=="source_push" else 2))
    if disturbed and not delivered:
        technical = False
        terminal = condition+"_not_delivered:" + terminal
    method_result = {
        "id":method,"method":method,"frames":frames,"records":records,"initial":initial,
        "source_cm":point,"disturbed":disturbed,"condition":condition if disturbed else "clean",
        "control_hz":20,"attempt":tug.attempt,"stage_events":lane.events,
        "event":lane.event,"recovery_controls":sum(row["stage"].startswith("recovery_") for row in records),
        "first_success":first,"stack_after_retreat":native["success"] if first is not None else False,
        "controls":issued,"terminal_reason":terminal,"technical_valid":technical,
    }
    result = json_value(method_result)
    save(directory/"trajectory.json",result)
    print(f"{directory.parent.name} {method} controls={issued} success={first} terminal={terminal}",flush=True)
    return result


def pair(env, folder, point, disturbed, case=None):
    folder.mkdir()
    pair_id = folder.name
    save(folder/"request.json",{"id":pair_id,"point_cm":point,"disturbed":disturbed,"case":case})
    nominal,recovery = (method_run(env,folder/method,point,disturbed,method) for method in METHODS)
    n,r = nominal,recovery
    boundary = n["attempt"]["frame"] if n["attempt"] else None
    initial_match = n["initial"] == r["initial"]
    treatment_match = n["attempt"] == r["attempt"]
    if disturbed and boundary is not None and r["attempt"]:
        keys = ["frame","eligible","physical_state_sha256","task_state_sha256","force_n","applied_substeps"]
        treatment_match = all(n["attempt"][key]==r["attempt"][key] for key in keys)
    end = boundary+1 if disturbed and boundary is not None else len(n["frames"])
    prefix_equal = (n["frames"][:end] == r["frames"][:end]
                    and [v["action"] for v in n["records"][:end]] == [v["action"] for v in r["records"][:end]])
    lq1_equal = None
    if case is not None and not disturbed:
        previous = read(LQ1/"native/runs"/f"{case}-clean/trajectory.json")
        finish = previous["controls_completed"]
        lq1_equal = (n["frames"][:finish+1] == previous["frames"]
                     and [v["action"] for v in n["records"][:finish]] == [v["action"] for v in previous["records"]]
                     and finish==n["first_success"]==r["first_success"])
    valid = bool(initial_match and treatment_match and prefix_equal and lq1_equal is not False
                 and n["technical_valid"] and r["technical_valid"])
    combined = {
        "id":pair_id,"case":case,"source_cm":point,"seed":SEED,"surface":"Original","disturbed":disturbed,
        "control_hz":20,"technical_valid":valid,"match":{"initial":initial_match,"treatment":treatment_match,
        "command_and_pose_prefix":prefix_equal,"through_control":boundary,"lq1_clean_exact":lq1_equal},
        "controller_sha256":sha(ROOT/"native/controller.py"),"recovery_sha256":sha(ROOT/"native/recovery.py"),
        "created_utc":datetime.now(timezone.utc).isoformat(),"runs":[n,r],
    }
    save(folder/"pair.json",combined)
    return combined


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode",choices=("pilot","review"))
    parser.add_argument("--case",choices=tuple(CASES))
    parser.add_argument("--root",type=Path,required=True)
    parser.add_argument("--x",type=float)
    parser.add_argument("--y",type=float)
    parser.add_argument("--tug",action="store_true")
    parser.add_argument("--id")
    parser.add_argument("--heartbeat",type=Path)
    args = parser.parse_args()
    assert sha(ROOT/"native/controller.py") == sha(LQ1/"native/controller.py")
    if not (ROOT/"qualification/registration.json").is_file():
        raise RuntimeError("LQ2 protocol registration missing")
    registered = read(ROOT/"qualification/registration.json")
    assert all(sha(ROOT/name)==expected for name,expected in registered["inputs"].items())
    if args.heartbeat:
        import threading
        def supervise():
            while True:
                try:
                    if time.time()-args.heartbeat.stat().st_mtime <= 5:
                        time.sleep(.25)
                        continue
                except OSError:
                    pass
                os._exit(70)
        threading.Thread(target=supervise,daemon=True).start()
    args.root.mkdir(exist_ok=True)
    with open("/tmp/failguard-lq2-native.lock","a",encoding="ascii") as lock:
        fcntl.flock(lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        torch.set_num_threads(1)
        config = EpisodeConfig(task="StackCube-v1",controller="pd_ee_delta_pos")
        env = make_env(config)
        try:
            if args.mode=="pilot":
                assert args.case is None and args.id is None
                checked_environment(env,config,args.root/"environment.json")
                for disturbed in (False,True):
                    for case,point in CASES.items():
                        name=f"{case}-{'tug' if disturbed else 'clean'}"
                        result=pair(env,args.root/name,list(point),disturbed,case)
                        if not result["technical_valid"]:
                            raise RuntimeError(f"Technical mismatch. Retained pair {name}.")
                print(f"LQ2 pilot finished. WSL peak RSS {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss} KiB",flush=True)
            else:
                if not args.id or not args.id.startswith("live-") or not args.id[5:].isalnum():
                    raise ValueError("Invalid live run identifier")
                point = validate([args.x,args.y])
                checked_environment(env,config,args.root/(args.id+"-environment.json"))
                pair(env,args.root/args.id,point,args.tug)
        finally:
            env.close()


if __name__ == "__main__":
    main()
