import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {frameAt,mediaTarget,replaceMethod,filterCases,causalPath} from '../src/playback.mjs';
const manifest=JSON.parse(await readFile(new URL('../../dist/lab/manifest.json',import.meta.url),'utf8'));

test('video PTS maps to the actual post-control frame without advancing a finished recording',()=>{
  assert.equal(frameAt(0,200),0);assert.equal(frameAt(2.95,200),59);
  assert.equal(frameAt(10,147),146);assert.equal(frameAt(7.30,147),146);
  assert.equal(mediaTarget(9,7.35),7.30);assert.equal(mediaTarget(2,7.35),2);
});
test('switching to the opposite method swaps the pair, rather than showing a duplicate',()=>{
  assert.deepEqual(replaceMethod(['no_recovery','fixed_retry'],0,'fixed_retry'),['fixed_retry','no_recovery']);
  assert.deepEqual(replaceMethod(['no_recovery','fixed_retry'],1,'dqn_seed_1'),['no_recovery','dqn_seed_1']);
  assert.throws(()=>replaceMethod(['no_recovery','fixed_retry'],1,'best_dqn'));
});
test('filters expose only the genuinely filmed scenarios and retain an honest empty match',()=>{
  assert.equal(filterCases(manifest.scenarios).length,2);
  assert.equal(filterCases(manifest.scenarios,'source_impulse','high').length,1);
  assert.equal(filterCases(manifest.scenarios,'grasp_disruption','medium').length,1);
  assert.equal(filterCases(manifest.scenarios,'source_impulse','medium').length,0);
  assert.equal(filterCases(manifest.scenarios,'all','low').length,0);
});
test('the detector path reveals neither future values nor invented warmup scores',()=>{
  const points=[{video_s:0,ratios:{r:null}},{video_s:.05,ratios:{r:1}},{video_s:.1,ratios:{r:null}},{video_s:.15,ratios:{r:2}},{video_s:.2,ratios:{r:3}}];
  assert.equal(causalPath(points,'r',0),'');
  assert.equal(causalPath(points,'r',.05),'M4.50,90.00');
  assert.equal(causalPath(points,'r',.15),'M4.50,90.00 M13.50,60.00');
});
test('headline metrics and confidence intervals retain their frozen scientific meaning',()=>{
  const primary=manifest.study.groups['full/core/disturbed'];
  assert.deepEqual(['fixed_retry','dqn_seed_1','no_recovery'].map(m=>[primary[m].successes,primary[m].episodes]),[[36,36],[19,36],[16,36]]);
  assert.deepEqual(manifest.study.paired_dqn.no_recovery.ci95,[0,0.19444444444444445]);
  assert.equal(manifest.study.missed_advance_alerts,14);
  assert.equal(manifest.study.core_seed_groups,6);
});
test('the lead scenario proves fixed retry task success and DQN task failure separately from primitive completion',async()=>{
  const lead=JSON.parse(await readFile(new URL(`../../dist/lab/scenarios/${manifest.scenarios[0].id}.json`,import.meta.url),'utf8'));
  assert.equal(lead.recordings.no_recovery.outcome.task_success,false);
  assert.equal(lead.recordings.fixed_retry.outcome.task_success,true);
  assert.equal(lead.recordings.dqn_seed_1.outcome.task_success,false);
  assert.equal(lead.recordings.dqn_seed_1.outcome.physical_primitives_completed,2);
  assert.equal(lead.baseline_detection.advance_alert,false);
});
