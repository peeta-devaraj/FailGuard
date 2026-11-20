"""Archive M9 results only after suite, raw-record and physical replay checks pass."""
import argparse
import json
from pathlib import Path
import shutil
from failguard.demonstrations import file_hash
from failguard.evaluation import read_json
from failguard.runtime import write_json


def summarize(root, verification):
    root=Path(root); verification=Path(verification); destination=Path('experiments/results')
    metrics=read_json(root/'metrics.json')
    suite=json.loads((verification/'experiments/results/verification.json').read_text(encoding='utf-8-sig'))
    recomputed=read_json(destination/'milestone9-recomputed.json'); states=read_json(root/'state-audit.json')
    reproduction=read_json(root/'reproduction/receipt.json'); videos=read_json(root/'videos/receipt.json')
    visual=read_json(root/'videos/visual-review.json')
    assert all(r['status']=='passed' for r in (suite,recomputed,states,reproduction,videos,visual))
    assert metrics['status']=='complete' and metrics['episodes']==828
    assert suite['tests']['failures']==suite['tests']['errors']==0
    assert all(r['trace_exact'] for r in reproduction['records']+videos['records'])
    manifest=read_json(root/'manifest.json'); cases={c['id']:c for c in manifest['cases']}
    initial_by_seed={}
    for row in states['records']:
        path=Path(row['state'])
        if path.name.endswith('-initial.pt'):
            case_id=path.stem.removesuffix('-initial'); seed=cases[case_id]['seed']
            initial_by_seed.setdefault(seed,set()).add(row['actual_physical_sha256'])
    assert all(len(hashes)==1 for hashes in initial_by_seed.values())
    records=[json.loads(s) for s in (root/'records.jsonl').read_text().splitlines()]
    full={r['case_id']:r for r in records if r['protocol']=='full' and r['method']=='no_recovery'}
    strict=[r for r in records if r['protocol']=='strict' and r['method']=='no_recovery']
    strict_agreement=sum(r['success']==full[r['case_id']]['success'] and r['controls']==full[r['case_id']]['controls'] for r in strict)
    errors=[]
    for path in (root/'attempts').glob('*.json'):
        attempt=read_json(path)
        if attempt['status']=='error':
            failed_path=path.with_name(path.stem+'-failed.json.gz'); failed=read_json(failed_path)
            final=failed['controls'][-1]
            retry=next(r for r in records if r['job_id']==attempt['job']['id'])
            errors.append({'job_id':attempt['job']['id'],'failed_validation_record':failed_path.as_posix(),
                'recorded_controls':len(failed['controls']),'native_task_success':final['success'],
                'terminal_observed':final['terminated'] or final['truncated'] or final['aborted'],
                'repeat_task_success':retry['success'],'repeat_controls':retry['controls'],
                'outcome_and_duration_agree':final['success']==retry['success'] and len(failed['controls'])==retry['controls']})
    accounting={'planned_completed_jobs':len(records),'total_execution_attempts':len(records)+len(errors),
        'technical_attempts_retained_separately':errors,'primary_denominator':'One completed result for each frozen job; technical duplicate attempts retained separately to avoid duplicate scenario weight',
        'cold_restored_initial_seed_groups':len(initial_by_seed),'initial_states_match_across_conditions':True,
        'strict_and_full_baseline_outcome_duration_agreement':{'agree':strict_agreement,'comparisons':len(strict)}}
    write_json(destination/'milestone9-accounting.json',accounting)
    copies={'manifest.json':'milestone9-manifest.json','runtime-correction.json':'milestone9-runtime-correction.json',
        'reproduction/receipt.json':'milestone9-reproduction.json','videos/receipt.json':'milestone9-recordings.json',
        'videos/visual-review.json':'milestone9-visual-review.json','state-audit.json':'milestone9-state-audit.json'}
    for source,target in copies.items(): shutil.copyfile(root/source,destination/target)
    write_json(destination/'milestone9-verification.json',{'status':'passed','established_suite':suite,
        'isolated_workspace':verification.as_posix(),'record_recomputation':'milestone9-recomputed.json',
        'cold_state_audit':'milestone9-state-audit.json','representative_reproduction':'milestone9-reproduction.json',
        'recordings':'milestone9-recordings.json','visual_review':'milestone9-visual-review.json',
        'prior_artifacts_unchanged':recomputed['protected_artifacts_unchanged']})
    report={**metrics,'scope':'M9 FG-046 through FG-051. No Rescue Lab or release work.',
        'engineering_status':'complete','scientific_status':'Report measured comparisons with limited samples; no automatic generalizable learning or recovery-superiority claim',
        'tasks':{'FG-046':'PASS: frozen design and inputs; one documented evaluator-only numerical correction',
            'FG-047':'PASS: matched cold initial states, strict phase branches, full-episode comparisons, failed and unreached cases retained',
            'FG-048':'PASS with reduced sample budget fixed before outcomes; all declared jobs completed',
            'FG-049':'PASS: metrics and paired seed-cluster intervals reconstructed from saved records',
            'FG-050':'PASS: E1 through E10 completed under the declared bounded design',
            'FG-051':'PASS: established suite, independent record reconstruction, cold-state audit, repeat trajectories and video review'},
        'verification':'experiments/results/milestone9-verification.json',
        'recomputed':'experiments/results/milestone9-recomputed.json',
        'representative_videos':'experiments/results/milestone9-recordings.json',
        'attempt_and_pairing_accounting':accounting,
        'source_sha256':{str(p).replace('\\','/'):file_hash(p) for pattern in
            ('src/failguard/evaluation*.py','scripts/*evaluation*.py','scripts/evaluate.py','scripts/summarize_milestone9.py',
             'scripts/prepare_m9_verification.ps1','tests/test_evaluation.py','configs/evaluation_v1.json') for p in Path('.').glob(pattern)}}
    write_json(destination/'milestone9.json',report)
    print({'status':'complete','episodes':metrics['episodes'],'evidence':'experiments/results/milestone9.json'})


if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--root',default='experiments/evaluation/m9-v1')
    p.add_argument('--verification',default='.setup/m9-verification-complete'); a=p.parse_args(); summarize(a.root,a.verification)
