"""Export existing M9 recordings and causally aligned timelines for Rescue Lab."""
import argparse
from failguard.demo_export import export

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--output',default='rescue-lab/public/lab')
    p.add_argument('--source',default='experiments/evaluation/m9-v1'); a=p.parse_args()
    result=export(a.output,a.source)
    print({'status':'passed','scenarios':len(result['scenarios']),'output':a.output})
