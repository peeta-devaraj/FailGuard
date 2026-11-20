"""Freeze validation scaling and independent full-episode clean thresholds."""

import argparse
import json
from pathlib import Path
import torch
from failguard.detection import fit_scales, calibrate
from failguard.detection_evaluation import collect_scores, save_records
from failguard.monitors import load_monitor, registry_provenance, content_identity
from failguard.demonstrations import file_hash
from failguard.runtime import write_json


def run(protocol_path, output):
    protocol = json.loads(Path(protocol_path).read_text())
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    monitor = load_monitor(protocol['monitor_config'])
    _, provenance = registry_provenance(protocol['registry'])
    validation = collect_scores(protocol['registry'], 'validation', monitor)
    scales = fit_scales(validation)
    save_records(output / 'validation.jsonl', validation)
    calibration = collect_scores(protocol['registry'], 'calibration', monitor)
    thresholds, maxima = calibrate(calibration, scales, protocol['alpha'])
    save_records(output / 'calibration.jsonl', calibration)
    bundle = {'schema_version': 1, 'protocol': protocol, 'protocol_sha256': file_hash(protocol_path),
        'monitor_identity': monitor.identity, 'provenance': provenance,
        'scales': scales, 'thresholds': thresholds, 'calibration_maxima': maxima,
        'validation_episodes': len(validation), 'calibration_pool_episodes': len(calibration),
        'reference_episodes': sum(e['reference_eligible'] for e in calibration),
        'fit_partition_ids': {p: [f"{e['dataset']}:{e['case_id']}" for e in records]
                              for p,records in [('validation',validation),('calibration',calibration)]},
        'score_sha256': {p: file_hash(output / f'{p}.jsonl') for p in ('validation','calibration')}}
    bundle['identity'] = content_identity(bundle)
    write_json(output / 'detector.json', bundle)
    print(json.dumps({'reference_episodes': bundle['reference_episodes'], 'thresholds': thresholds}, indent=2))
    return bundle


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--protocol', default='configs/detector_protocol_v1.json')
    p.add_argument('--output', required=True)
    args = p.parse_args()
    torch.set_num_threads(1)
    run(args.protocol, args.output)
