export const JAW_GAP_MIN_M=.18;

export function assessTreatment(config,evidence){
  if(config.experiment==='clean')return {state:'not_requested',message:'No disturbance requested.'};
  if(config.experiment==='jaw_fault'){
    const match=evidence.find(row=>row.source_cm[0]===config.x&&row.source_cm[1]===config.y&&row.modes.includes(config.mode));
    if(match)return {state:'known_ineligible',evidence_id:match.id,
      message:`The saved native execution at this exact placement reached ${match.trigger_gap_cm.toFixed(2)} cm from the target at the fault check. The jaw fault requires more than 18 cm. Choose a different placement or treatment.`};
    return {state:'runtime_dependent',
      message:'The reach screen checks placement only. At the fourth transport control the cube must be held, 9.5–13.5 cm above the table and more than 18 cm from the target in the table plane. The nominal jaw command must be closing.'};
  }
  return {state:'runtime_dependent',message:'The reach screen checks placement only. The selected disturbance requires its trigger state during execution.'};
}
