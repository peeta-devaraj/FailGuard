"""Independent raw-outcome and causal-history reconstruction for V2-05."""

import argparse
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np

from failguard.opportunity_window import (EVENTS, PHYSICAL, disturbance_complete, metric_interval,
                                          paired_interval, physical_history, timing_summary)


def read(path): return json.loads(Path(path).read_text())
def lines(path): return [json.loads(x) for x in Path(path).read_text().splitlines()]
def load(root,path):
    with gzip.open(root/path,'rt') as f:return json.load(f)
def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()
def flag(x):
    while isinstance(x,list):
        assert len(x)==1;x=x[0]
    assert isinstance(x,bool)
    return x
def protected(manifest):
    changes=[p for p,h in manifest['protected_sha256'].items() if not Path(p).is_file() or sha(p)!=h]
    assert not changes,changes
    return len(manifest['protected_sha256'])


def feasibility(root):
    root=Path(root); folder=root/'feasibility'; manifest=read(folder/'manifest.json'); p=manifest['protocol']
    receipt=read(folder/'receipt.json'); assert receipt['status']=='PASS'
    for sid in p['feasibility']['states']:
        a=load(folder,f'{sid}--0.json.gz'); b=load(folder,f'{sid}--1.json.gz')
        assert a==b and all(not r['disturbance_event'] and r['interventions']==0 for r in a['controls'])
        records=[r for r in receipt['records'] if r['state_id']==sid]
        assert all(r['branch_step']>=r['completed_disturbance_step'] and r['physical_restore_max_difference']<=1e-6 for r in records)
    assert receipt['actual_controls']<=80 and receipt['fresh_scenarios_executed']==0
    xml=ET.parse('experiments/v2/opportunity-window-05-tests.xml').getroot(); suites=list(xml.iter('testsuite'))
    assert all(int(s.get('errors','0'))==int(s.get('failures','0'))==0 for s in suites)
    result={'status':'PASS','protected_files':protected(manifest),'actual_controls':receipt['actual_controls'],
            'tests':sum(int(s.get('tests','0')) for s in suites),'exact_saved_state_pairs':2,
            'identical_unprotected_histories':True,'full_disturbances_completed_before_branch':True}
    (folder/'checks.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))


def results(root):
    root=Path(root); folder=root/'experiment'; manifest=read(folder/'manifest.json'); p=manifest['protocol']['experiment']
    records=lines(folder/'records.jsonl'); states=lines(folder/'states.jsonl'); attempts=lines(folder/'attempts.jsonl')
    primary=[r for r in records if not r['repeat']]; by_method={m:{r['id']:r for r in primary if r['method']==m} for m in p['methods']}
    assert len(records)==len(attempts)==256 and len(primary)==252 and len(states)==36
    assert all(len(rs)==36 for rs in by_method.values())
    baselines=by_method['no_recovery']; reference_rows={}; state_by_id={s['id']:s for s in states}
    starts={}; history_checks=0; completed_physical=0; total_continuations=0
    for r in records:
        entry=state_by_id[r['id']]; data=load(folder,r['episode']); rows=data['controls']
        assert [x['step'] for x in rows]==list(range(len(rows)))
        assert all(a['next_observation']==b['observation'] for a,b in zip(rows,rows[1:]))
        prefix=load(folder,f"prefixes/{r['id']}.json.gz")['controls']
        assert rows[:r['branch_step']]==prefix
        if r['id'] not in reference_rows:
            reference_rows[r['id']]=load(folder,baselines[r['id']]['episode'])['controls']
        ref=reference_rows[r['id']]; starts.setdefault(r['id'],r['start_components'])
        assert starts[r['id']]==r['start_components'] and r['physical_restore_max_difference']<=1e-6
        assert r['experiment']['disturbances']==baselines[r['id']]['experiment']['disturbances']
        assert all(not x['disturbance_event'] for x in rows[r['branch_step']:])
        if r['anchor'] is not None:
            assert r['anchor']==disturbance_complete(r['experiment']['config'],r['disturbance_onset'])
            assert r['branch_step']==r['anchor']
        else: assert r['continuation_controls']==0 and r['activation_step'] is None
        physical=[]; decisions=[]; outcomes=[]; count=0
        for x in rows:
            d=x['decision']
            if d:
                choices=d['eligibility']; action=d['action']; assert choices[action]['eligible']
                assert action==next(a for a in ('regrasp','realign','continue') if choices[a]['eligible'])
                decisions.append(x['step'])
                if action in PHYSICAL:
                    physical.append((x['step'],action));count+=1
                    a=np.asarray(x['observation']).reshape(-1)
                    assert a[27]<=.045 and 200-x['step']>=({'realign':16,'regrasp':58}[action])
                    if action=='regrasp': assert np.linalg.norm(a[25:27]-a[32:34])>=.065
            assert x['interventions']==count<=2
            if x['recovery'] and x['recovery']['name'] in PHYSICAL:
                assert np.linalg.norm(x['selected_action'][:3])<=.500001
            if x['primitive_result']: outcomes.append(x['primitive_result'])
        first=physical[0][0] if physical else None
        end_before=first if first is not None else len(rows)
        for t in range(r['branch_step'],end_before):
            assert physical_history(rows[t])==physical_history(ref[t]);history_checks+=1
        if r['method']=='no_recovery': assert not decisions
        expected=None
        if r['anchor'] is not None:
            if r['method'].startswith('delay_'):
                scheduled=r['anchor']+int(r['method'].removeprefix('delay_'))
                expected=scheduled if scheduled<len(ref) else None
            elif r['method']=='detector_anchor':
                emitted=[x['step'] for x in ref if x['scores']['alert_active']]
                expected=max(r['anchor'],min(emitted)) if emitted else None
        assert r['activation_step']==expected==(decisions[0] if decisions else None)
        assert r['first_physical_step']==first and r['interventions']==len(physical)
        assert r['primitive_outcomes']==outcomes
        native=flag(rows[-1]['native_info']['success']) and not rows[-1]['aborted']
        assert r['success']==native and r['controls']==len(rows)<=200
        assert r['continuation_controls']==len(rows)-r['branch_step']
        assert abs(r['cost']-(.001*len(rows)+.05*len(physical)))<1e-12
        assert r['natural_termination_before_activation']==(expected is None and rows[-1]['terminated'])
        assert r['horizon_before_activation']==(expected is None and rows[-1]['truncated'])
        if expected is not None:
            eligible=rows[expected]['decision']['eligibility']
            assert r['activation_eligibility']==eligible
            assert r['activation_physical_eligible']==any(eligible[a]['eligible'] for a in PHYSICAL)
        else: assert r['activation_physical_eligible'] is None
        if r['repeat']:
            original=by_method[r['method']][r['id']]
            assert rows==load(folder,original['episode'])['controls']
        total_continuations+=r['continuation_controls']
        completed_physical+=sum(o['name'] in PHYSICAL and o['primitive_completed'] for o in outcomes)
    prefix_controls=sum(s['branch_step'] for s in states)
    run=read(folder/'run.json');assert prefix_controls+total_continuations==run['actual_controls']<=58400
    assert run['prefix_controls']==prefix_controls and run['continuations']==256
    u=p['uncertainty']; kwargs={'samples':u['bootstrap_samples'],'seed':u['seed']}
    method_summary={}; stratified={}; timing={k:timing_summary(v) for k,v in baselines.items()}
    for method,rs in by_method.items():
        values=[]
        for r in rs.values():
            values.append({**r,'success_rate':float(r['success']),
                'completion_controls':r['controls'] if r['success'] else None,
                'activation_eligibility_rate':float(r['activation_physical_eligible']) if r['activation_physical_eligible'] is not None else None})
        method_summary[method]={'cases':36,'successes':sum(r['success'] for r in values),
            'failures':sum(not r['success'] for r in values),
            'success':metric_interval(values,'success_rate',**kwargs),
            'interventions':metric_interval(values,'interventions',**kwargs),
            'controls':metric_interval(values,'controls',**kwargs),'cost':metric_interval(values,'cost',**kwargs),
            'success_completion_controls':metric_interval(values,'completion_controls',**kwargs),
            'activation_physical_eligibility':metric_interval(values,'activation_eligibility_rate',**kwargs),
            'not_activated':sum(r['activation_step'] is None for r in values),
            'natural_termination_before_activation':sum(r['natural_termination_before_activation'] for r in values),
            'horizon_before_activation':sum(r['horizon_before_activation'] for r in values),
            'never_physical':sum(r['first_physical_step'] is None for r in values),
            'physical_attempts':sum(r['interventions'] for r in values),
            'physical_options_completed':sum(o['name'] in PHYSICAL and o['primitive_completed'] for r in values for o in r['primitive_outcomes'])}
        for family in p['families']:
            for severity in ('all',*p['severities']):
                selected=[r for r in values if r['family']==family and (severity=='all' or r['severity']==severity)]
                stratified[f'{method}/{family}/{severity}']={'cases':len(selected),'successes':sum(r['success'] for r in selected),
                    'success_interval':metric_interval(selected,'success_rate',**kwargs)}
    zero=by_method['delay_0']; late=by_method['delay_20']; detector=by_method['detector_anchor']
    uncensored=[k for k,r in baselines.items() if r['anchor'] is not None and
                (timing[k]['first_alert'] is None or timing[k]['first_alert']>=r['anchor'])]
    headroom=paired_interval(zero,detector,uncensored,**kwargs)
    wins=[k for k in uncensored if zero[k]['success'] and not detector[k]['success']]
    losses=[k for k in uncensored if detector[k]['success'] and not zero[k]['success']]
    physical_wins=[k for k in wins if not baselines[k]['success'] and timing[k]['physical_onset'] is not None
                   and (timing[k]['first_alert'] is None or timing[k]['first_alert']>=timing[k]['physical_onset'])
                   and zero[k]['first_physical_step'] is not None and
                   (detector[k]['first_physical_step'] is None or zero[k]['first_physical_step']<detector[k]['first_physical_step'])]
    go=(headroom['seed_groups']>=4 and headroom['lift'] is not None and headroom['lift']>=.10
        and headroom['interval_95'][0]>0 and len({zero[k]['seed'] for k in wins})>=2 and len(physical_wins)>=2)
    recovery=defaultdict(lambda:Counter(attempts=0,successes=0,confirmed_attempts=0,confirmed_successes=0))
    windows=[]; detail=[]
    for k,ref in baselines.items():
        pattern=[bool(by_method[f'delay_{d}'][k]['success']) for d in p['delays']]
        windows.append({'case_id':k,'seed':ref['seed'],'family':ref['family'],'severity':ref['severity'],
            'success_by_delay':pattern,'success_at_largest_delay':pattern[-1],
            'late_success_after_early_failure':any(not pattern[i] and any(pattern[i+1:]) for i in range(len(pattern)-1)),
            'timing':timing[k]})
        for method,rs in by_method.items():
            r=rs[k]; first=r['first_physical_step']; onset=timing[k]['physical_onset']
            post_onset=first is not None and onset is not None and first>=onset
            confirmed=first is not None and any(e['type'] in EVENTS and e['confirmation_frame']<=first
                        for e in r['experiment']['failure_events'])
            if method!='no_recovery' and not ref['success'] and onset is not None and post_onset:
                c=recovery[method+'/'+r['family']];c['attempts']+=1;c['successes']+=r['success']
                c['confirmed_attempts']+=confirmed;c['confirmed_successes']+=confirmed and r['success']
            detail.append({'case_id':k,'seed':r['seed'],'family':r['family'],'severity':r['severity'],'method':method,
                'success':r['success'],'anchor':r['anchor'],'disturbance_onset':r['disturbance_onset'],
                'activation':r['activation_step'],'initial_physical_eligibility':r['activation_physical_eligible'],
                'first_physical':first,'physical_onset':onset,'post_retrospective_onset':post_onset,
                'confirmed_failure_before_physical':confirmed,'controls':r['controls'],'interventions':r['interventions'],
                'cost':r['cost'],'predictive_lead':timing[k]['predictive_lead_controls'],
                'reactive_latency':timing[k]['reactive_latency_controls']})
    preserved=protected(manifest)
    output={'status':'passed','research_decision':'GO' if go else 'NO-GO','method_summary':method_summary,
        'stratified':stratified,'primary_contrasts':{
            'immediate_minus_delay20':paired_interval(zero,late,**kwargs),
            'immediate_minus_no_recovery':paired_interval(zero,baselines,**kwargs),
            'uncensored_immediate_minus_detector':headroom},
        'detector_timing_headroom':{'uncensored_cases':len(uncensored),'wins':wins,'losses':losses,
            'reactive_physical_failure_wins':physical_wins,'clipped_prefix_alert_cases':36-len(uncensored)-sum(r['anchor'] is None for r in states)},
        'post_onset_recovery':dict(recovery),'windows':windows,
        'unreached_or_terminal_prefixes':[s for s in states if s['anchor'] is None],
        'checks':{'records':256,'primary':252,'repeats':4,'preserved_files':preserved,'changed_files':[],
            'identical_physical_prefix_rows_checked':history_checks,'native_outcomes_reconstructed':True,
            'disturbance_execution_identical':True,'all_scheduled_cases_retained':True},'compute':run,
        'qualification':'Matched post-disturbance diagnostic. Delay zero is not necessarily pre-failure. Continue-option eligibility can make actual intervention timing nonmonotonic. No predictive or deployed-detector efficacy claim.'}
    (folder/'analysis.json').write_text(json.dumps(output,indent=2)+'\n')
    with (folder/'episode-metrics.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,list(detail[0]));writer.writeheader();writer.writerows(detail)
    print(json.dumps({'research_decision':output['research_decision'],
        'successes':{k:v['successes'] for k,v in method_summary.items()},'contrasts':output['primary_contrasts'],
        'checks':output['checks'],'compute':run},indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('command',choices=('feasibility','results'))
    parser.add_argument('--root',default='experiments/v2/opportunity-window-05');args=parser.parse_args()
    if args.command=='feasibility':feasibility(args.root)
    else:results(args.root)
