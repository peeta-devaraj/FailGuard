from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from failguard.decision_pilot import (analyze, causal_summary, geometry_selected, outcome,
                                     rule_action, trigger_eligible, validate_protocol, verify_pairing)
from failguard.recovery import RecoveryExecutor


def protocol():
    return json.loads(Path('configs/v2_decision_pilot.json').read_text())


def observation(source=(.1,0,.02), target=(-.05,0,.02), tcp=(.1,0,.07), width=.08):
    obs=np.zeros((1,48),dtype=np.float32)
    obs[0,7:9]=width/2; obs[0,18:21]=tcp; obs[0,25:28]=source; obs[0,32:35]=target
    return obs


def test_partition_and_caps_reject_v1_overlap_and_unbounded_runs():
    p=protocol(); validate_protocol(p)
    with pytest.raises(ValueError): validate_protocol(p,{210000})
    for key,value in (('max_states',32),('max_continuations',129),('budget',201)):
        p=protocol(); p[key]=value
        with pytest.raises(ValueError): validate_protocol(p)
    p=protocol(); p['categories'][0]['seeds'][0]=70000
    with pytest.raises(ValueError): validate_protocol(p)


@pytest.mark.parametrize('component',['physical','controller','monitor','policy','rng','cached_prediction'])
def test_pairing_rejects_every_restored_component_drift(component):
    original={k:'same' for k in ('physical','controller','monitor','policy','rng','cached_prediction')}
    verify_pairing(original,deepcopy(original))
    changed=deepcopy(original); changed[component]='different'
    with pytest.raises(ValueError): verify_pairing(original,changed)


def test_budget_rule_uses_real_eligibility_and_never_extends_horizon():
    config=json.loads(Path('configs/recovery_v1.json').read_text()); e=RecoveryExecutor(config)
    obs=observation()
    assert rule_action('fixed_retry',e.eligibility(obs,100),100)=='regrasp'
    assert rule_action('budget_aware',e.eligibility(obs,120),120)=='continue'
    assert not e.eligibility(obs,143)['regrasp']['eligible']
    assert rule_action('fixed_retry',e.eligibility(obs,190),190)=='continue'


def test_abort_and_primitive_completion_are_not_task_completion():
    rows=[{'success':True,'interventions':1}]
    primitive={'name':'realign','primitive_completed':True,'reason':'retracted_open'}
    result=outcome(rows,0,[primitive],True)
    assert result['success'] is False and result['end_cause']=='abort'
    assert result['primitive_completed']==1 and result['cost']==pytest.approx(.051)
    rows[0]['success']=False
    assert not outcome(rows,0,[primitive],False)['success']


def test_state_selection_and_features_use_causal_geometry_only():
    p=protocol(); obs=observation(source=(.04,0,.08),target=(.02,0,.02),tcp=(.04,0,.09),width=.05)
    phases=SimpleNamespace(ever_held=True,holding_frames=3,phase='alignment')
    near=p['categories'][3]; late=p['categories'][2]
    assert trigger_eligible(near,obs,phases,80)
    assert not trigger_eligible(late,obs,phases,99)
    assert trigger_eligible(late,obs,phases,100)
    scores={'monitor_phase':'alignment','detector_scores':{'combined':1.2}}
    features=causal_summary(obs,scores,108)
    assert features['remaining_controls']==92
    assert not {'success','seed','category','failure_event'} & features.keys()
    assert geometry_selected(observation(source=(.04,0,.02),target=(-.04,0,.02)),p['geometry_selection'])


def synthetic(reverse=True):
    states=[]; records=[]
    for category in ('grasp_disruption','source_displacement'):
        for i in range(3):
            sid=f'{category}-{i}'; states.append({'id':sid,'category':category,'seed':i,'reached':True})
            for action in ('continue','realign','regrasp'):
                winner='continue' if category=='grasp_disruption' or not reverse else 'regrasp'
                records.append({'state_id':sid,'method':action,'success':action==winner,
                                'cost':.1,'continuation_controls':100})
    return states,records


def test_go_requires_repeated_success_ranking_reversal_not_one_dominant_action():
    p=protocol(); states,records=synthetic()
    assert analyze(p,states,records)['decision']=='GO'
    states,records=synthetic(False)
    assert analyze(p,states,records)['decision']=='NO-GO'
    records[0]['success']=False
    assert analyze(p,states,records)['decision']=='NO-GO'


def test_cost_only_differences_and_unreached_states_cannot_pass_gate():
    states,records=synthetic()
    for r in records:
        r['success']=True; r['cost']=.01 if r['method']=='continue' else .2
    states.append({'id':'unreached','category':'late_failure','seed':99,'reached':False})
    result=analyze(protocol(),states,records)
    assert result['decision']=='NO-GO'
    assert result['categories'][0]['comparisons'][0]['cost_wins_a']==3
    assert result['methods']['abort']['eligible_states']==0
