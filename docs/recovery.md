# Milestone 7 physical recovery

M7 implements two bounded physical primitives and three nonlearning baselines. M5/M6 checkpoints, scores, thresholds, data populations, disturbance definitions, and snapshot functions remain unchanged. The corrected full M6 gate passed all 101 tests and physics checks before M7 implementation.

## Executor contract

`RecoveryExecutor` consumes only the declared 48-element state observation, the current base command, and the control index. It returns an end-effector command for the existing `pd_ee_delta_pos` controller. It never receives an environment handle, evaluator flags, future labels, or object setters. Its command translation has norm at most 0.5, corresponding to at most 5 cm per commanded control target. Gripper commands stay in [-1,1]. Physics determines actual motion; commands do not assign poses or velocities.

`configs/recovery_v1.json` fixes a conservative workspace, floor clearance, a 6.5 cm source/target separation requirement for re-grasp, stage tolerances, duration limits, costs, and development scenarios. Physical primitives require both cubes and the TCP inside the workspace, the source on the table, and enough remaining controls for the full primitive. Stages check progress before allowing lateral travel or descent. Descent is rejected if TCP/source horizontal alignment is lost or the target cube is too close. These geometric checks and observed motion provide local reachability/collision evidence, not a general collision-free or IK certificate.

Realignment opens the gripper and retracts vertically toward the greater of 16 cm or the initial TCP height plus 10 cm, capped at 29 cm. It lasts at most 16 controls. Completion requires an open gripper and sufficient achieved retraction. The frozen BC policy then recomputes approach alignment from the new observation.

Re-grasp uses release, vertical retraction, lateral repositioning above the source, guarded descent, closure, and a short lift. Stage limits are 4/12/12/12/8/10 controls, totaling at most 58. Unachieved stage targets or unsafe geometry terminate the attempt with a recorded failure. Completion requires observable source lift, TCP/source proximity, and a closed-width proxy. Native grasp flags are logged only for evaluation; all three completed controlled lifts had native grasp confirmation.

Continue executes base commands for ten controls or the remaining budget. It does not clear the policy queue. Abort executes one zero-translation hold command with the measured gripper opening, then terminates the recovery runner. Logs distinguish this terminal decision from native environment termination. Abort ends simulation execution; it does not claim a universal safety guarantee.

All methods share the original 200-control limit. Only realign/re-grasp attempts count toward the maximum two physical interventions, including unsuccessful attempts. Abort is a terminal hold control; continue is ordinary policy execution. Both remain available at idle decision boundaries, including after the two-recovery limit. They cannot add controls beyond the shared budget. Each physical attempt costs 0.05; each executed control costs 0.001. These are accounting values, not an RL reward model.

Successful or failed physical attempts return to the policy if the episode remains live. Return clears only stale queued BC actions; weights and inference settings remain frozen. The detector retains its causal observation/base-command history across recovery. Post-intervention scores can be out of distribution and are not calibrated guarantees.

## Runtime, baselines, and snapshots

`run_recovery` writes base, selected, and actually executed commands separately. Disturbance application follows selection. The unchanged event evaluator receives the selected command so release intent reflects the command actually requested. The detector still receives the base-policy command before selection, preserving its input contract. Logs include eligibility decisions, rejected requests, stage duration, completion/failure reason, queue resets, native outcomes, physical contact diagnostics, aborts, and costs.

The no-recovery baseline ignores alerts. Fixed retry selects eligible re-grasp, then realignment, then continue. Random-valid selection samples all eligible actions with the declared selector seed, including continue and abort. No learning occurs.

`RecoverySession` exposes the existing policy snapshot interface and saves the base queue, executor state, and selector RNG. Existing `snapshot.capture/restore` and `paired_continuations` remain unchanged. Configuration identity prevents loading another executor's state. Snapshot restoration is used only for experimental setup/replay after evidence episodes, never as a deployed recovery. Four controlled realignment states reproduced two cold five-control branches exactly; the final physics gate also checks active re-grasp state restoration.

## Measured development evidence

The final pilot uses seeds 40000, 40016, and 40029, both frozen disturbance families, and medium severity. It contains 36 complete episodes: three controlled methods and three detector-driven methods over six matched scenarios. Initial physical hashes and natural prefixes match. The controlled trigger uses confirmed evaluator failure, is explicitly oracle-assisted, and is never pooled with detector performance. Two scenarios have no confirmed failure; they remain in every denominator with zero intervention.

Controlled no-recovery succeeds in 2/6 scenarios. Realignment succeeds in 5/6, with four completed physical retractions in four attempts. One completed retraction still ends in task failure at control 200. Re-grasp succeeds in 6/6 scenarios, with three completed lifts in four attempts. Its fourth attempt fails guarded descent after 40 controls; subsequent policy execution succeeds. This is an incomplete primitive, not a successful physical re-grasp.

With the frozen detector, no-recovery succeeds in 2/6, fixed retry in 6/6, and random-valid selection in 5/6. Fixed retry executes four physical attempts over 214 controls; random-valid executes four physical attempts over 64 controls and one additional terminal abort control. The aborted random run ends at control 190. These six matched development scenarios and one selector seed establish feasibility, not held-out efficacy or a reliable policy ranking.

All accepted attempts retain their costs and outcomes. No episode exceeds 200 controls or two physical attempts. Palm net-contact force is logged as a diagnostic; no palm force was observed in these cases. That does not rule out fingertip, arm, or self-contact. Coverage excludes arbitrary orientations, obstacles, off-table objects, and held-out severity/geometry populations.

The exploratory `m7-development-v1` run preceded the abort/final-interval accounting correction and is superseded. The final `m7-development-v2/config.json` records the actual configuration. No held-out results were used for implementation or selection. NumPy scalar promotion differed between Windows 2.4.6 and WSL 1.26.4; explicit Python-float retraction heights preserve the original WSL commands and make independent Windows reconstruction exact.

## Artifacts and commands

`configs/recovery_pilot_v1.json` pins the final pilot receipt. Full traces, snapshots, and five recordings are under ignored `experiments/recovery/`. Recordings include both task outcomes and an incomplete primitive. Every video was fully decoded, and each rendered rerun exactly matched its source actions and observations.

Run physics commands through `scripts/run-wsl-python.sh` in the established Ubuntu environment:

```text
scripts/run_recovery.py --seed 40000 --family source_impulse --method fixed_retry --output <new-directory>
scripts/pilot_recovery.py --output <new-pilot-directory>
scripts/record_recovery.py --pilot <new-pilot-directory>/pilot.json --output <new-video-directory>
```

Scripts refuse existing output directories. `scripts/check_recovery.py` independently reconstructs commands, stage transitions, costs, limits, outcomes, and common prefixes from saved records. `scripts/verify.ps1` runs regression tests, frozen M5/M6 checks, recovery accounting, and real recovery/snapshot checks. Small receipts and consolidated evidence are under `experiments/results/milestone7*`. M8 has not begun.
