# P1 amendment for workspace-guarded regrasp

**Draft for owner review. 2026-12-01.** This amendment proposes one executor change and a full P1 rerun. Separate authorization is required before implementation or simulator execution. The frozen preregistration and the blocked P1 run are the parent records. [Frozen preregistration](../experiments/p1/recovery-opportunity-v1/preregistration.md) · [Blocked P1 result](../experiments/p1/recovery-opportunity-v1/result.json)

## Reason for the amendment

The first P1 run completed calibration, baseline selection, and 20 of 72 pilot cases. In the reference arm for `3100003-source_impulse-high`, the frozen regrasp primitive rejected a target at Y = −0.3000113964 m against the lower workspace limit of −0.300 m. At control index 87, it still proposed `[0, 0, 0, -1]`, which commands zero translation and a close. The runner intercepted the command before native simulator dispatch. Both original gate decisions remain **BLOCKED**. [Stop record](../experiments/p1/recovery-opportunity-v1/errors.jsonl) · [Frozen recovery code](../src/failguard/recovery.py)

## Proposed executor contract

Create a separate P1 research executor in `experiments/p1/recovery-opportunity-v1a-workspace-guard/`. Reuse the frozen V1 recovery configuration and eligibility, stage, bounds, and accounting rules. Give the new executor a distinct implementation identity that includes the digest of the frozen recovery source it uses. Record the configuration and implementation identities separately. Check both when restoring new-run snapshots.

When an active `regrasp` sets `guard_failure = target_outside_workspace`, replace the outgoing command for that control with exactly **`[0, 0, 0, +1]`**. This commands zero translation and opens the gripper in every regrasp stage. If the gripper is holding the cube during lift, opening can release it. Retain the resulting physical outcome. Apply the existing post-control handling to end the attempt unsuccessfully with the same reason. Charge the control once and retain the original intervention charge. Apply the existing policy-return rule. The normal selector may start another attempt later only within its existing eligibility and budget.

For all other conditions, require the same command and state transition as the frozen executor given the same state and observation. Keep the workspace bounds and their comparison semantics. Keep realign, detector and selector scheduling, and the 200-control and two-intervention limits. Other guard reasons, including `unsafe_descent_geometry`, retain their current behavior and their existing integrity stop. A distinct rejected close can still block the rerun. [Recovery configuration](../configs/recovery_v1.json) · [Blocked-run audit](../experiments/p1/recovery-opportunity-v1/run.py)

Route every arm that can attempt physical recovery through the same guarded executor. Rename the exact frozen fixed-retry arm in the new matrix to **fixed retry with original scheduling and guarded regrasp**. It keeps the frozen trigger, priority, and continuation scheduling. The exact frozen arm from the blocked run remains historical evidence and is excluded from new rankings. The unprotected arm and all causal trigger and selector definitions are inherited from the frozen preregistration. [Registered baselines](../experiments/p1/recovery-opportunity-v1/preregistration.md#shared-task-contract-and-baselines)

## Required regression tests

| Test | Required result |
|---|---|
| Archived close at control 87 | Use the captured observation, active regrasp state, and recovery config from the stop record. The frozen command is `[0, 0, 0, -1]` with `target_outside_workspace`. The separate executor returns `[0, 0, 0, +1]` on the same input and reports the same guard reason. |
| Workspace boundaries and regrasp stages | Cover reachable workspace rejections during release, retract, hover, descend, close, and lift. Test targets just inside and outside both horizontal bounds and out-of-range heights where applicable. A workspace rejection always produces zero commanded translation and open grip. Compare accepted boundary commands against V1 using the same observation dtype. |
| Primitive lifecycle and charging | Process one rejected control. Require one control charged, no new intervention, a failed primitive result with the original reason, and cleared active state. Cover both a live successor and a terminal successor. The current policy-return and episode-budget rules must still apply. |
| Behavior outside the amendment | Compare commands and executor state with V1 for a normal regrasp, ordinary realign, one-control waits, and guard reasons other than `target_outside_workspace`. Require equality. Inject a rejected close from another guard and require the auditor to stop before native dispatch. |
| Dispatch and restore | A spy at the native dispatch boundary must see the exact open command for a workspace-rejected regrasp and zero rejected close commands. Verify guarded executor wiring in every physical arm and reject snapshots carrying a different implementation identity before stepping. |
| Accounting and analysis | With synthetic records, require the 2,968 primary slots, the two engineering verification slots, and at most 30 technical retries. Recover the registered gates from fixed fixtures. A missing primary slot, guard bypass, or repeat mismatch produces **BLOCKED**. |

The tests above use archived or synthetic inputs and do not step the simulator. The later, budgeted native verification consists of two engineering slots. Recreate the blocked case and capture the original unprotected post-disturbance anchor. From that anchor, use the frozen combined trigger and fixed-priority selector from the original reference arm with guarded regrasp. Require the same first regrasp at control index 40 and the reproduced workspace rejection at control index 87. Require an open command at native dispatch and the registered failed primitive result. End the engineering continuation after checking that result. Keep its trace outside the scored denominators. A mismatch blocks the rerun before calibration. [Recorded failing input](../experiments/p1/recovery-opportunity-v1/errors.jsonl)

## Full P1 rerun

1. **Freeze the new run.** Before any native controls, record the parent registration, case-list, blind-list, and blocked-run tree digests. Verify the M9 and V2 preservation checks. Freeze this approved amendment, executor and runner source, tests, fixed analysis, runtime contract, and exact case and slot lists in the new directory. Keep the original run, traces, and cumulative resource debit intact.
2. **Pass the regression tests and native verification.** Record test results before the two native verification slots. Keep the dispatch audit active in the entire run. For every workspace-rejected regrasp, require the open vector at command selection and at native dispatch. Keep the original stop on other guard or pairing violations.
3. **Recompute calibration and baseline selection.** Rerun the same 200 clean calibration cases and the same 204 development cases with ten arms each. Recompute single-signal thresholds by the registered rank and require at least 100 eligible clean references per signal. Select only among the eight causal pairs with at least 40 eligible development clean cases and at most 5% passive false alerts. Keep the registered native-success, cost, and ordering tie breaks. An empty qualifying set blocks the run.
4. **Run all 72 opportunity cases and eight scheduled repeats.** Recreate all ten slots per case using the same seed and layout assignments. Restore the shared snapshot after the complete disturbance. Keep the five timing offsets of 0, 2, 5, 10, and 20 controls and both forced first-action branches. Preserve inherited outcomes for terminal or unreached anchors and ineligible assigned actions. Score only the new run. The first 20 cases were observed under the earlier executor, so describe the repeated seed set as development evidence. [Original P1 cases](../experiments/p1/recovery-opportunity-v1/p1-cases.json) · [Registered P1 gate definitions](../experiments/p1/recovery-opportunity-v1/preregistration.md#p1-opportunity-gates)
5. **Verify and report both gates.** Recompute from new records using 20,000 paired whole-seed bootstrap draws within layout and the registered PCG64 seed 3100901. Each track requires at least **10 percentage points** of native success gain, a **positive 95% lower bound**, and wins in **at least three seed groups**. Action selection also requires a regrasp-only win and a realign-only win in different seed groups. Report guard stops, actual intervention timing, and total resource use. Require all primary records, matched repeats, and preservation checks for a scored decision. If an integrity stop interrupts the rerun, retain the partial records and report both gates as **BLOCKED**. End work at the P1 decision.

## Proposed rerun caps and custody

The rerun below requests a new, separately approved P1 allotment. The original debit is **2,442 slots and 324,624 controls**. At the new maximum, the combined recorded debit for both attempts would be **5,442 slots and 924,624 controls**.

| Work | Slots |
|---|---:|
| Native engineering verification | 2 |
| Fresh calibration | 200 |
| Baseline selection, 204 cases × 10 arms | 2,040 |
| Opportunity pilot, 72 cases × 10 slots | 720 |
| Registered repeats | 8 |
| Transient technical retries | 30 |
| **Hard cap** | **3,000** |

Cap the new run at **600,000 executed simulator controls**, **8 wall-clock hours**, and **8 CPU core-hours**. Allow one CPU worker, one compute thread at a time, and zero GPU allocation. Charge failed simulator calls and at most one identical technical retry per slot. A correctly handled workspace rejection is a scored episode event and never a retry reason. Preserve all executed and inherited outcomes and account for each original and retry attempt. Use an append-only ledger with the guard reason, proposed and dispatched controls, primitive result, snapshots, implementation identity, and resource charges.

Before and after the rerun, check the 40 frozen M9 inputs, 241 protected files, 828 M9 episode digests, archived V2 evidence, and the complete blocked P1 tree. Keep the blind case list sealed. The proposed scope ends at P1. Training, blind evaluation, and deployment require separate authorization. [Original preservation receipt](../experiments/p1/recovery-opportunity-v1/preservation-after.json)
