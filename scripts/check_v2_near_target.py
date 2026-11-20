"""Independent raw-record, geometric safety and preservation checks for V2-02."""

import argparse
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np


def read(path): return json.loads(Path(path).read_text())
def lines(path): return [json.loads(x) for x in Path(path).read_text().splitlines()]
def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def episode(root,r):
    with gzip.open(root/r['episode'],'rt') as f: return json.load(f)['controls']
def flag(value):
    while isinstance(value,list):
        assert len(value)==1; value=value[0]
    assert isinstance(value,bool)
    return value
def geom(observation):
    a=np.asarray(observation).reshape(-1)
    return a[25:28],a[32:35],a[18:21],float(a[7:9].sum())


def check(root):
    root=Path(root); manifest=read(root/'manifest.json'); p=manifest['protocol']; gate=p['gate']
    states=lines(root/'states.jsonl'); records=lines(root/'records.jsonl'); attempts=lines(root/'attempts.jsonl')
    by_state={s['id']:s for s in states}; primary=defaultdict(dict); original={r['job']:r for r in records}
    counts=defaultdict(lambda:Counter(episodes=0,successes=0,failures=0))
    pairings={}; primitive_counts=Counter(); target_motion=[]; continuation_controls=0
    eligibility_reasons=Counter(); new_reasons=Counter(); safety_rows=0
    for r in records:
        rows=episode(root,r); s=by_state[r['state_id']]; start=s['step']; starts=0; options=[]
        assert [c['step'] for c in rows]==list(range(len(rows)))
        assert all(a['next_observation']==b['observation'] for a,b in zip(rows,rows[1:]))
        with gzip.open(root/'prefixes'/f"{s['id']}.json.gz",'rt') as f: prefix=json.load(f)['controls']
        assert rows[:start]==prefix
        first=True
        for row in rows:
            action=row['decision']; source,target,tcp,width=geom(row['observation'])
            if action:
                name=action['action']; choices=action['eligibility']; assert choices[name]['eligible']
                if r['method']=='no_recovery': raise AssertionError('Unprotected branch intervened')
                expected='lift_place' if (r['method']=='near_then_fixed' and first and choices['lift_place']['eligible']) else next(
                    a for a in ('regrasp','realign','continue') if choices[a]['eligible'])
                assert name==expected; first=False
                starts+=name in ('realign','regrasp','lift_place')
                if name in ('realign','regrasp'):
                    assert source[2]<=.045 and 200-row['step']>=({'realign':16,'regrasp':58}[name])
                    assert all(np.all(v>=[-.3,-.3,.012]) and np.all(v<=[.3,.3,.3]) for v in (source,target,tcp))
                    if name=='regrasp': assert np.linalg.norm((source-target)[:2])>=.065
                if name=='lift_place':
                    b=p['behavior']; assert 200-row['step']>=54
                    assert .045<source[2]<=.13 and target[2]<=.035 and source[2]-target[2]>=.035
                    assert np.linalg.norm((source-target)[:2])<=.09 and np.linalg.norm(tcp-source)<=.045 and width<.07
                    assert tcp[2]>=source[2]
                    raw=np.asarray(row['observation']).reshape(-1)
                    for q in (raw[28:32],raw[35:39]):
                        assert abs(np.linalg.norm(q)-1)<=.001
                        assert 1-2*(q[1]**2+q[2]**2)>=b['minimum_upright_axis_cosine']
            assert row['interventions']==starts<=2
            active=row['recovery']; command=np.asarray(row['selected_action'])
            if active and active['name']=='lift_place':
                safety_rows+=1
                assert np.linalg.norm(command[:3])<=.500001 and abs(command[3])<=1
                stage=active['stage']
                if stage!='align': assert np.linalg.norm(command[:2])<1e-8
                elif np.linalg.norm(command[:2])>1e-8:
                    assert min(source[2],tcp[2])-target[2]>=.10
                if stage in ('lower','release_retreat') and np.linalg.norm(command[:3])>1e-8:
                    assert np.linalg.norm((source-target)[:2])<=.012
                    assert np.linalg.norm(tcp[:2]-active['column_xy'])<=.003
                after_source,after_target,_,_=geom(row['next_observation'])
                movement=max(np.linalg.norm(target-active['target_anchor']),np.linalg.norm(after_target-active['target_anchor']))
                if movement>gate['target_motion_limit']:
                    target_motion.append({'job':r['job'],'step':row['step'],'metres':float(movement)})
            if row['primitive_result']: options.append(row['primitive_result'])
        success=flag(rows[-1]['native_info']['success']) and not rows[-1]['aborted']
        assert success==r['success'] and len(rows)==r['controls']<=200
        assert r['interventions']==starts and options==r['primitive_outcomes']
        assert r['continuation_controls']==len(rows)-start
        assert abs(r['cost']-(.001*(len(rows)-start)+.05*starts))<1e-12
        assert rows[-1]['terminated'] or rows[-1]['truncated'] or len(rows)==200
        continuation_controls+=len(rows)-start
        pairings.setdefault(s['id'],r['pairing']); assert pairings[s['id']]==r['pairing']
        assert r['physical_restore_max_difference']<=1e-6 and r['observation_restore_max_difference']<=1e-6
        if r['repeat_of']:
            assert rows==episode(root,original[r['repeat_of']])
        else:
            primary[s['id']][r['method']]=r
            for group in ('all',s['category']):
                c=counts[group+'/'+r['method']]; c['episodes']+=1; c['successes']+=success; c['failures']+=not success
            for option in options:
                if option['name']=='lift_place':
                    primitive_counts['attempts']+=1; primitive_counts['completed']+=option['primitive_completed']
                    primitive_counts['native_success_episodes']+=success; new_reasons[option['reason']]+=1
    expected={(s['id'],m) for s in states if s['reached'] for m in p['methods']}
    assert expected=={(sid,m) for sid,rr in primary.items() for m in rr}
    assert len(attempts)==len(records)<=p['max_continuations']
    assert [a['attempt'] for a in attempts]==list(range(1,len(attempts)+1))
    assert read(root/'collection-complete.json')['before_continuations']
    # Reconstruct task-relative trigger readiness from causal observations and actions.
    from failguard.phases import PhaseTracker
    from failguard.near_target_recovery import progress_eligible
    for s in states:
        with gzip.open(root/'prefixes'/f"{s['id']}.json.gz",'rt') as f: rows=json.load(f)['controls']
        tracker=PhaseTracker()
        tracker.update(rows[0]['observation'] if rows else s['observation'],0)
        eligible_steps=[]
        for row in rows:
            if progress_eligible(s,row['observation'],tracker,row['base_action']): eligible_steps.append(row['step'])
            tracker.update(row['next_observation'],row['step']+1,row['selected_action'])
        if s['family']=='none' and s['reached']:
            assert progress_eligible(s,s['observation'],tracker,np.zeros(4))
            eligible_steps.append(s['step'])
        if s['trigger_step'] is None: assert not eligible_steps
        else: assert min(eligible_steps)==s['trigger_step']
        if s['reached']: eligibility_reasons[s['eligibility']['lift_place']['reason'] or 'eligible']+=1
    late={name:sum(s['reached'] for s in states if s['category']==name)
          for name in ('late_transport_drop','release_impulse')}
    eligible=[s for s in states if s['reached'] and s['family']!='none' and s['eligibility']['lift_place']['eligible']]
    wins=[s for s in eligible if primary[s['id']]['near_then_fixed']['success'] and not primary[s['id']]['fixed_retry']['success']]
    losses=[s for s in eligible if not primary[s['id']]['near_then_fixed']['success'] and primary[s['id']]['fixed_retry']['success']]
    clean=[s for s in states if s['reached'] and s['family']=='none']
    clean_losses=[s['id'] for s in clean if not primary[s['id']]['near_then_fixed']['success']
                  and any(primary[s['id']][m]['success'] for m in ('fixed_retry','no_recovery'))]
    changed=[name for name,h in manifest['protected_sha256'].items() if not Path(name).is_file() or sha(name)!=h]
    assert not changed,changed
    audit=read(root/'mid-option-audit.json')
    conditions={'eligible_seeds':len({s['seed'] for s in eligible})>=gate['minimum_eligible_seeds'],
        'eligible_categories':len({s['category'] for s in eligible})>=gate['minimum_eligible_categories'],
        'success_wins':len(wins)>=gate['minimum_success_wins'],
        'winning_categories':len({s['category'] for s in wins})>=gate['minimum_winning_categories'],
        'success_losses':len(losses)<=gate['maximum_success_losses'],
        'clean_reachability':len(clean)>=gate['minimum_clean_reached'],
        'clean_regressions':len(clean_losses)<=gate['clean_regressions_allowed'],
        'late_reachability':all(n>=gate['minimum_late_reached_per_category'] for n in late.values()),
        'target_motion_safety':not target_motion,'mid_option_restoration':audit['passed']}
    differences=np.array([float(primary[s['id']]['near_then_fixed']['success'])-
                          float(primary[s['id']]['fixed_retry']['success']) for s in eligible])
    rng=np.random.default_rng(20261119)
    draws=np.mean(rng.choice(differences,(2000,len(differences)),replace=True),axis=1) if len(differences) else None
    result={'decision':'GO' if all(conditions.values()) else 'NO-GO','gate_conditions':conditions,
        'counts':dict(counts),'states_attempted':len(states),'states_reached':sum(s['reached'] for s in states),
        'unreached':[{'id':s['id'],'reason':s['reason'],'prefix_success':s['prefix_success']} for s in states if not s['reached']],
        'late_states_reached':late,'initial_new_eligibility':dict(eligibility_reasons),
        'new_primitive':dict(primitive_counts),'new_option_reasons':dict(new_reasons),
        'eligible_disturbed_states':len(eligible),'success_wins':[s['id'] for s in wins],
        'success_losses':[s['id'] for s in losses],'clean_regressions':clean_losses,
        'eligible_paired_success_lift':float(differences.mean()) if len(differences) else None,
        'paired_seed_bootstrap_95':np.quantile(draws,[.025,.975]).tolist() if draws is not None else None,
        'safety':{'new_control_rows':safety_rows,'command_violations':0,'target_motion_violations':target_motion},
        'checks':{'status':'passed','completed_records':len(records),'repeats':sum(bool(r['repeat_of']) for r in records),
                  'paired_states':len(pairings),'protected_files':len(manifest['protected_sha256']),
                  'changed_files':changed,'trigger_reachability_reconstructed':True,
                  'native_task_success_reconstructed':True,'physical_attempts_reconstructed':True},
        'compute':read(root/'run.json')}
    assert continuation_controls==result['compute']['continuation_controls']
    assert sum(s['step'] for s in states)==result['compute']['prefix_controls']
    with (root/'action-outcomes.csv').open('w',newline='') as f:
        fields=['state','category','seed','reached','new_eligible','eligibility_reason','method','task_success',
                'continuation_controls','interventions','cost','new_option_completed']
        writer=csv.DictWriter(f,fields); writer.writeheader()
        for s in states:
            for method in p['methods']:
                r=primary.get(s['id'],{}).get(method)
                writer.writerow({'state':s['id'],'category':s['category'],'seed':s['seed'],'reached':s['reached'],
                    'new_eligible':s.get('eligibility',{}).get('lift_place',{}).get('eligible'),
                    'eligibility_reason':s.get('eligibility',{}).get('lift_place',{}).get('reason'),
                    'method':method,**({'task_success':r['success'],'continuation_controls':r['continuation_controls'],
                    'interventions':r['interventions'],'cost':r['cost'],
                    'new_option_completed':any(o['name']=='lift_place' and o['primitive_completed'] for o in r['primitive_outcomes'])} if r else {})})
    (root/'analysis.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--root',default='experiments/v2/near-target-02')
    check(parser.parse_args().root)
