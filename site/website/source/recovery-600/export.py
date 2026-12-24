"""Writes the 126 cases the fixed rule failed in the missing-moves study, in the small form the site replays.
Reads the published recordings (github.com/peeta-devaraj/FailGuard-missing-moves-data); runs no physics.

  python -I export.py <data repository> <output folder>

cases.json   one entry per case: what the fixed rule did, and what it did with both new moves
outcomes.csv all 600 fault cases and twelve versions: stacked, holding (at the 10 s limit) or not stacked
runs/*.bin   int16 frames, laid out as in study-288: the frames both runs share, then each run's own frames
"""
import concurrent.futures as cf, importlib.util, json, lzma, pathlib, shutil, sys
import numpy as np

spec = importlib.util.spec_from_file_location('export288', pathlib.Path(__file__).resolve().parent.parent/'recovery-288/export.py')
old = importlib.util.module_from_spec(spec); spec.loader.exec_module(old)
PAIR = ('today', 'both')
short = lambda case: case.replace('outward_workspace_displacement', 'shove').replace('transport_grasp_disruption', 'grip')


def one(job):
    root, out, case, rows = job
    lines = lzma.open(root/'runs/faults'/f'{case}.jsonl.xz', 'rt', encoding='utf-8').read().splitlines()
    runs, worst = {}, 0.
    for line in lines:
        run = json.loads(line)
        if run['summary']['arm'] in PAIR: runs[run['summary']['arm']] = run
    seen = {}
    for arm in PAIR:
        c, ob = old.frames(runs[arm])
        assert len(c) == rows[arm]['episode_controls'], (case, arm)
        assert bool(c[-1]['evaluator_info']['success'][0]) == rows[arm]['success'], (case, arm)
        worst = max(worst, float(np.abs(old.tcp_from_joints(ob[:, :7])-ob[:, 18:21]).max()))
        seen[arm] = c, ob
    a, b = (seen[arm][1] for arm in PAIR)
    n = min(len(a), len(b)); differ = np.flatnonzero((a[:n] != b[:n]).any(1))
    shared = int(differ[0]) if len(differ) else n
    blobs, entry = [], {}
    for arm in PAIR:
        c, ob = seen[arm]
        body = np.concatenate([ob[:, :9], ob[:, 25:39]], 1)*old.SCALE
        assert np.abs(body).max() < 32767, case
        body = np.round(body).astype('<i2')
        if not blobs: blobs.append(body[:shared])
        blobs.append(body[shared:])
        r = rows[arm]
        info = c[-1]['evaluator_info']
        struck = [i for i, x in enumerate(c) if x['disturbance_event']]
        entry[arm] = dict(stacked=int(r['success']), holding=int(bool(info['is_cubeA_grasped'][0])), last=len(ob)-1,
            hit=struck[0] if struck else None, moves=[[p['name'], p['start_step'], p['end_step']] for p in r['primitive_outcomes']])
    (out/'runs'/f'{short(case)}.bin').write_bytes(b''.join(x.tobytes() for x in blobs))
    r = rows['today']
    return dict(id=short(case), seed=r['seed'], layout=r['layout'], fault=old.FAMILY[r['family']], strength=r['severity'],
        shared=shared, frames=[len(x) for x in blobs[1:]], rule=entry['today'], both=entry['both']), worst


if __name__ == '__main__':
    root, out = map(pathlib.Path, sys.argv[1:3]); (out/'runs').mkdir(parents=True, exist_ok=True)
    cases = {}
    for r in map(json.loads, open(root/'records.jsonl', encoding='utf-8')):
        if r['stage'] == 'faults': cases.setdefault(r['case'], {})[r['arm']] = r
    arms = list(json.load(open(root/'expected.json', encoding='utf-8'))['stacked'])
    assert len(cases) == 600 and all(set(x) == set(arms) for x in cases.values())
    order = sorted(cases, key=lambda c: (cases[c]['today']['seed'], cases[c]['today']['family'], ['low', 'medium', 'high'].index(cases[c]['today']['severity'])))
    jobs = [(root, out, c, cases[c]) for c in order if not cases[c]['today']['success']]
    with cf.ProcessPoolExecutor(3) as ex: done = list(ex.map(one, jobs, chunksize=4))
    json.dump(dict(rate=20, scale=old.SCALE.tolist(), cases=[d for d, _ in done]), open(out/'cases.json', 'w', newline='\n'), separators=(',', ':'))
    with open(out/'outcomes.csv', 'w', encoding='utf-8', newline='\n') as f:
        print('case,start,layout,fault,strength', *arms, sep=',', file=f)
        for c in order:
            r = cases[c]['today']
            print(short(c), r['seed'], r['layout'], old.FAMILY[r['family']], r['severity'],
                *('stacked' if cases[c][a]['success'] else 'holding' if cases[c][a]['grasped_at_end'] else 'not stacked' for a in arms), sep=',', file=f)
    shutil.copyfile(root/'expected.json', out/'recount.json')
    print('cases', len(done), 'rescued', sum(d['both']['stacked'] for d, _ in done), 'largest tool-position error (mm):', round(1000*max(w for _, w in done), 4))
