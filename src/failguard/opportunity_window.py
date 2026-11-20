"""Pure timing/accounting rules for the V2-05 diagnostic delay experiment."""

from collections import defaultdict
import numpy as np

PHYSICAL=('realign','regrasp')
EVENTS=('grasp_failure','object_drop','placement_failure')


def disturbance_complete(config,onset):
    if onset is None: return None
    if config['family']=='source_impulse': return onset+1
    if config['family']=='grasp_disruption':
        return onset+config['disruption_steps'][('low','medium','high').index(config['severity'])]
    raise ValueError('This pilot requires a physical disturbance')


def activation_due(method,step,anchor,alert_seen):
    if anchor is None or method=='no_recovery': return False
    if method=='detector_anchor': return bool(alert_seen)
    if not method.startswith('delay_'): raise ValueError('Unknown window comparator')
    return step>=anchor+int(method.removeprefix('delay_'))


def physical_history(row):
    return {k:row[k] for k in ('step','observation','base_action','selected_action','executed_action',
            'next_observation','scores','success','terminated','truncated','native_info',
            'failure_event','disturbance_event')}


def effective_snapshot(state):
    """Ignore only nonphysical continue-option metadata before a first attempt."""
    from copy import deepcopy
    result=deepcopy(state)
    policy=result['policy_state']
    if policy['executor']['interventions']!=0:
        raise ValueError('Effective unprotected signature used after physical recovery')
    policy.pop('executor')
    return result


def paired_interval(a,b,case_ids=None,samples=2000,seed=20261119):
    if set(a)!=set(b): raise ValueError('Unmatched case denominators')
    ids=sorted(a if case_ids is None else case_ids)
    groups=defaultdict(list)
    for key in ids:
        if a[key]['seed']!=b[key]['seed']: raise ValueError('Mismatched environment seed')
        groups[a[key]['seed']].append(float(a[key]['success'])-float(b[key]['success']))
    if not groups: return {'cases':0,'seed_groups':0,'lift':None,'interval_95':None}
    seeds=sorted(groups); rng=np.random.default_rng(seed); draws=[]
    for _ in range(samples):
        values=[v for s in rng.choice(seeds,len(seeds),replace=True) for v in groups[int(s)]]
        draws.append(float(np.mean(values)))
    return {'cases':len(ids),'seed_groups':len(seeds),'lift':float(np.mean([v for vs in groups.values() for v in vs])),
            'interval_95':np.quantile(draws,[.025,.975]).tolist(),'bootstrap_draws':samples}


def timing_summary(reference):
    alerts=reference['alerts']; onset=reference['disturbance_onset']
    events=[e for e in reference['experiment']['failure_events'] if e['type'] in EVENTS]
    first=min((e['onset_frame'] for e in events),default=None)
    after_disturbance=[t for t in alerts if onset is not None and t>=onset]
    predictive=[t for t in after_disturbance if first is not None and t<first]
    reactive=[t for t in alerts if first is not None and t>=first]
    return {'physical_onset':first,'physical_events':events,'first_alert':min(alerts) if alerts else None,
            'first_post_disturbance_alert':min(after_disturbance) if after_disturbance else None,
            'predictive_lead_controls':first-min(predictive) if predictive else None,
            'reactive_latency_controls':min(reactive)-first if reactive else None,
            'no_alert':not alerts,'unconfirmed':reference['experiment']['unconfirmed_at_end']}


def metric_interval(records,field,samples=2000,seed=20261119):
    groups=defaultdict(list)
    for r in records: groups[r['seed']].append(r.get(field))
    finite=[v for vs in groups.values() for v in vs if v is not None]
    seeds=sorted(groups); rng=np.random.default_rng(seed); draws=[]
    for _ in range(samples):
        values=[v for s in rng.choice(seeds,len(seeds),replace=True) for v in groups[int(s)] if v is not None]
        if values: draws.append(float(np.mean(values)))
    return {'mean':float(np.mean(finite)) if finite else None,'denominator':len(finite),'cases':len(records),
            'interval_95':np.quantile(draws,[.025,.975]).tolist() if draws else None,
            'defined_draws':len(draws),'requested_draws':samples,'seed_groups':len(seeds)}
