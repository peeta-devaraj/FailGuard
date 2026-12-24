// The Film, Study and Methods pages are written by hand. These tests compare their figures with the evidence files.
import test from 'node:test';
import assert from 'node:assert/strict';
import {existsSync,readFileSync,readdirSync} from 'node:fs';
import {fileURLToPath} from 'node:url';

const root=new URL('../../../',import.meta.url);
const read=name=>readFileSync(new URL(name,root),'utf8').replace(/\r\n/g,'\n');
const page=name=>read('website/dist/'+name);
const text=html=>html.replace(/<[^>]+>/g,' ').replace(/\s+/g,' ');
const has=(html,...phrases)=>{for(const phrase of phrases)assert.ok(text(html).includes(phrase),phrase);};

const {study}=JSON.parse(page('lab/manifest.json'));
const core=study.groups['full/core/disturbed'];
const {CHOICES,nothingStacked}=await import(new URL('website/dist/field/shared-clock/recorded-choices.mjs',root));
const recount=JSON.parse(page('study-288/recount.json')).study_288;
const {cases,choices,scale}=JSON.parse(page('study-288/cases.json'));
const stacked=(item,key)=>Boolean(item.choices[choices.indexOf(key)][0]);
const tally=key=>cases.filter(item=>stacked(item,key)).length;
const later=JSON.parse(page('study-600/cases.json')),counted=JSON.parse(page('study-600/recount.json'));
const scenario=id=>JSON.parse(page(`lab/scenarios/${id}.json`)).recordings;
const pair=JSON.parse(read('native/owner-runs/live-a945169e54dbdb9c/pair.json'));
const signed=value=>(value<0?'−':'+')+Math.abs(value*100).toFixed(1);
const bound=value=>(value<0?'−':'')+Math.abs(value*100).toFixed(1);

test('home page: the opening follows pair.json and the study rows follow the manifest',()=>{
  const html=page('index.html');
  const [a,b]=pair.runs;
  const lanes=html.split('<div class="strip-lane').slice(1).map(part=>part.split('</div>')[0]);
  pair.runs.forEach((run,index)=>{
    const events=run.stage_events.filter(event=>event.frame<run.controls);
    const expected=events.map((event,at)=>[event.frame,events[at+1]?.frame??run.controls]);
    assert.deepEqual([...lanes[index].matchAll(/<i[^>]*--a:(\d+);--b:(\d+)/g)].map(match=>match.slice(1).map(Number)),expected);
    const recovery=events.filter(event=>event.stage.startsWith('recovery')).length;
    assert.equal(lanes[index].split('class="rec"').length-1,recovery);
  });
  for(const run of pair.runs)assert.deepEqual([run.attempt.frame+1,run.attempt.applied_controls],[47,1]);
  assert.deepEqual([a.controls,a.terminal_reason,b.first_success,b.controls,b.stack_after_retreat],[48,'geometric_hold_lost',137,145,true]);
  const last=a.frames[48];
  const captions=html.split('<div class="caption">').slice(1).map(part=>text(part.split('</div>')[0]).trim());
  assert.deepEqual(captions,[
    `A stopped at F${a.controls} Both arms had to stack the red cube on the teal one. A’s cube was slipping out, so the standard controller ended its run. What A would have done next is unknown.`,
    `B picked it up again It backed away, let the cube settle, gripped it again and stacked it at F${b.first_success}. The stack was still standing at F${b.controls}.`,
  ]);
  has(html,'One matched pair from the later controller, not a benchmark result');
  assert.ok(a.frames[47].source[2]-last.source[2]>.005);
  const bars=[...html.matchAll(/class="result wide-result"[\s\S]*?--k:(\d+)[\s\S]*?class="count num">(\d+) /g)].map(match=>match.slice(1).map(Number));
  assert.deepEqual(bars,['unprotected','today','both'].map(key=>[counted.stacked[key],counted.stacked[key]]));
  const gain=counted.differences['both - today'],missed=counted.cases-counted.stacked.today;
  has(html,`failed ${missed} of ${counted.cases} disturbed cases`,`rescued ${gain.gained} of those ${missed}`,`added ${gain.points.toFixed(1)} points, 95% interval ${gain.low.toFixed(1)} to ${gain.high.toFixed(1)}`,
    `alone stacked ${tally('unprotected')} and the fixed rule ${tally('reference')}`,`none of the ${cases.length-tally('reference')} cases`);
  has(html,`a fixed retry stacked ${core.fixed_retry.successes}, the selected DQN ${core.dqn_seed_1.successes} and no recovery ${core.no_recovery.successes}`);
  const {study:_,...rest}=study.paired_dqn;
  for(const {difference,ci95} of Object.values(rest))has(html,`${signed(difference)} points [${ci95.map(bound).join(', ')}]`);
});

test('288 cases: the replay files, the recount and the outcome table agree',()=>{
  assert.deepEqual(choices,CHOICES.map(choice=>choice.key));
  assert.equal(cases.length,288);
  assert.deepEqual(Object.fromEntries(choices.map(key=>[key,tally(key)])),recount.stacked);
  const failed=cases.filter(item=>!stacked(item,'reference'));
  const others=choices.filter(key=>!['unprotected','reference'].includes(key));
  assert.equal(failed.filter(item=>others.some(key=>stacked(item,key))).length,recount.failures_rescued_by_another_recovery_choice);
  assert.equal(cases.filter(nothingStacked).length,recount.stacked_by_no_choice);
  assert.equal(cases.filter(item=>item.decide===null).length,recount.fault_never_happened.length);
  const [head,...rows]=page('study-288/outcomes.csv').trim().split('\n').map(line=>line.split(','));
  assert.deepEqual(head.slice(6),choices);
  rows.forEach((row,index)=>assert.deepEqual(row.slice(6),cases[index].choices.map(choice=>choice[2])));
  for(const item of cases){
    const frames=item.shared+item.frames.reduce((total,count)=>total+count,0);
    assert.equal(readFileSync(new URL(`website/dist/study-288/runs/${item.id}.bin`,root)).length,frames*scale.length*2,item.id);
  }
});

test('288 cases: the study page shows the recounted figures',()=>{
  const html=page('study.html');
  const show=value=>(value<0?'−':'')+Math.abs(value).toFixed(1);
  for(const key of choices){
    const row=html.split(`<tr data-choice="${key}">`)[1].split('</tr>')[0];
    assert.ok(row.includes(`--k:${recount.stacked[key]}"`),key);
    const gap=recount.points_against_fixed_rule[key];
    has(row,CHOICES.find(choice=>choice.key===key).name,String(recount.stacked[key]),!gap?'the comparison':key==='force_regrasp'?'same moves as the rule':gap.some(Boolean)?`${show(gap[0])} [${show(gap[1])}, ${show(gap[2])}]`:'no change in any case');
    if(gap&&!gap.some(Boolean))assert.ok(cases.every(item=>stacked(item,key)===stacked(item,'reference')),key);
  }
  const failed=cases.filter(item=>!stacked(item,'reference')),ending=(item,name)=>item.choices[1][2]===name;
  const real=failed.filter(item=>item.decide!==null),quiet=cases.filter(item=>item.decide===null);
  has(html,`from ${recount.stacked.unprotected} to ${recount.stacked.reference} of 288`,`any of the ${failed.length} cases`,`ten, ${recount.stacked_by_no_choice} cases`,`never happened, ${quiet.length} cases`,
    `In ${failed.filter(item=>ending(item,'holding')).length} of the ${failed.length} failures`,`The ${real.length} failures with a fault come from just ${new Set(real.map(item=>item.seed)).size} starting layouts`,`about ${Math.round(100*(1-.05**(1/real.length)))}%`);
  assert.equal(failed.filter(item=>ending(item,'holding')&&item.decide===null).length,6);
  assert.deepEqual([quiet.filter(item=>stacked(item,'reference')).length,quiet.filter(item=>!stacked(item,'reference')).length],[3,6]);
  assert.equal(recount.lost_by_fixed_rule.length,2);
  assert.equal(recount.regrasp_first_made_the_same_moves_as_the_rule,recount.cases_with_a_fault);
  assert.equal(real.length,recount.failures_with_a_fault);
  has(html,`The fault struck in ${recount.cases_with_a_fault} cases`,`in all ${recount.cases_with_a_fault} cases with a fault`,`changed the first move in ${recount.of_those_realign_first_changed_the_first_move} of the ${recount.failures_with_a_fault} failures`);
  has(page('index.html'),`The fault struck in ${recount.cases_with_a_fault} of them`);
  has(page('research.html'),`The fault struck in ${recount.cases_with_a_fault}`);
  const regrasp=cases.filter(item=>item.decide!==null).map(item=>item.choices[choices.indexOf('force_regrasp')][3][0]?.[0]);
  has(page('decide.html'),`In ${regrasp.filter(move=>move==='realign').length} of the ${regrasp.length} cases a regrasp was not possible`,`In ${regrasp.filter(move=>!move).length} no recovery move started`);
  const wait=recount.steps_from_fault_to_first_move,moved=wait.at_once+wait.one_step+wait.longer;
  has(html,`in ${wait.at_once+wait.one_step} of ${moved} cases, and within ${(wait.longest*.05).toFixed(2)} s in all of them`);
  const weak=cases.filter(item=>item.fault==='grip'&&item.strength==='low');
  has(html,`${weak.filter(item=>stacked(item,'unprotected')).length} of those ${weak.length} cases finished when left alone`);
});

test('600 cases: the replay files, the recount and the outcome table agree',()=>{
  const [head,...rows]=page('study-600/outcomes.csv').trim().split('\n').map(line=>line.split(','));
  const arms=head.slice(5);
  assert.equal(rows.length,counted.cases);
  assert.deepEqual(Object.fromEntries(arms.map((arm,at)=>[arm,rows.filter(row=>row[5+at]==='stacked').length])),counted.stacked);
  const table=new Map(rows.map(row=>[row[0],row]));
  assert.deepEqual(new Set(later.cases.map(item=>item.id)),new Set(rows.filter(row=>row[5+arms.indexOf('today')]!=='stacked').map(row=>row[0])));
  for(const item of later.cases){
    for(const [arm,run] of [['today',item.rule],['both',item.both]]){
      assert.equal(table.get(item.id)[5+arms.indexOf(arm)],run.stacked?'stacked':run.holding?'holding':'not stacked',item.id);
      if(!run.stacked)assert.equal(run.last,200,item.id);
    }
    assert.deepEqual([item.rule.last,item.both.last],item.frames.map(count=>item.shared+count-1),item.id);
    assert.equal(readFileSync(new URL(`website/dist/study-600/runs/${item.id}.bin`,root)).length,(item.shared+item.frames[0]+item.frames[1])*later.scale.length*2,item.id);
  }
});

test('600 cases: the study page shows the recounted figures',()=>{
  const html=page('study.html'),{stacked:sums,clean_stacked:clean,differences,after_the_run:after}=counted;
  const show=([points,low,high])=>`${points<0?'−':'+'}${Math.abs(points).toFixed(1)} [${[low,high].map(value=>(value<0?'−':'')+Math.abs(value).toFixed(1)).join(', ')}]`;
  const same=name=>{const {points,low,high}=differences[name];return show([points,low,high]);};
  const turned=name=>{const {points,low,high}=differences[name];return show([-points,-high,-low]);};
  const shown={unprotected:turned('today - unprotected'),today:'the comparison',carry:same('carry - today'),pickup:same('pickup - today'),both:same('both - today'),dummy:same('dummy - today'),
    both_late_10:turned('both - 0.5 s late'),both_late_20:turned('both - 1 s late'),today_fair:'the comparison',both_fair:same('both - today, fair'),today_grip:'the comparison',both_grip:same('both - today, gripper')};
  assert.deepEqual(Object.keys(shown),Object.keys(sums));
  for(const [arm,range] of Object.entries(shown)){
    const row=html.split(`<tr data-version="${arm}">`)[1].split('</tr>')[0];
    assert.ok(row.includes(`--k:${sums[arm]}"`),arm);
    assert.equal(text(row).trim().endsWith(`${sums[arm]} ${range}`),true,arm);
  }
  const gain=differences['both - today'],missed=counted.cases-sums.today,rescued=later.cases.filter(item=>item.both.stacked);
  assert.equal(rescued.length,gain.gained);
  assert.equal(gain.lost,0);
  assert.ok(Object.values(counted.claims).length===7&&Object.values(counted.claims).every(Boolean));
  has(html,`from ${sums.today} to ${sums.both} of ${counted.cases}`,`rescued ${gain.gained} of the ${missed} cases`,`All ${missed} cases the fixed rule failed are here, including the ${missed-gain.gained} that still fail`,
    `rescued ${differences['carry - today'].gained} cases on its own`,`rescued the other ${differences['pickup - today'].gained}`,
    `stacked all ${clean.script} runs that had no fault. The policy alone stacked ${clean.unprotected}`,`in control when ${after.rescued_script_in_control_at_success} of the ${after.rescued} rescues`,
    `${after.rescued_new_move_before_fault} of the ${after.rescued} rescues repaired the policy`,`only the ${after.struck_only.cases} cases where the fault struck without recovery, the gain is ${after.struck_only.points.toFixed(1)} points [${after.struck_only.low.toFixed(1)}, ${after.struck_only.high.toFixed(1)}]`,
    `In ${after.target_side_effect.over_5_mm} of the ${after.target_side_effect.pickup_rescues} pickup rescues`,`by up to ${Math.round(after.target_side_effect.largest_mm)} mm`,
    `${counted.failed_by_every_version} cases were stacked by none`,`the fixed rule stacked ${clean.today} and both new moves stacked ${clean.both}`);
  // The case shown before anyone presses play, and the wording used when a fault struck only in one run.
  const [first]=later.cases.filter(item=>item.both.stacked&&item.both.moves.some(([name])=>name==='carry')),at=frame=>+(frame/20).toFixed(2)+' s';
  has(html,`Case ${first.id}. The cube was shoved away at ${at(first.rule.hit)}`,`to the target from ${at(first.both.moves.find(([name])=>name==='carry')[1])}`,`Stacked at ${at(first.both.last)}`);
  assert.deepEqual([first.rule.stacked,first.rule.holding],[0,1]);
  const late=later.cases.filter(item=>item.rule.hit===null&&item.both.hit!==null);
  assert.equal(late.filter(item=>item.both.stacked).length,after.rescued_new_move_before_fault);
  for(const item of late)assert.ok(['carry','pickup'].includes(item.both.moves[0][0])&&item.both.moves[0][1]<item.both.hit,item.id);
  has(page('research.html'),`The fixed rule stacked ${sums.today}, and two added scripted moves raised that to ${sums.both}`);
  has(page('decide.html'),`Watch two new moves rescue ${gain.gained} later cases`);
});

test('the arm rebuilt from joint angles matches the saved link poses',async()=>{
  const {armPose}=await import(new URL('website/dist/field/shared-clock/arm-poses.mjs',root));
  for(const run of pair.runs)for(const frame of run.frames){
    const built=armPose(frame.observation);
    [...frame.arm.map((at,index)=>[at,built.arm[index]]),...frame.fingers.map((at,index)=>[at,built.fingers[index]])]
      .forEach(([saved,mine])=>saved.forEach((value,axis)=>assert.ok(Math.abs(value-mine[axis])<2e-5)));
    frame.orientation_wxyz.arm.forEach((turn,index)=>assert.ok(Math.abs(turn.reduce((sum,value,axis)=>sum+value*built.facing[index][axis],0))>.999999));
  }
});

test('study page: counts, intervals and paired differences',()=>{
  const html=page('study.html');
  for(const [key,{successes,episodes,success_ci95}] of Object.entries(core)){
    const row=html.split(`data-method="${key}"`)[1].split('</div>')[0];
    assert.ok(row.includes(`--n:${episodes};--k:${successes}`),key);
    const squares=row.split('class="dots"')[1].split('</dd>')[0];
    assert.deepEqual([squares.split('<span').length-1,squares.split('<span class="on">').length-1],[episodes,successes],key);
    has(row,`${successes} /${episodes}`,success_ci95.map(value=>Math.round(value*100)+'%').join('–'));
  }
  for(const {difference,ci95} of Object.values(study.paired_dqn)){
    has(html,`${signed(difference)} [${ci95.map(bound).join(', ')}]`);
    const [from,at,to]=[ci95[0],difference,ci95[1]].map(value=>String(+(value*100).toFixed(1)));
    assert.ok(html.includes(`--from:${from};--at:${at};--to:${to}`));
  }
});

test('study page: detector warnings and the trial 70002 frames',()=>{
  const html=page('study.html');
  const warned=study.physical_failure_episodes-study.missed_advance_alerts;
  assert.equal(html.split('<span class="warned"></span>').length-1,warned);
  assert.equal(html.split('class="squares"')[1].split('</div>')[0].match(/<span/g).length,study.physical_failure_episodes);
  has(html,`calibrated combined detector warned before onset in ${warned} of ${study.physical_failure_episodes}`,`${Math.round(study.median_detected_lead_s*1000)} ms`,`other ${study.missed_advance_alerts} had no`);
  const runs=scenario('core-70002-grasp_disruption-medium');
  for(const key of ['fixed_retry','dqn_seed_1']){
    assert.equal(runs[key].outcome.task_success,true);
    has(html,`stacked · ends ${runs[key].outcome.duration_s} s`);
  }
  assert.deepEqual([runs.no_recovery.outcome.task_success,runs.no_recovery.outcome.duration_s],[false,10]);
  const events=Object.fromEntries(runs.fixed_retry.events.map(event=>[event.kind,event.at_s]));
  for(const [,kind,seconds] of html.matchAll(/event=(\w+)#recordings">([\d.]+) s/g))assert.equal(Number(seconds),events[kind],kind);
});

test('film page: chapters match the caption track and cover the film',()=>{
  const html=page('film.html');
  const seconds=value=>value.split(':').reduce((total,part)=>total*60+Number(part),0);
  const chapters=[...html.matchAll(/data-from="([\d.]+)" data-to="([\d.]+)"/g)].map(match=>match.slice(1).map(Number));
  assert.equal(chapters.length,8);
  chapters.forEach(([from],index)=>assert.equal(from,index?chapters[index-1][1]:0));
  assert.equal(chapters.at(-1)[1],50.8);
  const cues=[...page('field/recovery-study-labelled.en.vtt').matchAll(/(\S+) --> (\S+)/g)].map(match=>match.slice(1).map(seconds));
  assert.equal(cues.length,14);
  for(const [from,to] of cues)assert.ok(chapters.some(([start,end])=>from>=start&&to<=end),`${from}–${to}`);
});

test('labelled film: only the detector wording differs from the earlier captions',()=>{
  const old=page('field/recovery-study-chapters.en.vtt').split('\n\n'),labelled=page('field/recovery-study-labelled.en.vtt').split('\n\n');
  const changed=labelled.filter((cue,index)=>cue!==old[index]);
  assert.equal(labelled.length,old.length);
  assert.equal(changed.length,1);
  assert.match(changed[0],/calibrated combined detector\nwarned early on 6 of 20/);
});

test('methods page: the A3 table and lane facts come from pair.json',()=>{
  const html=page('research.html');
  const [a,b]=pair.runs;
  const mm=value=>(value*1000).toFixed(2)+' mm';
  for(const frame of [46,47,48]){
    const {source,tcp,native}=a.frames[frame];
    const row=html.split(`<th scope="row">F${frame}</th>`)[1].split('</tr>')[0];
    assert.equal(text(row).trim(),[(frame/20).toFixed(2)+' s',native.is_cubeA_grasped,mm(Math.hypot(...source.map((value,axis)=>value-tcp[axis]))),
      mm(source[2]),mm(a.frames[frame-1].source[2]-source[2])].join(' '));
  }
  assert.equal(a.frames.length,49);
  // The two distances are different measures. The stop rule compares the cube with where it sat when the grasp was confirmed.
  const offset=frame=>a.frames[frame].tcp.map((value,axis)=>value-a.frames[frame].source[axis]);
  const held=offset(a.stage_events.find(event=>event.stage==='lift').frame);
  const moved=frame=>1000*Math.hypot(...offset(frame).map((value,axis)=>value-held[axis]));
  assert.ok(moved(47)<14&&moved(48)>14);
  assert.ok(Math.abs(moved(48)-1000*b.event.geometry.offset_error_m)<.05);
  const from=a.frames[a.stage_events.find(event=>event.stage==='lift').frame].source;
  has(html,`which was about ${Math.round(1000*Math.hypot(...a.frames[48].source.map((value,axis)=>value-from[axis])))} mm`);
  assert.match(read('native/controller.py'),/offset_error > \.014/);
  assert.deepEqual(a.frames[48],b.frames[48]);
  has(html,a.terminal_reason,'shifted '+mm(b.event.geometry.offset_error_m)+' from where it sat when the grasp was confirmed','shifted relative to the TCP since the grasp was confirmed. That was '+mm(b.event.geometry.offset_error_m)+' at F48',`through control ${pair.match.through_control}`);
  const stages=Object.fromEntries(b.stage_events.map(({stage,frame})=>[stage,frame]));
  has(html,`settle at F${stages.recovery_settle}, approach at F${stages.recovery_approach}, grasp at F${stages.recovery_grasp}`,`first native success at F${b.first_success}`);
  assert.equal(b.frames[83].native.is_cubeA_grasped,false);
  assert.ok(b.frames.slice(84,stages.release).every(frame=>frame.native.is_cubeA_grasped));
  assert.ok(b.stack_after_retreat&&b.controls===145&&b.frames[145].native.success);
});

test('methods page: benchmark, detector and pair counts',()=>{
  const html=page('research.html');
  const count=(group,method)=>study.groups[group][method].successes;
  assert.deepEqual(['fixed_retry','dqn_seed_1','no_recovery'].map(key=>count('full/core/clean',key)),[6,6,6]);
  assert.deepEqual(['fixed_retry','dqn_seed_1','no_recovery'].map(key=>count('full/nominal/clean',key)),[29,28,28]);
  has(html,`fixed retry ${core.fixed_retry.successes} of 36, selected DQN ${core.dqn_seed_1.successes} of 36, no recovery ${core.no_recovery.successes} of 36`,
    'calibrated combined detector warned before 6 of 20','was 175 ms');
  const {outcome}=scenario('core-70000-source_impulse-high').dqn_seed_1;
  assert.deepEqual([outcome.physical_primitives_completed,outcome.task_success],[2,false]);
  const pairs=JSON.parse(read('website/source/src/recording-index.json')).filter(item=>item.group==='comparison');
  const failed=pairs.filter(item=>!item.valid);
  assert.deepEqual([pairs.length,failed.length,failed[0].delivered],[28,1,false]);
  has(html,'28 pairs','27 pass their technical check');
});

test('every page uses the same menu, and local files it names exist',()=>{
  const menu=['/decide.html','/film.html','/live','/study.html','/experiment.html','/research.html'];
  const dist=new URL('website/dist/',root);
  const pages=['index.html','decide.html','404.html','film.html','study.html','research.html','experiment.html','field/flagship-replay.html',
    ...readdirSync(new URL('reference/',dist)).filter(name=>name.endsWith('.html')).map(name=>'reference/'+name)];
  for(const name of pages){
    const html=page(name);
    assert.deepEqual([...html.split('aria-label="Main navigation"')[1].split('</nav>')[0].matchAll(/href="([^"]+)"/g)].map(match=>match[1]),menu,name);
    for(const [,href] of html.matchAll(/(?:href|src|poster)="(\/[^"?#]*)/g)){
      if(['/','/live','/managed-window.mjs'].includes(href)||href.startsWith('/api/'))continue; // served by viewer/server.mjs
      assert.ok(existsSync(fileURLToPath(new URL('.'+href,dist))),`${name} -> ${href}`);
    }
  }
});

// Every word a visitor reads in these pages has been approved. Added, removed or changed words fail here,
// even when the figures are still right. After an approved edit, change the matching file in approved-copy/.
const APPROVED={home:'website/dist/index.html',decide:'website/dist/decide.html',film:'website/dist/film.html',study:'website/dist/study.html',methods:'website/dist/research.html',lab:'viewer/index.html'};
const wording=file=>text(read(file).split('<body')[1].replace(/<script[\s\S]*?<\/script>/g,' ').replace(/(alt|aria-label)="([^"]*)"[^>]*/g,'>$2<i ')).replace(/^[^>]*>/,'').trim();
for(const [name,file] of Object.entries(APPROVED))test(`${name} page: the wording is the approved wording`,()=>{
  assert.equal(wording(file),readFileSync(new URL(`approved-copy/${name}.txt`,import.meta.url),'utf8').replace(/\s+/g,' ').trim());
});

test('no page claims more than the recordings show',()=>{
  const files=[...Object.values(APPROVED),'viewer/lab.mjs','website/dist/field/shared-clock/opening.mjs','website/dist/field/shared-clock/decide.mjs','website/dist/field/shared-clock/atlas.mjs','website/dist/field/shared-clock/recorded-choices.mjs',
    ...['main','telemetry','session','experimental','archive-replay','placement-replay'].map(name=>`website/source/src/${name}.jsx`)];
  for(const claim of [/\bprov(es?|en|ing)\b/i,/\balways (wins?|works?|succeeds?|recovers?)\b/i,/\bguarantee/i,/\bnever fails?\b/i,/\bA would have (failed|dropped|succeeded|recovered|stacked)\b/i,/\b(on|with) (a )?(real|physical) (robot|hardware)\b/i])
    for(const file of files)assert.doesNotMatch(read(file).replace(/<[^>]+>/g,' '),claim,file);
});
