import {JAW_GAP_MIN_M} from './admission.mjs';

export const modeOf = config => config?.mode ?? 'conditions';
export const sameConfig = (a,b) => a?.x===b?.x && a?.y===b?.y &&
  a?.experiment===b?.experiment && modeOf(a)===modeOf(b);
export const VERIFIED_COMPARISON='verified_comparison';
export const PROTOCOL_INELIGIBLE='protocol_ineligible';

function requireMatch(value,reason){
  if(!value) throw new Error('Experiment integrity failure. '+reason);
}

function issuedPrefix(run,count) {
  return run.records.slice(0,count).map(row=>row.action);
}

const equal = (a,b) => JSON.stringify(a)===JSON.stringify(b);

function verifyMethodMatch(pair){
  const [left,right]=pair.runs;
  requireMatch(equal(left.initial,right.initial),'The two native starting states differ.');
  if(pair.experiment==='jaw_fault'){
    const treatment=left.attempt;
    const step=treatment?.frame;
    requireMatch(
      Number.isInteger(step)&&step>=0&&step<Math.min(left.controls,right.controls)&&
      treatment.kind==='jaw_fault'&&treatment.eligible===true&&treatment.grasp_at_trigger===true&&
      treatment.applied_controls===1&&treatment.duration_seconds===.05&&treatment.executed_jaw===1&&
      equal(treatment,right.attempt)&&pair.match.through_control===step&&
      left.records[step].action[3]===1&&right.records[step].action[3]===1,
      'The same registered jaw override was not verified in both executions.'
    );
    requireMatch(
      equal(issuedPrefix(left,step+1),issuedPrefix(right,step+1))&&
      equal(left.frames.slice(0,step+2),right.frames.slice(0,step+2)),
      'The native poses or dispatched actions differ through the override.'
    );
    return;
  }
  requireMatch(pair.experiment==='clean'&&equal(left.attempt,right.attempt)&&
    !left.attempt?.applied_controls&&!left.attempt?.applied_substeps&&
    pair.match.clean_exact===true&&right.recovery_controls===0&&right.event===null&&
    equal(left.frames,right.frames)&&equal(issuedPrefix(left,left.controls),issuedPrefix(right,right.controls))&&
    left.terminal_reason===right.terminal_reason&&left.first_success===right.first_success&&
    left.stack_after_retreat===right.stack_after_retreat,
  'The clean runs differ or regrasp activated.');
}

function assertBinding(pair,id,config){
  requireMatch(pair&&pair.id===id&&Array.isArray(pair.runs)&&pair.runs.length===2&&
    pair.runs.every(run=>Number.isInteger(run.controls)&&run.controls>=0&&run.controls<=200&&
      Array.isArray(run.frames)&&run.frames.length===run.controls+1),
  'The recorded pair is incomplete or has a different ID.');
  if(!config)return;

  const methods=modeOf(config)==='methods';
  const samePosition=point=>Array.isArray(point)&&point[0]===config.x&&point[1]===config.y;
  const measuredStart=run=>{
    const p=run.frames[0]?.source;
    return Array.isArray(p)&&Math.abs(100*p[0]-config.x)<=.001&&Math.abs(100*p[1]-config.y)<=.001;
  };
  requireMatch(samePosition(pair.source_cm)&&pair.experiment===config.experiment&&
    pair.surface==='Original'&&pair.seed===61023&&pair.control_hz===20&&
    pair.comparison===(methods?'recovery_methods':'live_condition')&&pair.runs.every((run,i)=>
      samePosition(run.source_cm)&&measuredStart(run)&&run.method===(methods&&i===1?'recovery':'nominal')&&
      run.condition===(methods||i===1?config.experiment:'clean')),
  'The native mode, method, treatment, or measured start differs from the submitted configuration.');
}

export function assertIdentity(pair,id,config){
  assertBinding(pair,id,config);
  if(!config)return pair;
  requireMatch(pair.technical_valid===true&&pair.match?.initial===true&&pair.match?.treatment===true&&
    pair.match?.command_and_pose_prefix===true&&pair.runs.every(run=>
      run.technical_valid===true&&Array.isArray(run.records)&&run.records.length===run.controls&&
      typeof run.terminal_reason==='string'&&run.terminal_reason.length>0),
  'The native execution or matching checks failed. The raw attempts were kept.');
  if(modeOf(config)==='methods')verifyMethodMatch(pair);
  return pair;
}

function noOverride(run){
  return run.event===null&&run.recovery_controls===0&&Array.isArray(run.records)&&run.records.length===run.controls&&
    run.records.every((row,index)=>row.control===index&&row.guard===null&&
      Array.isArray(row.action)&&row.action.length===4&&row.action.every(Number.isFinite)&&equal(row.action,row.nominal_action));
}

function ineligibleJawAttempt(run){
  const attempt=run.attempt;
  const at=attempt?.frame;
  if(attempt?.kind!=='jaw_fault'||attempt.eligible!==false||attempt.applied_controls!==0||attempt.applied_substeps!==0||
    'executed_jaw' in attempt||!Number.isInteger(at)||at<0||at>=run.controls)return false;
  const frame=run.frames[at], row=run.records[at];
  const source=attempt.source_before_m, target=frame?.target;
  if(!Array.isArray(source)||source.length!==3||!source.every(Number.isFinite)||!Array.isArray(target)||
    target.length!==3||!target.every(Number.isFinite)||!Array.isArray(frame.source)||
    frame.source.length!==3||!frame.source.every((axis,i)=>Math.abs(axis-source[i])<=.00001)||
    typeof frame.native?.is_cubeA_grasped!=='boolean'||frame.native.is_cubeA_grasped!==attempt.grasp_at_trigger||
    row.stage!=='transport'||run.records.slice(0,at+1).filter(control=>control.stage==='transport').length!==4)return false;
  const gap=Math.hypot(source[0]-target[0],source[1]-target[1]);
  // Saved target poses are rounded to five decimal places.
  return !attempt.grasp_at_trigger||source[2]<.095||source[2]>.135||gap+.00001<=JAW_GAP_MIN_M||row.nominal_action[3]>=0;
}

export function assertProtocolIneligible(pair,id,config){
  assertBinding(pair,id,config);
  const methods=modeOf(config)==='methods';
  const [left,right]=pair.runs;
  const treatmentRuns=methods?pair.runs:[right];
  const completeStack=run=>Number.isInteger(run.first_success)&&run.first_success>0&&
    run.controls-run.first_success===8&&run.stack_after_retreat===true&&
    run.frames.every((frame,i)=>frame.native?.success===(i>=run.first_success));
  requireMatch(pair.experiment==='jaw_fault'&&pair.technical_valid===false&&pair.match?.initial===true&&
    pair.match?.command_and_pose_prefix===true&&equal(left.initial,right.initial)&&
    (!methods||pair.match.treatment===false)&&equal(left.attempt,right.attempt)&&
    pair.runs.every(run=>noOverride(run)&&completeStack(run))&&
    treatmentRuns.every(run=>run.disturbed===true&&run.technical_valid===false&&
      run.terminal_reason==='jaw_fault_not_delivered:success_retreat_observed'&&
      pair.match.through_control===run.attempt?.frame&&ineligibleJawAttempt(run))&&
    (methods||(left.disturbed===false&&left.technical_valid===true&&left.terminal_reason==='success_retreat_observed'))&&
    equal(left.frames,right.frames)&&equal(issuedPrefix(left,left.controls),issuedPrefix(right,right.controls)),
  'The unpublished jaw-fault evidence did not establish a completed protocol-ineligible pair.');
  return pair;
}

export function classifyCompleted(pair,id,config){
  if(pair?.experiment==='jaw_fault'&&pair.technical_valid===false&&pair.runs?.[1]?.attempt?.eligible===false){
    assertProtocolIneligible(pair,id,config);
    return PROTOCOL_INELIGIBLE;
  }
  assertIdentity(pair,id,config);
  return VERIFIED_COMPARISON;
}
