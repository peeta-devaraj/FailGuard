"""Geometry-only Panda workspace checks using the pinned CPU kinematics."""

import argparse
from pathlib import Path
import numpy as np
import torch
from mani_skill.utils.structs.pose import Pose
from lq1_runtime import EpisodeConfig, SEED, make_env, read, save, tensor, norm


ROOT=Path(__file__).resolve().parents[1]
BOUNDS=(-16.,16.,-23.,23.)
ORIGINAL=(-12.,12.,-20.,20.)
CLEARANCE=6.
STEP=1


def task_geometry(base):
    table=base.table_scene.table
    body=table._bodies[0]
    shape=body.get_collision_shapes()[0]
    center=(body.entity.pose*shape.local_pose).p
    half=shape.half_size
    # The pinned builder rotates this box by 90 degrees around Z.
    return {"table_x_cm":[100*(center[0]-half[1]),100*(center[0]+half[1])],
            "table_y_cm":[100*(center[1]-half[0]),100*(center[1]+half[0])],
            "table_top_z_cm":100*(center[2]+half[2]),
            "cube_half_cm":2.,"source_center_margin_cm":3.+2.*np.sqrt(2.),
            "target_cm":tensor(base.cubeB.pose.p)[0]*100,
            "robot_base_cm":tensor(base.agent.robot.pose.p)[0]*100}


class Screen:
    def __init__(self,base):
        self.base=base
        self.arm=base.agent.controller.controllers["arm"]
        self.kin=self.arm.kinematics
        self.robot=base.agent.robot
        self.anchor=task_geometry(base)
        self.start=self.robot.get_qpos().clone()
        self.indices=self.arm.active_joint_indices
        self.limits=tensor(self.robot.get_qlimits())[0,tensor(self.indices)]
        self.root=self.arm.root_link.pose
        self.rotation=self.arm.ee_pose_at_base.q.clone()

    def solve(self,point,initial):
        tcp=self.root.inv()*Pose.create_from_pq(self.root.p.new_tensor([point]))
        target=Pose.create_from_pq(tcp.p,self.rotation)
        solved=self.kin.compute_ik(target,initial)
        if solved is None:
            return None,"ik_no_solution",None
        q=tensor(solved)[0]
        margin=float(np.minimum(q-self.limits[:,0],self.limits[:,1]-q).min())
        if margin<.025:
            return None,"joint_margin_below_0p025",margin
        full=initial.clone()
        full[:,self.indices]=solved
        self.kin.pmodel.compute_forward_kinematics(tensor(full)[0,tensor(self.kin.pmodel_active_joint_indices)])
        reached=self.kin.pmodel.get_link_pose(self.kin.end_link_idx).p
        if norm(reached-tensor(target.p)[0])>.001:
            return None,"fk_residual_above_1mm",margin
        return full,"pass",margin

    def point(self,xy):
        x,y=xy
        table=self.anchor
        tx,ty,tz=table["target_cm"]/100
        margin=table["source_center_margin_cm"]
        lx,hx=table["table_x_cm"]; ly,hy=table["table_y_cm"]
        if not (lx+margin<=x<=hx-margin and ly+margin<=y<=hy-margin):
            return {"xy_cm":xy,"geometric":False,"reason":"table_edge_margin"}
        if np.hypot(x-100*tx,y-100*ty)<CLEARANCE:
            return {"xy_cm":xy,"geometric":False,"reason":"target_exclusion_6cm"}
        x,y=x/100,y/100
        points=[("hover",[x,y,.078]),("pickup",[x,y,.0215]),("lift",[x,y,.112])]
        points += [(f"transport_{fraction:.2f}", [x+(tx-x)*fraction,y+(ty-y)*fraction,.112])
                   for fraction in (.2,.4,.6,.8,1.)]
        points.append(("seat",[tx,ty,tz+.041]))
        q=self.start
        minimum=[]
        for step,goal in points:
            q,reason,joint=self.solve(goal,q)
            if q is None:
                return {"xy_cm":xy,"geometric":False,"reason":reason,"phase":step,"joint_margin_rad":joint}
            minimum.append(joint)
        return {"xy_cm":xy,"geometric":True,"reason":"sampled_waypoint_ik","joint_margin_rad":min(minimum)}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",required=True,type=Path)
    args=parser.parse_args()
    torch.set_num_threads(1)
    config=EpisodeConfig(task="StackCube-v1",controller="pd_ee_delta_pos")
    env=make_env(config)
    try:
        env.reset(seed=SEED,options={"reconfigure":True})
        screen=Screen(env.unwrapped)
        left,right,bottom,top=map(int,BOUNDS)
        rows=[]
        for x in range(left,right+1,STEP):
            rows.extend(screen.point([x,y]) for y in range(bottom,top+1,STEP))
            if x%4==0:
                print(f"Geometry screen x={x} cm",flush=True)
        save(args.output,{"status":"PASS","native_controls":0,"bounds_cm":BOUNDS,"original_cm":ORIGINAL,
            "step_cm":STEP,"target_clearance_cm":CLEARANCE,"geometry":screen.anchor,"screen":rows,
            "scope":"Discrete fixed-wrist IK and geometric cube footprint checks. Native contacts and servo tracking are separate."})
        print(f"Geometry {sum(row['geometric'] for row in rows)}/{len(rows)} waypoint screens passed.",flush=True)
    finally:
        env.close()


if __name__=="__main__":
    main()
