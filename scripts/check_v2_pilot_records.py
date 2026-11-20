"""Reconstruct V2 pilot measurements from raw controls, without simulation."""

import argparse
from collections import defaultdict
import csv
import gzip
import json
from pathlib import Path


def read(path):
    return json.loads(Path(path).read_text())


def lines(path):
    return [json.loads(x) for x in Path(path).read_text().splitlines()]


def episode(root,record):
    with gzip.open(root/record['episode'],'rt') as f:
        return json.load(f)['controls']


def native_success(value):
    while isinstance(value,list):
        assert len(value)==1
        value=value[0]
    assert isinstance(value,bool)
    return value


def check(root):
    root=Path(root); records=lines(root/'records.jsonl'); states=lines(root/'states.jsonl')
    protocol=read(root/'manifest.json')['protocol']; analysis=read(root/'analysis.json')
    by_job={r['job']:r for r in records}; primary=defaultdict(dict)
    measured=defaultdict(lambda:[0,0]); continuation_controls=0
    for record in records:
        rows=episode(root,record); start=record['branch_step']
        physical_starts=0; results=[]
        for row in rows:
            decision=row['decision']
            if decision:
                action=decision['action']; choices=decision['eligibility']
                assert choices[action]['eligible']
                physical_starts+=action in ('realign','regrasp')
                if record['method'] in ('fixed_retry','budget_aware'):
                    expected=('continue' if record['method']=='budget_aware'
                              and 200-row['step']<protocol['budget_aware_reserve'] else
                              next(a for a in ('regrasp','realign','continue') if choices[a]['eligible']))
                    assert action==expected
            assert row['interventions']==physical_starts
            if row['primitive_result']: results.append(row['primitive_result'])
        success=native_success(rows[-1]['native_info']['success']) and not rows[-1]['aborted']
        controls=len(rows)-start; cost=.001*controls+.05*physical_starts
        assert record['success']==success and record['interventions']==physical_starts
        assert record['continuation_controls']==controls and abs(record['cost']-cost)<1e-12
        assert record['primitive_outcomes']==results
        assert len(rows)<=200 and physical_starts<=2
        assert rows[-1]['terminated'] or rows[-1]['truncated'] or rows[-1]['aborted'] or len(rows)==200
        continuation_controls+=controls
        if record['repeat_of']:
            assert rows==episode(root,by_job[record['repeat_of']])
        else:
            measured[record['method']][0]+=1; measured[record['method']][1]+=success
            primary[record['state_id']][record['method']]=success
    for method,(count,successes) in measured.items():
        assert analysis['methods'][method]['eligible_states']==count
        assert analysis['methods'][method]['successes']==successes
    # Recompute the reversal gate independently of failguard.decision_pilot.analyze.
    edges=defaultdict(set)
    for category in protocol['categories']:
        ss=[s for s in states if s['reached'] and s['category']==category['name']]
        for a in ('continue','realign','regrasp'):
            for b in ('continue','realign','regrasp'):
                if a==b: continue
                pairs=[s for s in ss if a in primary[s['id']] and b in primary[s['id']]]
                wins={s['seed'] for s in pairs if primary[s['id']][a] and not primary[s['id']][b]}
                losses=[s for s in pairs if primary[s['id']][b] and not primary[s['id']][a]]
                if len(pairs)>=3 and len(wins)>=3 and len(losses)<=1:
                    edges[a,b].add(category['name'])
    go=any(x!=y for (a,b),categories in edges.items() for x in categories for y in edges.get((b,a),set()))
    assert analysis['decision']==('GO' if go else 'NO-GO')
    prefix_controls=0
    for state in states:
        with gzip.open(root/'prefixes'/f"{state['id']}.json.gz",'rt') as f:
            prefix_controls+=len(json.load(f)['controls'])
    run=read(root/'run.json')
    assert run['prefix_controls']==prefix_controls and run['continuation_controls']==continuation_controls
    assert run['total_controls']==prefix_controls+continuation_controls
    with (root/'action-outcomes.csv').open(newline='') as f:
        assert len(list(csv.DictReader(f)))==6*len(states)
    result={'status':'passed','episodes':len(records),'primary':len(records)-sum(bool(r['repeat_of']) for r in records),
            'exact_repeated_traces':sum(bool(r['repeat_of']) for r in records),
            'task_success_from_native_info':True,'primitive_results_from_controls':True,
            'physical_attempts_from_action_starts':True,'baseline_rules_checked':True,
            'total_controls':prefix_controls+continuation_controls,'decision':analysis['decision']}
    (root/'saved-record-check.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--root',default='experiments/v2/decision-pilot-01')
    check(parser.parse_args().root)
