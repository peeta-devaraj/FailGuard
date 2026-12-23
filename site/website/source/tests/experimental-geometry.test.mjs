import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { createHash } from 'node:crypto';
import { placementCheck, planningPoint } from '../src/experiment-geometry.mjs';
import { validateArchivedRun, validateRun } from '../src/placement-contract.mjs';

const catalog=JSON.parse(fs.readFileSync(new URL('../src/experiment-catalog.json',import.meta.url),'utf8'));
const {setup,fixtures}=catalog;
const verify=p=>placementCheck(setup.bounds,p,setup.target_cm,setup.clearance_cm);

test('current numeric rectangle and clearance keep exact boundary semantics',()=>{
  for(const coords of [[-12,-20],[12,-20],[6.123,-7.817]]) assert.equal(verify(coords).code,'valid');
  assert.equal(verify([12.001,-20]).code,'bounds');
  assert.equal(verify([setup.target_cm[0],20]).code,'clearance');
  assert.equal(verify(['',0]).code,'missing');
  assert.equal(verify([Infinity,0]).code,'missing');
  assert.equal(placementCheck(setup.bounds,[0,-6],[0,0],6).code,'valid');
  assert.equal(placementCheck(setup.bounds,[0,-5.999],[0,0],6).code,'clearance');
});

test('planning mask supplies expansion candidates but cannot admit them to the current request',()=>{
  for(const p of [[-16,-22],[0,-23],[13,-14],[-7,21]]) {
    assert.equal(planningPoint(...p,setup.target_cm),true);
    assert.equal(verify(p).code,'bounds');
  }
  assert.equal(planningPoint(23,23,setup.target_cm),false);
  assert.equal(planningPoint(setup.target_cm[0],22,setup.target_cm),false);
});

for(const fixture of fixtures) test('pinned archive schema and outcome: '+fixture.key,()=>{
  const raw=fs.readFileSync(new URL('../../dist/'+fixture.file,import.meta.url));
  assert.equal(createHash('sha256').update(raw).digest('hex'),fixture.sha256);
  const data=JSON.parse(raw);
  const request={x_cm:fixture.source_cm[0],y_cm:fixture.source_cm[1],surface_ids:fixture.surface_ids,push_enabled:fixture.mode!=='off'};
  assert.equal(validateArchivedRun(data,{setup,request}),data);
  if (!data.demo_implementation_sha256) assert.throws(()=>validateRun(data,{setup,request}),/schema-6 identity/);
  assert.deepEqual(data.surfaces.map(row=>({surface:row.surface.id,methods:row.runs.map(r=>({
    method:r.method,success:r.success,controls:r.controls,
  }))})),fixture.outcomes);
});

