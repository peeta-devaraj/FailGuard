"""Offline FK consistency check using recorded joints. Advances zero controls."""

import argparse
import gzip
import json
from pathlib import Path

import numpy as np
from sapien.wrapper.pinocchio_model import PinocchioModel
from mani_skill.utils.structs import Pose


def check(root):
    root=Path(root); config=json.loads((root/'controller.json').read_text())['config']
    model=PinocchioModel(Path(config['urdf_path']).read_text(),[0,0,-9.81])
    model.set_joint_order(config['joint_names']+['panda_finger_joint1','panda_finger_joint2'])
    model.set_link_order([config['ee_link']])
    records=[json.loads(x) for x in (root/'records.jsonl').read_text().splitlines()]
    result=[]
    def fk(q,root_pose):
        model.compute_forward_kinematics(np.asarray(q))
        return (Pose.create(root_pose)*Pose.create(model.get_link_pose(0))).p.numpy()[0]
    for record in records:
        with gzip.open(root/record['trace'],'rt') as f: trace=json.load(f)
        for sample in trace:
            command=sample['command']; pose=np.asarray([command['root_pose_world']],dtype=np.float32)
            initial=fk(command['initial_qpos'],pose)
            assert np.max(abs(initial-np.asarray(command['joint_linear_path'][0]['tcp'])))<1e-6
            post=fk(sample['post']['qpos'],pose)
            error=float(np.max(abs(post-np.asarray(sample['post']['tcp']))))
            assert error<1e-6
            result.append({'job':record['job'],'step':sample['step'],'fk_post_world':post.tolist(),
                           'maximum_position_error_metres':error})
    output={'status':'passed','advanced_controls':0,'samples':len(result),
            'maximum_position_error_metres':max(x['maximum_position_error_metres'] for x in result),
            'records':result}
    (root/'fk-post-check.json').write_text(json.dumps(output,indent=2)+'\n')
    print(json.dumps({k:v for k,v in output.items() if k!='records'}))


if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--root',default='experiments/v2/tracking-diagnosis-03')
    check(parser.parse_args().root)
