import importlib.util
import sys
from pathlib import Path


def test_contact_order_normalization_preserves_all_values_and_multiplicity():
    sys.path.insert(0,str(Path('scripts').resolve()))
    try:
        spec=importlib.util.spec_from_file_location('tracking_continuation','scripts/continue_v2_tracking.py')
        module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        normalize=module.ordered_contacts
        a={'qpos':[.1,.2],'contacts':[{'bodies':['finger','cube'],'impulse':[1,0,0]},
                                    {'bodies':['finger','cube'],'impulse':[0,1,0]}]}
        b={'qpos':[.1,.2],'contacts':a['contacts'][::-1]}
        assert normalize(a)==normalize(b)
        b['qpos'][0]=.100000001
        assert normalize(a)!=normalize(b)
        b={'qpos':[.1,.2],'contacts':[a['contacts'][0]]*2}
        assert normalize(a)!=normalize(b)
    finally: sys.path.pop(0)
