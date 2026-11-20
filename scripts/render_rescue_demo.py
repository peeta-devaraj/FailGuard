"""Compose a 60-second captioned presentation exclusively from frozen M9 clips."""

import argparse
import json
from pathlib import Path
import subprocess
from PIL import Image, ImageDraw, ImageFont
import imageio.v2 as imageio
from failguard.demo_export import read, sha, video_metadata, write


def font(size,bold=False):
    return ImageFont.truetype('C:/Windows/Fonts/'+('segoeuib.ttf' if bold else 'segoeui.ttf'),size)


def stamp(seconds):
    return f'00:{int(seconds)//60:02d}:{int(seconds)%60:02d}.000'


def finish_manifest(root):
    root=Path(root); manifest=read(root/'manifest.json')
    for key,name in (('video','rescue-lab-60s.mp4'),('captions','en.vtt'),('transcript','transcript.txt')):
        manifest['demo'][key]=f'demo/{name}?v={sha(root/"demo"/name)[:12]}'
    write(root/'manifest.json',manifest)
    receipt=read(root/'export-receipt.json'); receipt['manifest_sha256']=sha(root/'manifest.json')
    write(root/'export-receipt.json',receipt)


def render(root, work):
    root=Path(root).resolve(); work=Path(work).resolve(); work.mkdir(parents=True,exist_ok=False)
    manifest=read(root/'manifest.json')
    cases={c['family']:read(root/'scenarios'/f"{c['id']}.json") for c in manifest['scenarios']}
    if (root/'demo/rescue-lab-60s.mp4').exists(): raise FileExistsError('Demo already exists; use a fresh M10 destination')
    scenes=[
        ('source_impulse','no_recovery','fixed_retry','Start with a real rescue.',
         'Fixed retry finishes this high source-impulse case. The unprotected policy times out.',False),
        ('source_impulse','dqn_seed_1','fixed_retry','A completed action is not a completed task.',
         'Replay of the same case: the DQN completes two realign actions but does not finish stacking.',False),
        ('grasp_disruption','no_recovery','fixed_retry','A dropped grasp. A physical retry.',
         'After the medium grasp disruption, fixed retry regrasps and finishes in 159 controls.',False),
        ('grasp_disruption','no_recovery','dqn_seed_1','The frozen DQN also succeeds here.',
         'Replay from source time 2.00s: the DQN realigns, resumes the base policy, and completes the task in 199 controls.',False),
        ('source_impulse','no_recovery','dqn_seed_1','Detection can arrive after failure onset.',
         'Replay: baseline failure onset is observation frame 41. The first alert is decision 42, too late for advance detection.',False),
        ('source_impulse','no_recovery','fixed_retry','Read the full held-out comparison.',
         '36 disturbed core cases: fixed retry 36 successes, DQN 19, no recovery 16. Six seed groups limit inference.',True),
    ]
    receipts=[]; captions=['WEBVTT','']; transcript=['Rescue Lab: a silent, captioned 60-second demonstration.','All motion is genuine M9 footage at its original 20 Hz. Shorter clips hold their final frame. The final scene holds recorded end states.','']
    for i,(family,left,right,title,caption,still) in enumerate(scenes):
        case=cases[family]; recordings=[case['recordings'][left],case['recordings'][right]]
        base=Image.new('RGB',(1280,720),'#101f26'); draw=ImageDraw.Draw(base)
        draw.rounded_rectangle((40,24,67,51),radius=6,fill='#1d786c'); draw.text((46,25),'F',font=font(19,True),fill='white')
        draw.text((79,25),'RESCUE LAB / FAILGUARD',font=font(17,True),fill='#b8d8d0')
        draw.text((1180,26),f'{i+1:02d}/06',font=font(17),fill='#b1c2c5')
        draw.text((40,64),title,font=font(31,True),fill='#ffffff')
        descriptor=f"M9 / seed {case['seed']} / {family.replace('_',' ')} / {case['severity']}"
        if i in (1,3,4): descriptor+=' / REPLAY OF THE SAME RECORDED CASE'
        if i==3: descriptor+=' / SOURCE START 2.00s'
        if still: descriptor='RECORDED END STATES / PAUSED / NO ADDITIONAL PHYSICAL CONTROLS'
        draw.text((40,107),descriptor,font=font(15),fill='#b5c8cd')
        for column,r in enumerate(recordings):
            x=40+column*580
            draw.text((x+12,137),r['label']+(' / seed 1' if r['method']=='dqn_seed_1' else ''),font=font(18,True),fill='#d9e8e7')
            outcome='RECORDED: TASK COMPLETED' if r['outcome']['task_success'] else 'RECORDED: TASK NOT COMPLETED'
            draw.text((x+12,577),outcome,font=font(18,True),fill='#a6dfc9' if r['outcome']['task_success'] else '#f1c4aa')
            draw.text((x+12,603),f"{r['outcome']['controls']} controls / clip ends {r['outcome']['duration_s']:.2f}s; final frame held",font=font(14),fill='#b3c7cd')
        if still:
            lines=['Fixed retry 36/36     Frozen DQN 19/36     No recovery 16/36',
                   'DQN lift vs no recovery: +8.3 pp; paired 95% interval 0 to +19.4.',
                   'Generalizable RL improvement remains unproven. Selected model unchanged.']
        else:
            words=caption.split(); lines=['']
            for word in words:
                trial=(lines[-1]+' '+word).strip()
                if draw.textlength(trial,font=font(20))>1180: lines.append(word)
                else: lines[-1]=trial
        for row,line in enumerate(lines): draw.text((40,636+row*23),line,font=font(18 if still else 20),fill='#f4f8f8')
        overlay=work/f'scene-{i}.png'; base.save(overlay)
        filters=[]
        for column,r in enumerate(recordings):
            prefix=f"trim=start_frame={r['video_metadata']['frames']-1},setpts=PTS-STARTPTS," if still else 'trim=start=2,setpts=PTS-STARTPTS,' if i==3 else ''
            filters.append(f"[{column}:v]{prefix}fps=20,scale=400:400,pad=580:400:90:0:color=0x0b151b,tpad=stop_mode=clone:stop_duration=10,trim=duration=10,setpts=PTS-STARTPTS[v{column}]")
        filters+=['[v0][v1]hstack=inputs=2[pair]','[2:v][pair]overlay=40:164:shortest=1,format=yuv420p[out]']
        target=work/f'scene-{i}.mp4'
        command=['ffmpeg','-hide_banner','-loglevel','error','-i',str(root/recordings[0]['video']),'-i',str(root/recordings[1]['video']),
            '-loop','1','-framerate','20','-i',str(overlay),'-filter_complex',';'.join(filters),'-map','[out]',
            '-an','-t','10','-r','20','-c:v','libx264','-preset','fast','-crf','20','-movflags','+faststart',str(target)]
        subprocess.run(command,check=True)
        video_metadata(target,200)
        receipts.append({'start_s':i*10,'end_s':(i+1)*10,'case_id':case['id'],'methods':[left,right],
            'source_videos':[r['video'] for r in recordings],'source_sha256':[r['source_sha256']['video'] for r in recordings],
            'source_speed':1,'source_start_s':('recorded final frame' if still else 2 if i==3 else 0),
            'end_frame_hold':True,'title':title,'caption':caption,'recorded_end_states_only':still})
        captions += [str(i+1),f'{stamp(i*10)} --> {stamp((i+1)*10)}',caption,'']
        transcript += [f'{i*10:02d}–{(i+1)*10:02d}s: {title}',caption,'']
        print(json.dumps({'scene':i+1,'frames':200,'source':'existing M9 footage'}),flush=True)
    concat=work/'concat.txt'; concat.write_text('\n'.join(f"file '{(work/f'scene-{i}.mp4').as_posix()}'" for i in range(6)),encoding='utf-8')
    destination=root/'demo/rescue-lab-60s.mp4'
    subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-f','concat','-safe','0','-i',str(concat),'-c','copy','-movflags','+faststart',str(destination)],check=True)
    meta=video_metadata(destination,1200)
    (root/'demo/en.vtt').write_text('\n'.join(captions),encoding='utf-8')
    (root/'demo/transcript.txt').write_text('\n'.join(transcript),encoding='utf-8')
    write(root/'demo/receipt.json',{'status':'passed','duration_s':meta['duration_s'],'frames':meta['frames'],'fps':meta['fps'],
        'video_sha256':sha(destination),'scenes':receipts,'captions':'en.vtt','transcript':'transcript.txt',
        'scope':'Existing M9 clips are scaled and paired; motion is never synthesized or re-simulated. Frozen end-frame holds are labeled.'})
    finish_manifest(root)
    with imageio.get_reader(destination) as reader:
        for i in range(6): imageio.imwrite(work/f'demo-review-{i+1}.jpg',reader.get_data(i*200+170))
    return destination


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',default='rescue-lab/public/lab');p.add_argument('--work',default='.setup/m10-demo-render');a=p.parse_args()
    print(render(a.root,a.work))
