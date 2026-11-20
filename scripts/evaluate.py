"""Freeze, execute, or recompute the declared M9 held-out experiment."""
import argparse
import torch
from failguard.evaluation_runtime import freeze, execute


if __name__ == '__main__':
    p=argparse.ArgumentParser()
    p.add_argument('command',choices=('freeze','run','summarize'))
    p.add_argument('--output',required=True)
    p.add_argument('--resume',action='store_true')
    a=p.parse_args(); torch.set_num_threads(1)
    if a.command=='freeze': freeze(a.output)
    elif a.command=='run': execute(a.output,a.resume)
    else:
        from failguard.evaluation_reporting import summarize
        summarize(a.output)
