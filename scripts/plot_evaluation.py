"""Measured M9 severity and ablation figures, with seed-cluster intervals."""
import argparse
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from failguard.evaluation import read_json


def plot(root, output):
    root=Path(root); output=Path(output); report=read_json(root/'metrics.json')
    fig,axes=plt.subplots(1,2,figsize=(11,4),sharey=True)
    names={'no_recovery':'No recovery','fixed_retry':'Fixed retry','dqn_seed_1':'Selected DQN (seed 1)'}
    for ax,(family,levels) in zip(axes,report['severity'].items()):
        for offset,(method,label) in zip((-.12,0,.12),names.items()):
            values=[levels[s][method] for s in ('low','medium','high')]
            y=np.array([v['estimates']['success_rate']*100 for v in values])
            ci=np.array([v['seed_cluster_bootstrap']['percentile_95']['success_rate'] for v in values])*100
            ax.errorbar(np.arange(3)+offset,y,yerr=np.maximum(0,np.array([y-ci[:,0],ci[:,1]-y])),fmt='o',capsize=4,label=label)
        ax.set(title=family.replace('_',' '),xlabel='Disturbance severity',xticks=range(3),xticklabels=['Low','Medium','High'],ylim=(-5,105))
        ax.grid(axis='y',alpha=.2)
    axes[0].set_ylabel('Task success (%)'); axes[1].legend(fontsize=8)
    fig.suptitle('Held-out core scenarios: six environment-seed groups per severity cell')
    fig.text(.5,.01,'Source: M9 frozen episode records; 95% seed-cluster bootstrap intervals. Points are measured outcomes.',ha='center',fontsize=8)
    fig.tight_layout(rect=(0,.04,1,.92)); fig.savefig(output/'milestone9-severity.png',dpi=160); plt.close(fig)
    methods=report['paired_component_ablations_vs_selected']; labels=[]; points=[]; lows=[]; highs=[]
    for name,value in methods.items():
        labels.append(name.replace('_',' ')); point=value['estimates']['success_lift']*100
        ci=value['seed_cluster_bootstrap']['percentile_95']['success_lift']; points.append(point); lows.append(point-ci[0]*100); highs.append(ci[1]*100-point)
    fig,ax=plt.subplots(figsize=(10,5)); ax.errorbar(points,range(len(points)),xerr=np.maximum(0,[lows,highs]),fmt='o',capsize=4)
    ax.set(yticks=range(len(labels)),yticklabels=labels,xlabel='Task-success difference from selected DQN (percentage points)',title='M9 component ablations: six core seed groups, 36 disturbed scenarios')
    ax.axvline(0,color='gray',linewidth=1); ax.grid(axis='x',alpha=.2)
    fig.text(.5,.01,'Source: saved M9 episodes; 95% paired seed-cluster bootstrap intervals. Thresholds and checkpoints unchanged.',ha='center',fontsize=8)
    fig.tight_layout(rect=(0,.04,1,1)); fig.savefig(output/'milestone9-ablations.png',dpi=160); plt.close(fig)


if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--root',default='experiments/evaluation/m9-v1'); p.add_argument('--output',default='experiments/results')
    a=p.parse_args(); plot(a.root,a.output)
