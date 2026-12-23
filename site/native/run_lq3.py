"""Serial LQ3 pilot and owner entry point with shared certified placement admission."""

import argparse
import fcntl
import math
import os
from pathlib import Path
import threading
import time

import torch
from lq1_runtime import EpisodeConfig, checked_environment, make_env, read, save, sha
from workspace import ROOT, Screen
from worker import method_run
from challenges import EXPERIMENTS


def watch_host(heartbeat):
    while True:
        try:
            if time.time()-heartbeat.stat().st_mtime<=5:
                time.sleep(.25)
                continue
        except OSError:
            pass
        os._exit(70)


def geometry_validation(xy, geometry):
    x,y=xy
    x0,x1,y0,y1=geometry["bounds_cm"]
    if not all(math.isfinite(n) for n in xy) or not x0<=x<=x1 or not y0<=y<=y1:
        raise ValueError("Placement lies outside the screened envelope")
    tx,ty,_=geometry["geometry"]["target_cm"]
    if math.hypot(x-tx,y-ty)<geometry["target_clearance_cm"]:
        raise ValueError("Keep at least 6 cm from target centre")
    supported={tuple(r["xy_cm"]) for r in geometry["screen"] if r["geometric"]}
    if any((p,q) not in supported for p in (math.floor(x),math.ceil(x)) for q in (math.floor(y),math.ceil(y))):
        raise ValueError("The surrounding IK screen samples did not all pass")


def suite_pair(env, folder, point, kind, same_fault):
    folder.mkdir()
    save(folder/"request.json",{"id":folder.name,"point_cm":point,"condition":kind,"same_fault":same_fault})
    experience=EXPERIMENTS.get(kind)
    n=method_run(env,folder/"left",point,same_fault,"nominal",experience,kind)
    r=method_run(env,folder/"right",point,kind!="clean","recovery" if same_fault else "nominal",experience,kind)
    boundary=r["attempt"]["frame"] if r["attempt"] else None
    initial=n["initial"]==r["initial"]
    treatment=n["attempt"]==r["attempt"]
    if kind!="clean" and n["attempt"] and r["attempt"]:
        keys=["frame","eligible","physical_state_sha256","task_state_sha256","grasp_at_trigger"]
        if same_fault:
            keys+=["applied_controls","executed_jaw","duration_seconds"]
        treatment=all(n["attempt"].get(key)==r["attempt"].get(key) for key in keys)
        if same_fault and boundary is not None and len(n["records"])>boundary and len(r["records"])>boundary:
            treatment=treatment and n["records"][boundary]["action"]==r["records"][boundary]["action"]
    end=boundary+1 if kind!="clean" and boundary is not None else min(len(n["frames"]),len(r["frames"]))
    prefix=(n["frames"][:end]==r["frames"][:end] and
            [v["nominal_action"] for v in n["records"][:end]]==[v["nominal_action"] for v in r["records"][:end]])
    result={"id":folder.name,"source_cm":point,"case":None,"seed":61023,"surface":"Original",
            "control_hz":20,"disturbed":kind!="clean","experiment":kind,
            "comparison":"fault_recovery" if same_fault else "live_condition",
            "technical_valid":bool(initial and treatment and prefix and n["technical_valid"] and r["technical_valid"]),
            "match":{"initial":initial,"treatment":treatment,"command_and_pose_prefix":prefix,"through_control":boundary},
            "runs":[{**n,"id":"left"},{**r,"id":"right"}]}
    save(folder/"pair.json",result)
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("mode",choices=("pilot","review"))
    parser.add_argument("--heartbeat",type=Path,required=True)
    parser.add_argument("--root",type=Path,required=True)
    parser.add_argument("--id")
    parser.add_argument("--x",type=float)
    parser.add_argument("--y",type=float)
    parser.add_argument("--experiment",choices=("clean","source_push","held_tug","jaw_fault"),default="clean")
    args=parser.parse_args()
    registered=read(ROOT/"qualification/registration.json")
    assert all(sha(ROOT/name)==expected for name,expected in registered["inputs"].items())
    geometry=read(ROOT/"qualification/geometry.json")
    threading.Thread(target=watch_host,args=(args.heartbeat,),daemon=True).start()
    with open("/tmp/failguard-lq2-native.lock","a",encoding="ascii") as lock:
        fcntl.flock(lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        torch.set_num_threads(1)
        config=EpisodeConfig(task="StackCube-v1",controller="pd_ee_delta_pos")
        env=make_env(config)
        args.root.mkdir(exist_ok=True)
        try:
            if args.mode=="pilot":
                checked_environment(env,config,args.root/"environment.json")
                for case,xy in registered["workspace"]:
                    geometry_validation(xy,geometry)
                    run=method_run(env,args.root/case,xy,False,"nominal")
                    if not run["technical_valid"]:
                        raise RuntimeError(f"Technical failure in {case}")
                for case,xy,kind in registered["challenges"]:
                    result=suite_pair(env,args.root/case,xy,kind,kind=="jaw_fault")
                    if not result["technical_valid"]:
                        raise RuntimeError(f"Technical failure in {case}")
                print("LQ3 pilot completed 16 workspace executions and four matched comparisons.",flush=True)
            else:
                if not args.id or not args.id.startswith("live-") or len(args.id)!=21 or not all(c in "0123456789abcdef" for c in args.id[5:]):
                    raise ValueError("Invalid comparison identifier")
                xy=[args.x,args.y]
                geometry_validation(xy,geometry)
                checked_environment(env,config,args.root/(args.id+"-environment.json"))
                point=Screen(env.unwrapped).point(xy)
                if not point["geometric"]:
                    raise ValueError(f"Exact-point screen rejected placement: {point['reason']}")
                verified=read(ROOT/"qualification/result.json")
                paired_recovery=args.experiment=="jaw_fault" and verified["fault_recovery_qualified"]
                suite_pair(env,args.root/args.id,xy,args.experiment,paired_recovery)
        finally:
            env.close()


if __name__=="__main__":
    main()
