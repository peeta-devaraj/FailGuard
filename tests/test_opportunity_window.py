from copy import deepcopy
import json
from pathlib import Path

import pytest

from failguard.opportunity_window import (activation_due, disturbance_complete, effective_snapshot,
    metric_interval, paired_interval, physical_history, timing_summary)
from failguard.recovery import RecoveryExecutor, RecoverySession


def test_anchor_waits_for_complete_override_and_preserves_unreached_cases():
    cfg={'family':'grasp_disruption','severity':'high','disruption_steps':[1,2,3]}
    assert disturbance_complete(cfg,40)==43
    assert disturbance_complete(cfg,None) is None
    cfg['family']='source_impulse'
    assert disturbance_complete(cfg,40)==41


def test_delays_are_absolute_controls_after_anchor_without_clock_reset():
    assert activation_due('delay_0',43,43,False)
    assert not activation_due('delay_20',62,43,True)
    assert activation_due('delay_20',63,43,False)
    assert not activation_due('delay_0',200,None,True)
    assert not activation_due('no_recovery',70,43,True)


def test_detector_activation_is_causal_and_prefix_alert_is_explicitly_clipped():
    assert not activation_due('detector_anchor',43,43,False)
    assert activation_due('detector_anchor',43,43,True)
    assert not activation_due('detector_anchor',200,None,True)


def test_frozen_rule_keeps_continue_interval_when_physical_action_is_ineligible():
    e=RecoveryExecutor(json.loads(Path('configs/recovery_v1.json').read_text()))
    # Raised source cannot use the old physical options. No new wait strategy.
    import numpy as np
    obs=np.zeros((1,48));obs[0,18:21]=[0,0,.1];obs[0,25:28]=[0,0,.08];obs[0,32:35]=[.1,0,.02]
    choices=e.eligibility(obs,80)
    assert not choices['realign']['eligible'] and not choices['regrasp']['eligible']
    assert RecoverySession(None,e).choose('fixed_retry',choices)=='continue'
    e.next_step=80;e.start('continue',obs,80,'test')
    result=None
    for t in range(80,90):result=e.after_step(obs,t)
    assert result['duration']==10 and e.interventions==0 and not result['return_to_policy']


def snapshot_state():
    return {'physical_state':{'x':[1,2]},'controller_state':{'target':[3,4]},'monitor_state':{'frame':9},
            'numpy_rng':[1,2,3],'policy_state':{'base':{'pending':[5,6]},'selector_rng':[7],
                'executor':{'interventions':0,'active':None,'completed':[]}}}


def test_effective_state_ignores_only_virtual_option_bookkeeping():
    a=snapshot_state();b=deepcopy(a)
    b['policy_state']['executor'].update(active={'name':'continue'},completed=[{'name':'continue'}])
    assert effective_snapshot(a)==effective_snapshot(b)
    assert 'executor' in a['policy_state']
    b['policy_state']['base']['pending'][0]=8
    assert effective_snapshot(a)!=effective_snapshot(b)
    b=snapshot_state();b['controller_state']['target'][0]=8
    assert effective_snapshot(a)!=effective_snapshot(b)


def test_state_signature_cannot_hide_physical_recovery():
    a=snapshot_state();a['policy_state']['executor']['interventions']=1
    with pytest.raises(ValueError):effective_snapshot(a)


def test_terminal_before_activation_and_ineligible_episodes_stay_in_success_denominator():
    a={'ended':{'seed':1,'success':True,'activation_step':None},
       'ineligible':{'seed':2,'success':False,'activation_physical_eligible':False}}
    b={k:{'seed':r['seed'],'success':False} for k,r in a.items()}
    result=paired_interval(a,b,samples=100)
    assert result['cases']==2 and result['lift']==.5
    with pytest.raises(ValueError):paired_interval(a,{'ended':b['ended']})


def test_conditional_intervals_count_undefined_draws_without_relabeling_failures():
    result=metric_interval([{'seed':1,'completion':None},{'seed':2,'completion':100}],
                           'completion',samples=1000,seed=1)
    assert result['cases']==2 and result['denominator']==1 and result['mean']==100
    assert 0<result['defined_draws']<1000


def test_predictive_lead_and_reactive_latency_are_separate_metrics():
    r={'alerts':[18,25],'disturbance_onset':10,'experiment':{'failure_events':[
        {'type':'object_drop','onset_frame':20,'confirmation_frame':23}],'unconfirmed_at_end':{}}}
    t=timing_summary(r)
    assert t['predictive_lead_controls']==2 and t['reactive_latency_controls']==5
    r['alerts']=[22];t=timing_summary(r)
    assert t['predictive_lead_controls'] is None and t['reactive_latency_controls']==2


def test_physical_history_keeps_causal_signals_and_commands_but_not_virtual_options():
    keys=('step','observation','base_action','selected_action','executed_action','next_observation',
          'scores','success','terminated','truncated','native_info','failure_event','disturbance_event')
    a={k:k for k in keys};b={**a,'decision':'continue','recovery':'virtual'}
    assert physical_history(a)==physical_history(b)
    b['executed_action']='different'
    assert physical_history(a)!=physical_history(b)


def test_preregistered_matrix_is_fresh_fixed_and_bounded():
    p=json.loads(Path('configs/v2_opportunity_window.json').read_text());e=p['experiment']
    assert len(e['seeds'])*len(e['families'])*len(e['severities'])==36
    assert all(213000<=s<214000 for s in e['seeds'])
    assert e['delays']==[0,2,5,10,20] and 36*len(e['methods'])==252
    assert 36*200+252*200+4*200==e['maximum_controls']
