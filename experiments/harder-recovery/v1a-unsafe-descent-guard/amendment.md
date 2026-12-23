# Harder benchmark amendment for unsafe-descent regrasp

**Draft for owner review, 2026-12-01.** This proposal covers one executor change, offline regression tests, and a full rerun of clean calibration and reference selection. Approval is pending. Qualification, confirmation, training, and deployment are outside the proposed scope. [Frozen preregistration](../experiments/harder-recovery/v1-calibration/preregistration.md) · [Frozen registration](../experiments/harder-recovery/v1-calibration/registration.json)

## Reason for the amendment

The blocked run completed all 200 calibration episodes and 674 reference-selection slots. At primary slot 875, the `phase_geometry--fixed_priority` arm hit `unsafe_descent_geometry` during regrasp close at pre-action control 66. The case was `3200511-outward_workspace_displacement-medium`, with native layout and a 1.25× impulse. The source-to-target XY separation was 0.064799 m against a 0.065 m clearance limit. The TCP-to-source XY separation was 0.001236 m, within its 0.025 m limit. The guard selected the current TCP as the translation target, and the frozen close stage still proposed `[0, 0, 0, -1]`. The audit intercepted the command before dispatch. The run remains **BLOCKED** with no selected reference. [Stop receipt](../experiments/harder-recovery/v1-calibration/result.json) · [Frozen executor](../src/failguard/recovery.py) · [Recovery configuration](../configs/recovery_v1.json)

## Proposed executor contract

Place the new executor and runner in `experiments/harder-recovery/v1a-unsafe-descent-guard/`. Reuse the frozen recovery configuration and the amended P1 workspace response. Give the new executor its own implementation identity and bind the identity to its source and the inherited executor sources. Record the configuration identity separately. A snapshot must match both identities before restore and before any native step. [P1 workspace response](../experiments/p1/recovery-opportunity-v1a-workspace-guard/workspace_guard.py)

- When an active regrasp reports `unsafe_descent_geometry`, command exactly `[0, 0, 0, +1]` on that control. This requests zero translation and an open gripper. Apply the same response to the inherited `target_outside_workspace` guard. Use the original geometry comparisons and final guard reason when both checks apply.
- Require the open vector at command selection and at the native dispatch boundary. Check the selected vector before any disturbance override. After the native step, end the attempt with `primitive_completed=false` and the original guard reason. Charge one control and retain the intervention already charged at regrasp start. Clear the active attempt. Use the existing return-to-policy rule on a live successor with time remaining. Keep any native release, drop, or task outcome.
- For commands outside these two regrasp guard responses, require equality with the amended P1 executor given the same state and observation. Carry forward the 200-control horizon, two-intervention limit, eligibility masks, timing, detectors, selectors, and disturbance schedules. Any guard bypass, invalid command, or mismatched completion triggers the registered integrity stop.
- Use this executor in every recovery arm. Keep `original_scheduling_guarded` as the arm ID and label it **fixed retry with original scheduling and both regrasp guards**. The unprotected arm remains passive.

## Required offline regression tests

Use archived and synthetic inputs. These tests use zero native simulator controls. Freeze the test sources and record results before any simulator execution.

| Test | Acceptance criterion |
|---|---|
| Archived unsafe close | Recreate the observation, active regrasp state, control index, and configuration saved at the stop. The workspace-only executor reproduces `unsafe_descent_geometry` and `[0, 0, 0, -1]`. The new executor selects `[0, 0, 0, +1]` with the same guard reason. The fixture reads the archived receipt directly. |
| Geometry boundaries | Cover descend and close. Vary source-to-target XY clearance around 0.065 m and TCP-to-source XY error around 0.025 m, one condition at a time. Exercise equality with the runtime dtype and the frozen comparison semantics. Each rejected case requests the open vector. Each legal case matches the workspace-only executor. If the frozen checks end with `target_outside_workspace`, require that reason and the open vector. |
| Workspace and ordinary behavior | Replay the archived P1 workspace-close fixture and existing workspace, lift, and boundary cases. Require the same open vector and failed result as amended P1. Compare normal regrasp, realign, wait, abort, and passive controls against amended P1 on identical inputs. |
| Dispatch and failure accounting | A dispatch spy sees exactly one open vector on a valid guard response. Tamper with the selected or dispatched vector and require zero native calls. For a live successor, a terminal successor, and a rejection on control 199, require one charged control, one failed result, the same intervention count, and cleared active state. Verify the registered return-to-policy flag and preservation of the native outcome. |
| Wiring, restore, and schedules | Verify the executor identity in every recovery arm and confirm zero interventions under unprotected. Round-trip new snapshots. Reject both historical executor identities and a wrong configuration identity before any native step. Pass the 18 existing offline disturbance and schedule checks. Require the same harder-case doses, onset, duration, snapshot state, and planned slot order. |
| Gates and custody | Use fixed records to exercise 99 versus 100 calibration traces per signal, 39 versus 40 eligible development traces, the exact 5% false-alert boundary, ranking ties, and an empty eligible set. Reject a changed protected digest, an out-of-order or missing slot at completion, an unauthorized stage, and a nontechnical retry. |

## Full calibration and reference-selection rerun

1. **Freeze the amendment.** After approval, record the amendment hash, exact case and slot lists, runner, tests, runtime, source and executor identities, and fixed analysis. Check the source, model, and runtime contract against the parent before native execution. Verify the protected archives and the regression receipts. Create a separate append-only attempt ledger.
2. **Rerun all 200 clean calibration episodes.** Use seeds `3200300` through `3200499`, unprotected. Recompute each signal's threshold as the sorted per-episode maximum at one-based rank `ceil(0.95 × (n + 1))`. An eligible clean episode must succeed natively and have no `grasp_failure`, `object_drop`, or `placement_failure`. Count only eligible episodes with a ready score for the signal in `n`. Require `n ≥ 100` for each signal. Keep the frozen combined threshold `1.9143045213227383`, the phase-geometry threshold `0.5`, strict `score > threshold` alerts, and the 20-control cooldown.
3. **Rerun all 2,040 selection slots in the parent order.** Use disturbed seeds `3200500` through `3200523` at both families and all three doses, for 144 cases. Use clean seeds `3200600` through `3200659`, for 60 cases. In all three ranges, the first half uses native layout and the second half uses shifted layout. Evaluate both descriptive anchors and all eight causal pairs from the same seeded initial state per case. Keep unreachable disturbances, legal guard rejections, timeouts, and native failures in their assigned slots and denominators. [Frozen case list](../experiments/harder-recovery/v1-calibration/calibration-selection-cases.json) · [Frozen slot order](../experiments/harder-recovery/v1-calibration/planned-slots.json)
4. **Verify the archived failure in its scored slot.** On primary slot 875, require the original first regrasp at control 20 and the `unsafe_descent_geometry` rejection at control 66. Check the selected and dispatched open vector, failed result with the same reason, and unchanged intervention count. Continue that episode under the normal scheduler and keep its native outcome. A replay or guard mismatch blocks selection. This check uses the assigned slot. Offline tests are the only preflight regression work.
5. **Apply the original selection rule and stop.** Require at least 40 eligible passive clean development traces. A trigger passes when the number of traces with at least one alert is at most 5% of the eligible denominator. Rank the eligible causal pairs by more native successes on the 144 disturbed cases, then by lower total cost in integer units (`episode_controls + 50 × interventions`). Break ties by trigger order `frozen`, `phase_geometry`, `classifier`, `volatility`, then by selector order `fixed_priority`, `geometry`. Both anchors are descriptive. A calibration gate failure, an empty eligible set, or an integrity stop yields **BLOCKED** and no reference lock.
6. **Verify before issuing a lock.** Recompute thresholds, clean false alerts, and ranking from the new trace records. Require all 2,240 primary slots, zero guard bypasses and budget overruns, restore observation error at most `1e-6`, and passing preservation checks. Report disturbed and clean successes by arm, false-alert numerators and denominator, guard events by reason, retries, controls, and wall and CPU time. On a pass, bind the reference lock to the approved amendment, preregistration, run identity, results, and sealed qualification case-list digest. On a stop, preserve the partial ledger and earliest failing slot. End the authorized work at this report.

## Compute caps and custody

The proposed rerun uses a fresh allotment with the parent caps. The blocked run remains charged for **875 slots and 132,329 controls**. The combined maximum for both runs would be **3,155 slots and 588,329 controls**. [Parent compute receipt](../experiments/harder-recovery/v1-calibration/result.json)

| Work | Maximum |
|---|---:|
| Clean calibration | 200 primary slots |
| Reference selection | 2,040 primary slots |
| Technical retries | 40 slots |
| **Total** | **2,280 slots and 456,000 native simulator controls** |
| Registered wall-clock and CPU limits | 6 hours each |
| Compute allocation | 1 CPU worker, 1 compute thread, 0 GPUs |

Meter regression tests, runner time, and verification against the new wall and CPU caps. Charge each attempted native control and each started slot. Permit one identical retry for a transient `EAGAIN`, `EINTR`, or `ETIMEDOUT` interruption, within the total cap. A guard rejection is a scored event. An integrity violation stops the run. For each guard event, save the case, arm, control index, reason, proposed, selected, and dispatched controls, result, executor identity, and charge.

Before and after the rerun, verify the same 1,813 protected entries for M9, archived V2, and the demo evidence. Verify every file and the complete inventories of both P1 runs and the blocked harder run. For each tree, sort relative POSIX paths and hash the concatenation of each UTF-8 path, a NUL byte, and that file's binary SHA-256 digest. Freeze the per-file manifests for later comparison. Keep the blocked verdict, partial traces, and compute debit in their original directory. Keep the qualification and confirmation lists sealed. [Protected hashes](../experiments/harder-recovery/v1-calibration/protected-sha256.json) · [P1 tree manifests](../experiments/harder-recovery/v1-calibration/parent-trees.json) · [Blocked-run verification](../experiments/harder-recovery/v1-calibration/independent-verification.json)

| Historical run | Files | Tree SHA-256 |
|---|---:|---|
| `recovery-opportunity-v1` | 2,435 | `19bcc2d851802dec5ab5b1624f457643a73b6ea44452b956ac6761c19ab83364` |
| `recovery-opportunity-v1a-workspace-guard` | 2,933 | `c966602f188b073f4f79fe7b0dd4c39ff3e4b291060d81e58613b26662fbbda0` |
| `harder-recovery/v1-calibration` | 898 | `9a7b97c59831faf2845ebc56baa67d242a4b05e965360e13c9f06993ed0e7fbc` |
