import json
from pathlib import Path
import numpy as np
import pytest
from failguard.recovery import RecoveryExecutor, RecoverySession


def obs(source=(0,0,.02),tcp=(0,0,.04),width=.08):
    value=np.zeros(48,dtype=np.float32); value[7:9]=width/2
    value[18:21]=tcp; value[25:28]=source; value[32:35]=(.15,.15,.02)
    return value


def executor(): return RecoveryExecutor(json.loads(Path('configs/recovery_v1.json').read_text()))


def test_eligibility_reachability_collision_and_remaining_budget():
    e=executor()
    assert e.eligibility(obs(),0)['regrasp']['eligible']
    assert not e.eligibility(obs(source=(1,0,.02)),0)['realign']['eligible']
    assert not e.eligibility(obs(source=(.15,.15,.02)),0)['regrasp']['eligible']
    assert not e.eligibility(obs(),143)['regrasp']['eligible']
    assert e.eligibility(obs(),199)['abort']['eligible']
    assert not e.eligibility(obs(),200)['continue']['eligible']
    with pytest.raises(ValueError): e.start('regrasp',obs(),199,'test')


def test_realign_bounds_completion_duration_and_policy_return():
    e=executor(); e.start('realign',obs(),0,'detector')
    for t in range(16):
        command=e.command(obs(),np.zeros(4),t)
        assert np.linalg.norm(command[:3])<=.500001 and command[-1]==1
        result=e.after_step(obs(tcp=(0,0,.16)),t)
    assert result['primitive_completed'] and result['duration']==16 and result['return_to_policy']
    assert result['cost']==pytest.approx(.066)


def test_retraction_height_preserves_observed_precision_across_numpy_versions():
    value=obs(tcp=(0,0,.0774981901049614)); e=executor()
    e.start('realign',value,0,'test')
    assert e.active['height']==float(value[20])+.1


def test_failed_retraction_is_retained_and_second_intervention_limit():
    e=executor()
    for start in (0,16):
        e.start('realign',obs(),start,'test')
        for t in range(start,start+16):
            e.command(obs(),np.zeros(4),t); result=e.after_step(obs(),t)
        assert not result['primitive_completed']
    assert e.interventions==2
    assert not e.eligibility(obs(),32)['regrasp']['eligible']
    assert e.eligibility(obs(),32)['continue']['eligible']
    assert e.eligibility(obs(),32)['abort']['eligible']
    assert e.eligibility(obs(),199)['continue']['eligible']
    e.start('abort',obs(),32,'test')
    e.command(obs(),np.zeros(4),32); e.after_step(obs(),32)
    assert e.interventions==2 and e.aborted


def test_abort_holds_then_terminates_and_continue_does_not_intervene():
    e=executor(); e.start('continue',obs(),0,'test')
    for t in range(10):
        np.testing.assert_array_equal(e.command(obs(),[.1,0,0,-1],t),np.array([.1,0,0,-1],dtype=np.float32))
        e.after_step(obs(),t)
    assert e.interventions==0 and not e.completed[-1]['return_to_policy']
    e.start('abort',obs(),10,'test')
    assert np.all(e.command(obs(),np.zeros(4),10)[:3]==0)
    e.after_step(obs(),10)
    assert e.aborted and not e.eligibility(obs(),11)['continue']['eligible']
    assert e.interventions==0


def test_regrasp_stages_guard_failure_and_snapshot_reproduction():
    e=executor(); e.start('regrasp',obs(),0,'test')
    for t in range(4): e.command(obs(),np.zeros(4),t); e.after_step(obs(),t)
    assert e.active['stage']=='retract'
    state=e.get_state(); c=e.command(obs(),np.zeros(4),4); e.after_step(obs(),4)
    e.set_state(state)
    np.testing.assert_array_equal(c,e.command(obs(),np.zeros(4),4))
    e.after_step(obs(),4)
    e.active['stage']='descend'
    e.command(obs(source=(.15,.15,.02)),np.zeros(4),5)
    result=e.after_step(obs(),5)
    assert result['reason']=='unsafe_descent_geometry' and not result['primitive_completed']
    state['identity']='wrong'
    with pytest.raises(ValueError): e.set_state(state)


def test_baseline_selection_rng_snapshot_and_native_termination():
    class Policy:
        def get_state(self): return 1
        def set_state(self,s): assert s==1
    e=executor(); s=RecoverySession(Policy(),e)
    choices=e.eligibility(obs(),0)
    assert s.choose('no_recovery',choices) is None
    assert s.choose('fixed_retry',choices)=='regrasp'
    state=s.get_state(); expected=[s.choose('random_valid',choices) for _ in range(20)]
    s.set_state(state); assert expected==[s.choose('random_valid',choices) for _ in range(20)]
    e.start('regrasp',obs(),0,'test'); e.command(obs(),np.zeros(4),0)
    result=e.after_step(obs(),0,True)
    assert result['reason']=='episode_ended' and not result['return_to_policy']


def test_final_partial_continue_consumes_exact_shared_budget():
    e=executor(); state=e.get_state(); state['next_step']=199; e.set_state(state)
    e.start('continue',obs(),199,'test')
    e.command(obs(),np.zeros(4),199)
    result=e.after_step(obs(),199,True)
    assert result['duration']==1 and result['primitive_completed'] and e.next_step==200
    with pytest.raises(ValueError): e.command(obs(),np.zeros(4),200)
