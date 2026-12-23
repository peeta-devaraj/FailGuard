"""Turn the frozen M9 joint angles into link poses for drawing. Reads saved records only; runs no physics.

python poses.py <project folder> <version folder> <output folder>
Stops if any link or gripper differs from a pose the simulator saved by more than 0.1 mm or 0.01 degrees.
"""
import gzip, hashlib, json, sys
from pathlib import Path
import numpy as np

project, version, out = map(Path, sys.argv[1:4])
H = np.pi / 2
# Franka Panda joint origins (position, roll) in the robot description used by the simulator.
JOINTS = [((0, 0, .333), 0), ((0, 0, 0), -H), ((0, -.316, 0), H), ((.0825, 0, 0), H),
          ((-.0825, .384, 0), -H), ((0, 0, 0), H), ((.088, 0, 0), H)]
CASES = [f'{case}--full--{method}' for case in ('core-70000-source_impulse-high', 'core-70002-grasp_disruption-medium')
         for method in ('no_recovery', 'fixed_retry', 'dqn_seed_1')]


def move(position, roll=0., yaw=0.):
    cr, sr, cy, sy = np.cos(roll), np.sin(roll), np.cos(yaw), np.sin(yaw)
    pose = np.eye(4)
    pose[:3, :3] = np.array([[1, 0, 0], [0, cr, -sr], [0, sr, cr]]) @ np.array([[cy, -sy, 0], [sy, cy, 0], [0, 0, 1]])
    pose[:3, 3] = position
    return pose


def links(q):
    arm = [move((-.615, 0, 0))]
    for (position, roll), angle in zip(JOINTS, q):
        arm.append(arm[-1] @ move(position, roll) @ move((0, 0, 0), yaw=angle))
    hand = arm[-1] @ move((0, 0, .107), yaw=-H / 2)
    # The second finger is the first one turned half a circle.
    fingers = [hand @ move((0, q[7], .0584)), hand @ move((0, -q[8], .0584))]
    return arm + [hand], fingers, hand @ move((0, 0, .1034))


def matrix(wxyz):
    w, x, y, z = np.asarray(wxyz, float) / np.linalg.norm(wxyz)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
                     [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
                     [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])


def wxyz(r):
    k = np.array([[r[0, 0] + r[1, 1] + r[2, 2], 0, 0, 0],
                  [r[2, 1] - r[1, 2], r[0, 0] - r[1, 1] - r[2, 2], 0, 0],
                  [r[0, 2] - r[2, 0], r[0, 1] + r[1, 0], r[1, 1] - r[0, 0] - r[2, 2], 0],
                  [r[1, 0] - r[0, 1], r[0, 2] + r[2, 0], r[1, 2] + r[2, 1], r[2, 2] - r[0, 0] - r[1, 1]]])
    return np.linalg.eigh(k)[1][:, -1]


def degrees(a, b):
    return np.degrees(np.arccos(np.clip((np.trace(a.T @ b) - 1) / 2, -1, 1)))


worst = {'link_mm': 0., 'link_degrees': 0., 'gripper_mm': 0., 'gripper_degrees': 0.}


def compare(name, mine, position, turn):
    worst[name + '_mm'] = max(worst[name + '_mm'], 1000 * np.linalg.norm(mine[:3, 3] - position))
    worst[name + '_degrees'] = max(worst[name + '_degrees'], degrees(mine[:3, :3], matrix(turn)))


# 1. The later pairs saved both the joint angles and every link, so they test the calculation.
tested = 0
for path in sorted(version.glob('**/pair.json')):
    for run in json.loads(path.read_text('utf8'))['runs']:
        for frame in run['frames']:
            arm, fingers, _ = links(np.ravel(frame['observation']))
            turns = frame['orientation_wxyz']
            for mine, position, turn in zip(arm + fingers, frame['arm'] + frame['fingers'], turns['arm'] + turns['fingers']):
                compare('link', mine, position, turn)
            tested += 1

# 2. The frozen trials saved the joint angles, the gripper and both cubes.
out.mkdir(parents=True, exist_ok=True)
summary = {'frames_compared_with_saved_links': tested, 'worst': worst, 'clips': {}}
for case in CASES:
    path = project / f'experiments/evaluation/m9-v1/episodes/{case}.json.gz'
    data = path.read_bytes()
    controls = json.loads(gzip.decompress(data))['controls']
    frames = []
    # Video frame t shows the observation after control t, as in the original recordings.
    for step, control in enumerate(controls):
        assert control['step'] == step
        seen = np.ravel(control['next_observation'])
        assert np.isfinite(seen).all() and (step + 1 == len(controls) or np.array_equal(seen, np.ravel(controls[step + 1]['observation'])))
        arm, fingers, gripper = links(seen)
        compare('gripper', gripper, seen[18:21], seen[21:25])
        frames.append({'source': seen[25:28].tolist(), 'target': seen[32:35].tolist(),
                       'arm': [link[:3, 3].tolist() for link in arm], 'fingers': [link[:3, 3].tolist() for link in fingers],
                       'orientation_wxyz': {'source': seen[28:32].tolist(), 'target': seen[35:39].tolist(),
                                            'arm': [wxyz(link[:3, :3]).tolist() for link in arm],
                                            'fingers': [wxyz(link[:3, :3]).tolist() for link in fingers]}})
    (out / f'{case}.json').write_text(json.dumps({'id': case, 'frames': frames}))
    summary['clips'][case] = {'frames': len(frames), 'episode_sha256': hashlib.sha256(data).hexdigest()}

assert tested and max(worst['link_mm'], worst['gripper_mm']) < .1 and max(worst['link_degrees'], worst['gripper_degrees']) < .01, worst
(out / 'summary.json').write_text(json.dumps(summary, indent=1))
print(json.dumps(summary, indent=1))
