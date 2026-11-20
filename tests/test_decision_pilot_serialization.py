import importlib.util
from pathlib import Path

import pytest


def runner_module():
    spec=importlib.util.spec_from_file_location('v2_runner',Path('scripts/pilot_v2_decisions.py'))
    module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def test_real_monitor_set_history_has_stable_component_hashes():
    runner=runner_module()
    state={'snapshot':{'monitor_state':{'history_frames':{5,3,9}}},'pending':None,'step':10}
    a=runner.component_hashes(state)
    state['snapshot']['monitor_state']['history_frames']=set([9,5,3])
    assert runner.component_hashes(state)==a
    state['snapshot']['monitor_state']['history_frames'].add(10)
    assert runner.component_hashes(state)!=a


def test_correction_cannot_exempt_v1_source_from_preservation(tmp_path):
    import json
    runner=runner_module()
    manifest={'protocol':{'output':str(tmp_path)},'protected_sha256':{'src/failguard/recovery.py':'original'}}
    (tmp_path/'runtime-correction.json').write_text(json.dumps({
        'path':'src/failguard/recovery.py','before':'original','after':'changed'}))
    with pytest.raises(ValueError): runner.correction_hashes(manifest)
