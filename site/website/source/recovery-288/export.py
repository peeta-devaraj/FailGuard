"""Writes the recorded 288-case study in the small form the site replays. Reads the raw traces; runs no physics.

  python -I export.py <study folder> <output folder>

cases.json   one entry per disturbed case, with the outcome of all ten recorded choices
outcomes.csv the same outcomes as a table: stacked, holding, dropped or missed
runs/*.bin   int16 frames: 7 joint angles, 2 finger positions, red cube pose, green cube pose
             first the frames every choice shares, then each distinct run's own frames
"""
import concurrent.futures as cf, gzip, json, pathlib, sys
import numpy as np

ARMS = ['unprotected','reference','alternate','delay_0','delay_2','delay_5','delay_10','delay_20','force_regrasp','force_realign']
SCALE = np.array([8000]*7+[200000]*2+([20000]*3+[32000]*4)*2)
FAMILY = {'source_impulse':'shove','grasp_disruption':'grip'}


def frames(trace):
    c = trace['controls']
    ob = np.array([x['observation'][0] for x in c]+[c[-1]['next_observation'][0]])
    return c, ob


def tcp_from_joints(q):
    """Panda forward kinematics from the robot's URDF, base at x = -0.615 m."""
    def step(T, xyz, roll, angle):
        cr, sr, ca, sa = np.cos(roll), np.sin(roll), np.cos(angle), np.sin(angle)
        R = np.zeros((len(q),4,4)); R[:,3,3] = 1
        R[:,0,0], R[:,0,1] = ca, -sa
        R[:,1,0], R[:,1,1], R[:,1,2] = cr*sa, cr*ca, -sr
        R[:,2,0], R[:,2,1], R[:,2,2] = sr*sa, sr*ca, cr
        R[:,:3,3] = xyz
        return T@R
    T = np.tile(np.eye(4),(len(q),1,1)); T[:,0,3] = -.615
    h = np.pi/2; zero = np.zeros(len(q))
    for i,(xyz,roll) in enumerate([((0,0,.333),0),((0,0,0),-h),((0,-.316,0),h),((.0825,0,0),h),((-.0825,.384,0),-h),((0,0,0),h),((.088,0,0),h)]):
        T = step(T,xyz,roll,q[:,i])
    return step(T,(0,0,.107+.1034),0,zero)[:,:3,3]


def one(job):
    root, out, case, anchor, rows = job
    load = {}
    for r in rows:
        if r['trace'] not in load:
            load[r['trace']] = frames(json.loads(gzip.decompress((root/r['trace']).read_bytes())))
    shared = anchor+1 if anchor is not None else None
    distinct, blobs, arms, worst = [], [], {}, 0.
    first = load[rows[0]['trace']]
    if shared is None: shared = len(first[1])
    for r in sorted(rows,key=lambda r: ARMS.index(r['arm'])):
        c, ob = load[r['trace']]
        worst = max(worst, float(np.abs(tcp_from_joints(ob[:,:7])-ob[:,18:21]).max()))
        assert np.array_equal(ob[:shared],first[1][:shared]), case
        key = ob.tobytes()
        if key not in distinct:
            distinct.append(key)
            body = np.concatenate([ob[:,:9],ob[:,25:39]],1)*SCALE
            assert np.abs(body).max() < 32767, (case,r['arm'],np.abs(body).max(0)/SCALE)
            body = np.round(body).astype('<i2')
            if not blobs: blobs.append(body[:shared])
            blobs.append(body[shared:])
        info = [x['evaluator_info'] for x in c]
        held = [bool(i['is_cubeA_grasped'][0]) for i in info]
        # Picked up again: held clear of the bench for a quarter of a second at any time after the choice.
        up = [g and o[27]>=.055 for g,o in zip(held,ob[1:])][anchor or 0:]
        lifted = any(all(up[i:i+5]) for i in range(len(up)-4))
        ok = bool(info[-1]['success'][0])
        assert ok == bool(r['success'])
        arms[r['arm']] = [int(ok), distinct.index(key), 'stacked' if ok else 'holding' if held[-1] else 'dropped' if lifted else 'missed',
            [[p['name'],p['start_step'],p['end_step'],int(bool(p['primitive_completed']))] for p in r['primitive_outcomes']]]
    r = rows[0]; name = case.replace('outward_workspace_displacement','shove').replace('transport_grasp_disruption','grip')
    (out/'runs'/f'{name}.bin').write_bytes(b''.join(b.tobytes() for b in blobs))
    faults = [i for i,x in enumerate(first[0]) if x['disturbance_event']]
    return dict(id=name,seed=r['seed'],layout=r['layout'],fault=FAMILY[r['family']],strength=r['severity'],decide=anchor,
        hit=faults[0] if faults else None,shared=shared,frames=[len(b) for b in blobs[1:]],choices=[arms[a] for a in ARMS]), worst


if __name__ == '__main__':
    root, out = map(pathlib.Path,sys.argv[1:3]); (out/'runs').mkdir(parents=True,exist_ok=True)
    anchors = {j['case']:j['live_anchor'] for j in map(json.loads,open(root/'live-anchors.jsonl'))}
    cases = {}
    for r in map(json.loads,open(root/'records.jsonl')):
        if r['stage']=='opportunity': cases.setdefault(r['case'],[]).append(r)
    jobs = [(root,out,c,anchors.get(c),rows) for c,rows in cases.items()]
    with cf.ProcessPoolExecutor(6) as ex: done = list(ex.map(one,jobs,chunksize=4))
    assert len(done)==288 and all(len(r)==10 for r in cases.values())
    json.dump(dict(rate=20,choices=ARMS,scale=SCALE.tolist(),cases=[d for d,_ in done]),open(out/'cases.json','w',newline='\n'),separators=(',',':'))
    with open(out/'outcomes.csv','w',encoding='utf-8',newline='\n') as f:
        print('case,start,layout,fault,strength,fault_happened',*ARMS,sep=',',file=f)
        for d,_ in done: print(d['id'],d['seed'],d['layout'],d['fault'],d['strength'],int(d['decide'] is not None),*(c[2] for c in d['choices']),sep=',',file=f)
    print('cases',len(done),'largest tool-position error after rebuilding the arm from joint angles (mm):',round(1000*max(w for _,w in done),4))
