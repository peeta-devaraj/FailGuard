"""Plot recorded exploratory returns and actual TD losses without smoothing."""

import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt


if __name__=='__main__':
    fig,axes=plt.subplots(1,2,figsize=(11,4),layout='constrained')
    for seed in (0,1,2):
        root=Path(f'experiments/recovery-rl/m8-v1-seed-{seed}')
        summary=json.loads((root/'summary.json').read_text())
        learning=[json.loads(s) for s in (root/'learning.jsonl').read_text().splitlines()]
        axes[0].plot([r['episode'] for r in summary['records']],[r['return'] for r in summary['records']],marker='o',label=f'Seed {seed}')
        axes[1].plot([r['update'] for r in learning],[r['loss'] for r in learning],label=f'Seed {seed}')
    axes[0].set(title='Exploratory training returns',xlabel='Completed training episode',ylabel='Undiscounted return')
    axes[1].set(title='Double DQN optimization',xlabel='TD parameter update',ylabel='Smooth L1 TD loss')
    for axis in axes: axis.legend(); axis.grid(alpha=.2)
    fig.suptitle('M8 bounded real-physics pilot; raw recorded values')
    fig.savefig('experiments/results/milestone8-learning-curves.png',dpi=150)
