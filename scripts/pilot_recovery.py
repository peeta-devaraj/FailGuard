"""Bounded M7 development comparisons; no held-out test data are accessed."""

import argparse
import json
from pathlib import Path
import torch
from failguard.recovery_runtime import run_recovery
from failguard.runtime import write_json
from failguard.demonstrations import file_hash


def run(config_path, output, quick=False):
    config=json.loads(Path(config_path).read_text()); output=Path(output)
    output.mkdir(parents=True,exist_ok=False)
    config_hash=file_hash(config_path)
    write_json(output/'config.json',config)
    results=[]
    seeds=config['development_seeds'][:1] if quick else config['development_seeds']
    for seed in seeds:
        for family in config['families']:
            for trigger in ('confirmed_failure','detector'):
                for method in ('no_recovery','realign','regrasp') if trigger=='confirmed_failure' else ('no_recovery','fixed_retry','random_valid'):
                    directory=output/f'{trigger}-{method}-{family}-{seed}'
                    result=run_recovery(config,seed,family,method if trigger=='detector' else 'no_recovery',trigger,directory,
                        controlled_action=method if method in ('realign','regrasp') else None,
                        snapshot_check=trigger=='confirmed_failure' and method=='realign')
                    result['comparison_method']=method
                    results.append(result)
                    print(json.dumps({k:result[k] for k in ('seed','family','trigger','success','steps','interventions')}),method,flush=True)
                    write_json(output/'pilot.json',{'status':'running','config_sha256':config_hash,'episodes':results})
    report={'status':'passed','config_sha256':config_hash,'scope':'Development pilot, not held-out efficacy',
            'episodes':results,'aggregate':{}}
    for trigger in ('confirmed_failure','detector'):
        methods=sorted(set(r['comparison_method'] for r in results if r['trigger']==trigger))
        report['aggregate'][trigger]={}
        for method in methods:
            rows=[r for r in results if r['trigger']==trigger and r['comparison_method']==method]
            report['aggregate'][trigger][method]={'episodes':len(rows),'successes':sum(r['success'] for r in rows),
                'interventions':sum(r['interventions'] for r in rows),'aborts':sum(r['aborted'] for r in rows),
                'primitive_completed':sum(v['primitive_completed'] for r in rows for v in r['primitive_outcomes'] if v['name'] not in ('continue','abort')),
                'primitive_attempts':sum(v['name'] not in ('continue','abort') for r in rows for v in r['primitive_outcomes']),
                'recovery_controls':sum(r['recovery_controls'] for r in rows)}
    write_json(output/'pilot.json',report)
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--config',default='configs/recovery_v1.json'); p.add_argument('--output',required=True)
    p.add_argument('--quick',action='store_true'); args=p.parse_args(); torch.set_num_threads(1)
    run(args.config,args.output,args.quick)
