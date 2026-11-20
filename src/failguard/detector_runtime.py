"""Optional passive alert adapter; the M5 monitor interface remains unchanged."""

from copy import deepcopy
import json
from pathlib import Path
from .detection import DETECTORS, AlertState, detector_scores
from .monitors import content_identity, load_monitor


class DetectorMonitor:
    def __init__(self, monitor, bundle):
        value = deepcopy(bundle)
        identity = value.pop('identity')
        if content_identity(value) != identity or bundle['monitor_identity'] != monitor.identity:
            raise ValueError('Frozen detector or monitor identity changed')
        self.monitor, self.bundle = monitor, deepcopy(bundle)
        self.identity = content_identity({'detector':identity,'monitor':monitor.identity})
        self.base_policy_identity = deepcopy(monitor.base_policy_identity)
        self.states = {d:AlertState(bundle['thresholds'][d],bundle['protocol']['cooldown_controls']) for d in DETECTORS}

    def reset(self):
        self.monitor.reset()
        for state in self.states.values(): state.reset()

    def observe(self, observation, action, step):
        row = self.monitor.observe(observation, action, step)
        scores = detector_scores([row],self.bundle['scales'])[0]
        states = {d:self.states[d].observe(scores[d],step) for d in DETECTORS}
        return {**row, 'calibrated_risk':scores['combined'],
                'alert_threshold':self.bundle['thresholds']['combined'],
                'alert_active':states['combined']['alert'], 'detector_states':states,
                'detector_scores':scores, 'detector_identity':self.bundle['identity']}

    def get_state(self):
        return deepcopy({'identity':self.identity,'monitor':self.monitor.get_state(),
            'alerts':{d:{'next_step':s.next_step,'next_allowed':s.next_allowed} for d,s in self.states.items()}})

    def set_state(self,state):
        if state['identity'] != self.identity:
            raise ValueError('Snapshot belongs to another detector')
        self.monitor.set_state(state['monitor'])
        for d,s in self.states.items():
            s.next_step=state['alerts'][d]['next_step']
            s.next_allowed=state['alerts'][d]['next_allowed']


def load_detector(path):
    bundle=json.loads(Path(path).read_text())
    if 'detector' in bundle:
        from .demonstrations import file_hash
        if file_hash(bundle['detector']) != bundle['sha256']:
            raise ValueError('Pinned detector checksum changed')
        bundle=json.loads(Path(bundle['detector']).read_text())
    return DetectorMonitor(load_monitor(bundle['protocol']['monitor_config']),bundle)
