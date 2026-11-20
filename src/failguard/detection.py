"""M6 passive detector rules. No labels or outcomes enter alert decisions."""

import math
import numpy as np

SIGNALS = ('ensemble_score', 'volatility_score', 'failure_classifier_score')
DETECTORS = (*SIGNALS, 'combined')


def episode_threshold(maxima, alpha=.05):
    values = np.asarray(maxima, dtype=float)
    if values.ndim != 1 or not len(values) or not np.isfinite(values).all() or not 0 < alpha < 1:
        raise ValueError('Finite episode maxima and alpha in (0,1) required')
    rank = math.ceil((len(values) + 1) * (1 - alpha))
    if rank > len(values):
        raise ValueError('Too few reference episodes for a finite threshold')
    return float(np.sort(values)[rank - 1])


def fit_scales(episodes):
    if not episodes or any(e['partition'] != 'validation' for e in episodes):
        raise ValueError('Fusion scaling requires validation episodes only')
    return {s: max(float(np.median([max(r[s] for r in e['scores'] if r[s] is not None)
                                   for e in episodes])), 1e-8) for s in SIGNALS}


def detector_scores(rows, scales):
    if set(scales) != set(SIGNALS) or any(not np.isfinite(v) or v <= 0 for v in scales.values()):
        raise ValueError('Positive finite development scales required')
    result = []
    for row in rows:
        values = {s: None if row[s] is None else row[s] / scales[s] for s in SIGNALS}
        if any(v is not None and not np.isfinite(v) for v in values.values()):
            raise ValueError('Nonfinite detector score')
        values['combined'] = max(values.values()) if all(v is not None for v in values.values()) else None
        result.append(values)
    return result


def calibrate(episodes, scales, alpha=.05):
    if not episodes or any(e['partition'] != 'calibration' for e in episodes):
        raise ValueError('Threshold fitting requires calibration episodes only')
    references = [e for e in episodes if e['reference_eligible']]
    maxima = {d: [] for d in DETECTORS}
    for episode in references:
        rows = detector_scores(episode['scores'], scales)
        for d in DETECTORS:
            ready = [r[d] for r in rows if r[d] is not None]
            if not ready:
                raise ValueError('Reference episode lacks a ready detector')
            maxima[d].append(max(ready))
    return {d: episode_threshold(v, alpha) for d, v in maxima.items()}, maxima


class AlertState:
    def __init__(self, threshold, cooldown=20):
        if not np.isfinite(threshold) or type(cooldown) is not int or cooldown < 1:
            raise ValueError('Finite threshold and positive integer cooldown required')
        self.threshold, self.cooldown = threshold, cooldown
        self.reset()

    def reset(self):
        self.next_step = self.next_allowed = 0

    def observe(self, score, step):
        if step != self.next_step or (score is not None and not np.isfinite(score)):
            raise ValueError('Contiguous finite detector decisions required')
        exceeds = score is not None and score > self.threshold
        alert = exceeds and step >= self.next_allowed
        if alert:
            self.next_allowed = step + self.cooldown
        self.next_step += 1
        return {'exceeds': bool(exceeds), 'alert': bool(alert), 'cooldown_until': self.next_allowed}


def episode_detection(alerts, onset, disturbance_step, horizon=15):
    start = disturbance_step if disturbance_step is not None else 0
    pre = [t for t in alerts if onset is not None and start <= t < onset]
    timely = [t for t in pre if onset - t <= horizon]
    return {'detected': bool(pre), 'timely_detected': bool(timely),
            'first_eligible_alert': min(pre) if pre else None,
            'lead_steps': onset - min(pre) if pre else None,
            'timely_lead_steps': onset - min(timely) if timely else None,
            'pre_disturbance_alerts': sum(t < start for t in alerts),
            'post_onset_alerts': sum(t >= onset for t in alerts) if onset is not None else 0}
