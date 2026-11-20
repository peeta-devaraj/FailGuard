"""Read-only trace integrity and report measurements for the completed V2-05 run."""

from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import statistics

import numpy as np


ROOT = Path('experiments/v2/opportunity-window-05/experiment')


def distribution(values):
    return {'n':len(values), 'min':min(values) if values else None,
            'median':statistics.median(values) if values else None,
            'max':max(values) if values else None}


def main():
    analysis=json.loads((ROOT/'analysis.json').read_text())
    records=[json.loads(x) for x in (ROOT/'records.jsonl').read_text().splitlines()]
    primary=[r for r in records if not r['repeat']]
    failures=[]; hashes=0; native_checks=0; reference={}
    for r in records:
        with gzip.open(ROOT/r['episode'],'rt') as f: rows=json.load(f)['controls']
        actual=hashlib.sha256(json.dumps(rows,sort_keys=True,allow_nan=False).encode()).hexdigest()
        assert actual==r['trace_sha256'];hashes+=1
        native=rows[-1]['native_info']['success']
        while isinstance(native,list): native=native[0]
        assert r['success']==(native and not rows[-1]['aborted']);native_checks+=1
        if r['method']=='no_recovery' and not r['repeat']:reference[r['id']]=rows
        if not r['repeat'] and not r['success'] and r['method']!='no_recovery':
            failures.append({k:r[k] for k in ('id','method','activation_step','first_physical_step','controls')} |
                {'physical_options':[{k:o[k] for k in ('name','start_step','end_step','primitive_completed','reason')}
                    for o in r['primitive_outcomes'] if o['name'] in ('realign','regrasp')],
                 'activation_reasons':{k:v['reason'] for k,v in (r['activation_eligibility'] or {}).items()}})

    # Vectorized recomputation uses seed-level sufficient statistics, rather than
    # the metric helper used by the experiment checker.
    methods={m:{r['id']:r for r in primary if r['method']==m} for m in analysis['method_summary']}
    timings={w['case_id']:w['timing'] for w in analysis['windows']}
    uncensored=[k for k,r in methods['no_recovery'].items() if r['anchor'] is not None and
        (timings[k]['first_alert'] is None or timings[k]['first_alert']>=r['anchor'])]
    contrasts={}
    for name,other,ids in (
        ('immediate_minus_delay20','delay_20',list(methods['delay_0'])),
        ('immediate_minus_no_recovery','no_recovery',list(methods['delay_0'])),
        ('uncensored_immediate_minus_detector','detector_anchor',uncensored)):
        seeds=sorted({methods['delay_0'][k]['seed'] for k in ids})
        counts=np.array([sum(methods['delay_0'][k]['seed']==s for k in ids) for s in seeds])
        gains=np.array([sum(int(methods['delay_0'][k]['success'])-int(methods[other][k]['success'])
                          for k in ids if methods['delay_0'][k]['seed']==s) for s in seeds])
        indexes=np.random.default_rng(20261119).integers(0,len(seeds),(2000,len(seeds)))
        draws=gains[indexes].sum(axis=1)/counts[indexes].sum(axis=1)
        estimate=float(gains.sum()/counts.sum());ci=np.quantile(draws,[.025,.975]).tolist()
        assert np.allclose(ci,analysis['primary_contrasts'][name]['interval_95'])
        assert np.isclose(estimate,analysis['primary_contrasts'][name]['lift'])
        contrasts[name]={'lift':estimate,'interval_95':ci,'seed_net_wins':gains.tolist()}

    timing={}
    for family in ('source_impulse','grasp_disruption'):
        selected=[w['timing'] for w in analysis['windows'] if w['family']==family]
        onset=[t for t in selected if t['physical_onset'] is not None]
        first_reactive=[t['first_alert']-t['physical_onset'] for t in onset
                        if t['first_alert'] is not None and t['first_alert']>=t['physical_onset']]
        timing[family]={'cases':len(selected),'physical_event_cases':len(onset),
            'no_alert_cases':sum(t['no_alert'] for t in selected),
            'physical_event_cases_without_alert':sum(t['no_alert'] for t in onset),
            'predictive_lead':distribution([t['predictive_lead_controls'] for t in onset
                                           if t['predictive_lead_controls'] is not None]),
            'first_alert_reactive_latency':distribution(first_reactive),
            'first_post_onset_alert_latency':distribution([t['reactive_latency_controls'] for t in onset
                                            if t['reactive_latency_controls'] is not None]),
            'events':dict(Counter(e['type'] for t in selected for e in t['physical_events']))}
    baselines=methods['no_recovery']
    for family in timing:
        timing[family]['baseline_failed_physical_event_cases']=sum(not r['success'] and
            timings[k]['physical_onset'] is not None for k,r in baselines.items() if r['family']==family)

    # The reported transient eligibility example is reconstructed from causal
    # reference observations using the original frozen eligibility function.
    from failguard.recovery import RecoveryExecutor
    executor=RecoveryExecutor(json.loads(Path('configs/recovery_v1.json').read_text()))
    timelines={}
    for sid in ('window-213000-source_impulse-medium','window-213004-grasp_disruption-low',
                'window-213002-grasp_disruption-medium'):
        rows=reference[sid]; timeline=[]
        for row in rows:
            eligibility=executor.eligibility(np.array(row['observation']),row['step'])
            if row['step']>=baselines[sid]['anchor']:
                timeline.append({'step':row['step'],'source_z':np.array(row['observation']).reshape(-1)[27],
                    'eligible':[a for a in ('realign','regrasp') if eligibility[a]['eligible']],
                    'reasons':{a:eligibility[a]['reason'] for a in ('realign','regrasp')}})
        timelines[sid]={'reference_physical_eligibility':timeline,
            'branches':[{k:r[k] for k in ('method','success','activation_step','first_physical_step','controls','interventions')}
                        for r in primary if r['id']==sid]}
    states=[json.loads(x) for x in (ROOT/'states.jsonl').read_text().splitlines()]
    seeds=sorted({s['seed'] for s in states})
    initial={str(s):sorted({r['initial_physical_sha256'] for r in states if r['seed']==s}) for s in seeds}
    assert all(len(v)==1 for v in initial.values()) and len({v[0] for v in initial.values()})==6
    result={'status':'PASS','trace_hashes_verified':hashes,'native_outcomes_verified':native_checks,
        'independent_vectorized_bootstrap':contrasts,'timing':timing,'failures':failures,
        'initial_physical_hashes_by_seed':initial,'diagnostic_timelines':timelines,
        'timing_note':'An alert before retrospective physical onset can be reactive to the earlier disturbance. A later emitted alert after onset is separate from first-alert detection latency.'}
    (ROOT/'report-measurements.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:result[k] for k in ('status','trace_hashes_verified','native_outcomes_verified','timing','failures')},indent=2))


if __name__=='__main__':main()
