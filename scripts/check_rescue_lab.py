"""Archive focused M10 checks and verify frozen evidence and final static assets."""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import xml.etree.ElementTree as ET
from failguard.demo_export import read,sha,write,video_metadata


def check(protected):
    root=Path('rescue-lab'); public=root/'public/lab'; dist=root/'dist'; results=Path('experiments/results')
    baseline=read(protected); mismatches=[p for p,h in baseline.items() if sha(p)!=h]
    if mismatches: raise ValueError(f'Frozen artifacts changed: {mismatches}')
    m9=read(results/'milestone9.json')
    for p,digest in m9['source_sha256'].items():
        if sha(p)!=digest: raise ValueError(f'Shared M9 source changed: {p}')
    manifest=read(public/'manifest.json'); export=read(public/'export-receipt.json')
    assert sha(public/'manifest.json')==export['manifest_sha256']
    for p,h in export['source_sha256'].items(): assert sha(p)==h,p
    assets={}
    for p in public.rglob('*'):
        if p.is_file():
            target=dist/'lab'/p.relative_to(public)
            assert target.is_file() and sha(p)==sha(target),str(p)
            assets[target.as_posix()]=sha(target)
    assert 'dialog video{aspect-ratio:16/9' in (dist/'index.html').read_text(encoding='utf-8')
    assert all((dist/p).is_file() for p in ('index.html',))
    suite=next(ET.parse(results/'milestone10-tests.xml').getroot().iter('testsuite'))
    assert int(suite.attrib['tests'])==7 and int(suite.attrib['failures'])==int(suite.attrib['errors'])==0
    frontend=Path('.setup/m10-work/frontend-tests-output.txt').read_text(encoding='utf-8-sig')
    build=Path('.setup/m10-work/build-output.txt').read_text(encoding='utf-8-sig')
    assert 'pass 6' in frontend and 'fail 0' in frontend and 'built in' in build
    browser=read('.setup/m10-work/browser-production.json'); final_browser=read('.setup/m10-work/browser-final.json')
    responsive=read('.setup/m10-work/responsive-and-demo.json')
    assert browser['status']==final_browser['status']==responsive['status']=='passed'
    assert len(browser['checks'])==10
    assert final_browser['productionConsoleErrors']==[]
    demo=read(public/'demo/receipt.json'); video_metadata(public/'demo/rescue-lab-60s.mp4',1200)
    assert sha(public/'demo/rescue-lab-60s.mp4')==demo['video_sha256']
    assert demo['scenes'][3]['source_start_s']==2 and demo['scenes'][-1]['recorded_end_states_only']
    assert all(s['source_speed']==1 for s in demo['scenes'])
    captions=(public/'demo/en.vtt').read_text(encoding='utf-8')
    assert captions.count(' --> ')==6 and '00:01:00.000' in captions
    for p in dist.rglob('*'):
        if p.is_file(): assets[p.as_posix()]=sha(p)
    preservation={'status':'passed','protected_files_checked':len(baseline),'changed_files':mismatches,
        'm9_shared_source_files_checked':len(m9['source_sha256']),'baseline':str(protected)}
    write(results/'milestone10-preservation.json',preservation)
    write(results/'milestone10-browser.json',{'status':'passed','production_checks':browser,
        'responsive_and_rate_checks':responsive,'final_browser':final_browser,
        'notes':['A browser-check assumption was corrected: resetting filters retains a valid selected scenario',
                 'Native caption playback and six English cue intervals were verified',
                 'Temporary mobile viewport override was reset; production preview was retained locally']})
    report={'status':'engineering_complete','at_utc':datetime.now(timezone.utc).isoformat(),
        'scope':'M10 FG-052 through FG-055. No publication or M11 work.',
        'tasks':{'FG-052':'PASS: six byte-identical M9 clips, synchronized causal scores and source-verified outcomes exported',
                 'FG-053':'PASS: React/Vite paired playback, shared seek/speed, scenario and method selection, family/severity filters',
                 'FG-054':'PASS: three individual signals, frozen calibrated thresholds, combined score, event markers, failed/successful recoveries and missed alerts',
                 'FG-055':'PASS: responsive accessible production bundle and exact 60-second captioned demo; not published'},
        'tests':{'python':{'passed':7,'failures':0,'receipt':'experiments/results/milestone10-tests.xml'},
                 'node':{'passed':6,'failures':0},'browser':{'passed':10,'failures':0,'receipt':'experiments/results/milestone10-browser.json'},
                 'responsive':responsive['mobile'],'production_console_errors':0},
        'production_build':{'status':'passed','compiler_builds':1,'directory':'rescue-lab/dist',
            'local_preview':'http://127.0.0.1:4173/','scope':'One Vite production compilation. Versioned demo media and the static 16:9 modal shell were finalized and checked against the completed bundle.'},
        'export':export,'demo':demo,'preservation':preservation,
        'evidence':{'desktop':'experiments/results/milestone10-rescue-lab-desktop.jpg',
                    'mobile':'experiments/results/milestone10-rescue-lab-mobile.jpg',
                    'demo_preview':'experiments/results/milestone10-demo-preview.jpg',
                    'guide':'docs/rescue_lab.md'},
        'limits':manifest['limitations']+['The 60-second edit is silent, with burned captions, optional English caption track and a transcript',
            'A labeled crop starts the DQN-success replay at source time 2.00s; playback remains 1x and holds the genuine final frame',
            'Accessibility checks cover labels, keyboard controls, focus styling, captions and responsive layout; no formal screen-reader certification'],
        'dist_sha256':assets,
        'source_sha256':{p.as_posix():sha(p) for pattern in ('src/failguard/demo_export.py','scripts/export_demo.py','scripts/render_rescue_demo.py','scripts/check_rescue_lab.py','tests/test_demo_export.py','rescue-lab/src/*','rescue-lab/tests/*','rescue-lab/package*.json','rescue-lab/index.html','rescue-lab/vite.config.js') for p in Path('.').glob(pattern) if p.is_file()}}
    write(results/'milestone10.json',report)
    print(json.dumps({'status':report['status'],'tests':report['tests'],'protected_unchanged':len(baseline),'production_assets':len(assets)},indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--protected',default='.setup/m10-work/protected.json');a=p.parse_args();check(a.protected)
