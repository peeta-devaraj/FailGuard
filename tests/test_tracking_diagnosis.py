import importlib.util
import json
from pathlib import Path
import sys

import pytest


@pytest.fixture(scope='module')
def diagnosis():
    # The diagnostic entry point reuses frozen scripts, without constructing an env.
    sys.path.insert(0,str(Path('scripts').resolve()))
    spec=importlib.util.spec_from_file_location('tracking_diagnosis','scripts/diagnose_v2_tracking.py')
    module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    yield module
    sys.path.pop(0)


def test_fixed_matrix_caps_all_replay_and_probe_controls(diagnosis):
    p=json.loads(Path('configs/v2_tracking_diagnosis.json').read_text())
    assert diagnosis.validate(p)==147
    p['maximum_total_controls']=146
    with pytest.raises(ValueError): diagnosis.validate(p)


@pytest.mark.parametrize('key,value',[('guard_metres',.005),('magnitudes',[-.6]),('maximum_probe_controls',4)])
def test_diagnostic_cannot_relax_guard_or_extend_actions(diagnosis,key,value):
    p=json.loads(Path('configs/v2_tracking_diagnosis.json').read_text()); p[key]=value
    with pytest.raises(ValueError): diagnosis.validate(p)


def test_requested_and_observed_xyz_errors_keep_units_and_axes(diagnosis):
    result=diagnosis.motion([0,0,.16],[.004,-.003,.12],[0,0,.11])
    assert result['requested_xyz_metres']==pytest.approx([0,0,-.05])
    assert result['observed_xyz_metres']==pytest.approx([.004,-.003,-.04])
    assert result['error_xyz_metres']==pytest.approx([.004,-.003,.01])
    assert result['lateral_metres']==pytest.approx(.005)


def test_controller_config_is_saved_without_changing_class_objects(diagnosis):
    original={'controller_cls':dict,'path':Path('controller.py'),'frame':'root_translation'}
    saved=diagnosis.config_value(original)
    assert saved['controller_cls']=='builtins.dict'
    assert original['controller_cls'] is dict
    json.dumps(saved)
