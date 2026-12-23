# P1 failure audit and harder recovery benchmark preregistration

**Draft for owner review. 2026-12-01.** The audit uses saved P1 records. The proposed benchmark has no measured outcomes. It requires separate approval before implementation or simulator execution. [Amended P1 results](../experiments/p1/recovery-opportunity-v1a-workspace-guard/result.json)

## Audit of the three reference failures

The amended P1 reference was the frozen combined detector with fixed-priority recovery and per-control eligibility checks. It stacked in 69 of 72 cases. I audited the ten recorded branches for each remaining case and checked the relevant control observations against the registered eligibility limits. Control numbers below are pre-action indices. Frame numbers are post-action observations where the native trace or event record uses that clock. [P1 raw records](../experiments/p1/recovery-opportunity-v1a-workspace-guard/records.jsonl) · [Frozen eligibility rules](../src/failguard/recovery.py)

| Case | Observed failure | What the matched branches establish |
|---|---|---|
| `3100002-grasp_disruption-low`, native layout | **No legal start.** The override fired at control 67. The reference alerted at 106 and the evaluator labelled the later drop at frame 152. From controls 68–134 the source was above the 4.5 cm grounding limit. From 135, the TCP exceeded its 30 cm height limit. Regrasp then ran out of time at 143 and realign at 185. The reference used zero interventions. | Every timing branch timed out at 200, including activation at control 68. Both forced-action slots inherited the reference failure because neither action had a legal start. The alert led the labelled drop by 46 controls. That lead left no usable intervention window on this trajectory. [Reference trace](../experiments/p1/recovery-opportunity-v1a-workspace-guard/traces/2394.json.gz) · [Earliest scheduled trace](../experiments/p1/recovery-opportunity-v1a-workspace-guard/traces/2396.json.gz) |
| `3100003-source_impulse-high`, native layout | **Workspace-edge regrasp.** The push brought the source to Y ≈ −29.983 cm. Regrasp began at control 40. The guarded executor opened at control 87 during close and again at 136 during lift, when the target went past Y = −30 cm. Both attempts failed with `target_outside_workspace`. The policy later reacquired the cube and still timed out at 200. | All five timing offsets and forced regrasp failed. Forcing realign at the same control 40 produced the pilot's only additional native success, at 180. Its subsequent regrasp ended with `stage_failed_descend`. The native stack occurred after the policy resumed. This is case-level evidence for a different first action. [Reference trace](../experiments/p1/recovery-opportunity-v1a-workspace-guard/traces/2444.json.gz) · [Matched realign-first trace](../experiments/p1/recovery-opportunity-v1a-workspace-guard/traces/2452.json.gz) |
| `3100007-source_impulse-high`, shifted layout | **Lift without transport to the target.** Regrasp began at control 32 and completed its lift proxy at the boundary at 90. The reference held the cube from frame 73 through 200. The closest horizontal source-to-target gap while grasped was 42.2 cm. It never placed the cube on the target. | All five scheduled timing branches completed the lift proxy and timed out. Forced realign also timed out and finished with a native grasp. The reference still had one unused intervention, and its raised cube made both current primitives ineligible after the lift. The data establish a transport failure on these branches. A carry intervention was outside the tested action set. [Reference trace](../experiments/p1/recovery-opportunity-v1a-workspace-guard/traces/2684.json.gz) · [Matched realign-first trace](../experiments/p1/recovery-opportunity-v1a-workspace-guard/traces/2692.json.gz) |

The timing oracle added zero successes and the action oracle added one in one seed. With 69 reference successes, the most any oracle could add on the registered matrix was 3 of 72, or 4.2 percentage points, against the 10-point gate. These three cases motivate the new test families. Their outcomes and seeds are excluded from calibration, qualifying denominators, and any later confirmation. [Gate and repeat verification](../experiments/p1/recovery-opportunity-v1a-workspace-guard/independent-verification.json)

## Proposed question and harder disturbance set

**Question.** Do stronger, physically plausible disturbances create repeatable opportunities for a better trigger or first action to beat a competent causal reference using the current guarded action library?

Keep the frozen StackCube checkpoint, Panda controller, original table friction, 20 Hz control, 100 Hz physics, 200-control horizon, and two-intervention limit. Use the approved P1 workspace-guarded executor in every recovery arm. Measure native stack-and-release success. Keep physical primitive completion, elapsed controls, and charged attempts as separate measures. [P1 guard contract](p1_workspace_guard_amendment.md)

Run every disturbed seed at all six combinations of the two families below and their three doses. Use a full factorial design. Give all methods the same seeded initial state. Retain terminal and unreached triggers in the primary denominators.

| Family | Fixed trigger and treatment | Three doses |
|---|---|---|
| Outward workspace displacement | Use the registered pregrasp eligibility test from V1. At the first eligible pre-action control, apply one horizontal physics-step impulse along the sign of the source Y coordinate. Use +Y for an exact zero on even seeds and −Y on odd seeds. Use the same cube mass, time step, and magnitude formula as V1 high source impulse. Scale the impulse magnitude before converting it to force. | 1.00×, 1.25×, and 1.50× the V1 high magnitude |
| Grasp disruption during transport | Mark the first causal lift when the frozen hold proxy has held for two observations and source Z is above 0.05 m. Apply the override at the first live boundary at least eight controls after that mark with two consecutive hold-proxy observations, source Z at least 0.055 m, and source-to-target XY gap strictly above 0.045 m and at most 0.20 m. Apply the V1 open-gripper override for the dose's consecutive controls after onset. Continue the override if the hold proxy changes. | 1, 2, and 3 controls |

The outward impulse tests guard-edge decisions without changing the workspace. The transport override tests later interruptions without an absolute time trigger. Neither treatment reads future observations or native contact flags. Keep native layout resets for half of each split. Use the existing P1 four-position rotation and 0.065 m target clearance for the shifted half. Preserve the seeded target, source height and orientation, and robot pose. Both layouts use the same disturbance rules. [V1 disturbance protocol](../configs/disturbances/protocol_v1.json) · [P1 layout definition](p0_recovery_preregistration.md#exact-environment-seed-assignments)

## Prespecified data splits and baselines

Ranges include both endpoints. The first half of each range is native layout. The second half is shifted layout. A clean seed contributes one episode without a disturbance. A disturbed seed contributes six cases before method branches.

| Split | Environment seeds | Seed groups | Cases |
|---|---|---:|---:|
| Clean single-signal calibration | 3200300–3200499 | 200 | 200 |
| Disturbed reference selection | 3200500–3200523 | 24 | 144 |
| Clean reference selection | 3200600–3200659 | 60 | 60 |
| Disturbed headroom qualification | 3201000–3201047 | 48 | 288 |
| Clean headroom qualification | 3201200–3201299 | 100 | 100 |
| Reserved disturbed confirmation | 3202000–3202239 | 240 | 1,440 |
| Reserved clean confirmation | 3203000–3203239 | 240 | 240 |

Freeze these lists, the perturbation definitions, code and runtime identities, and the analysis before any rollout. Check the seed inventory against M9, V2, and both P1 runs. Keep reserved confirmation states and outcomes sealed. Do not select individual qualifying cases by observed outcomes or replace failed and unreached cases.

On the reference-selection split, evaluate the four P1 causal triggers crossed with fixed-priority and geometry selectors. Include no recovery and fixed retry with original scheduling and guarded regrasp as descriptive anchors. Recompute the single-signal thresholds on the assigned clean calibration split with the P1 order statistic, 20-control cooldown, and at least 100 eligible clean traces per signal. Select the strongest qualifying causal pair by the registered rule. Require at least 40 eligible clean development cases and at most 5% passive false alerts. Rank by disturbed success, then lower recovery cost, then the registered trigger and selector order. Stop before qualification if no pair passes. Freeze the selected pair before the qualification split. [Baseline definitions and ranking](p0_recovery_preregistration.md#shared-task-contract-and-baselines)

## Qualification and acceptance gates

Use the 288 disturbed qualification cases in the same ten-slot structure as P1. Run the unprotected trace and capture the common first live boundary after the complete disturbance. Run the locked reference, the alternate causal selector under the same trigger, five timing continuations at offsets 0, 2, 5, 10, and 20 controls under the reference selector, and two matched first-action continuations. Preserve the horizon, causal histories, and eligibility masks. An assigned ineligible action inherits the reference outcome. For the 100 clean qualification cases, run the unprotected and locked reference pair.

The timing and action oracles each take the per-case best native outcome of their registered branches and the reference. Each is a hindsight bound for the alternatives tested. Report all scheduled and actual first intervention times, including no legal start. Use 20,000 paired whole-seed bootstrap resamples within layout with PCG64 seed 3200901. Resample complete seed groups with all six cases and paired methods intact. Report the 2.5th and 97.5th percentiles.

| Gate | Required to qualify |
|---|---|
| Disturbance exposure and difficulty | Reach a live post-disturbance anchor in at least 90% of disturbed cases overall and at least 80% in each family-by-layout group. Reference success must be at least 50% and at most 80% on all 288 cases. For at least half of reference failures that reach an anchor, the unprotected continuation must have a control where either physical option is legal under the original workspace and remaining-control rules. Keep other cases in the denominator. |
| Rescue headroom for each track | Oracle success at least 75%. Gain at least **15 percentage points** over the locked reference, with a paired 95% lower bound of at least **5 points**. Require wins in at least **12 environment seeds**, with at least four in each layout and at least three in each disturbance family. |
| Timing-specific evidence | At least **eight distinct winning seeds** must contain a rescue in which a registered delay changed the actual first physical start. A physical start after the reference made zero attempts counts as a change. Report cases where changing scheduled activation left the physical start unchanged. |
| Action-specific evidence | With the trigger held fixed, require four distinct seed groups with a regrasp-only success and four other seed groups with a realign-only success. Count only matched decision states with both actions legal. |
| Clean performance and comparator stability | Require at least 80 eligible clean references and at most 5% passive false-alert episodes, with a 95% Wilson upper bound of at most 10%. The observed clean task-success loss versus unprotected may not exceed 5 points across all 100 clean cases. If the alternate causal selector exceeds the locked reference by 5 points or more on disturbed cases, report an unstable comparator and block qualification under this draft. |
| Contract integrity | Require all registered slots and repeats, zero altered protected digests, zero guard bypasses, zero control or intervention overruns, and restore observation error at most `1e-6`. Any integrity failure stops the run. |

Report outcomes by family, dose, and layout, including unreachable triggers, no legal action before timeout, workspace rejections, completed lifts without native success, and open-gripper realign failures. Preserve failed outcomes. A passed track qualifies this distribution for a separate research proposal. A failed track stays closed under this version. A task that mostly fails after an otherwise successful lift is evidence to examine the action library in a separately registered feasibility study.

The reserved confirmation split remains unopened during qualification. A separate confirmation registration must name the candidate, freeze the comparison and its compute cap, and show at least 90% planned power against zero for a 10-point improvement. Estimate paired per-seed variance from qualification data only. Use 120 reserved seed groups per layout, a per-layout variance floor of 0.01, and the normal planning approximation from P0. If the planned power is insufficient, stop before opening the split. [P0 analysis rule](p0_recovery_preregistration.md#blind-analysis-and-acceptance)

## Proposed budgets, repeats, and preservation

Use one CPU rollout worker, one compute thread, and zero GPU allocation. Measure CPU and wall time, charge every simulator control and attempted slot, and permit one identical retry after a transient technical interruption within the retry caps. Restore saved prefixes without stepping them again. Record both attempts. A failed outcome, unreachable trigger, or legal guard rejection stays in the original slot.

| Stage | Primary slots | Technical retries | Maximum slots | Maximum controls | Wall and CPU caps, each |
|---|---:|---:|---:|---:|---:|
| Calibration and reference selection | 200 + (144 + 60) × 10 = 2,240 | 40 | 2,280 | 456,000 | 6 h |
| Headroom qualification | 288 × 10 + 100 × 2 + 8 = 3,088 | 32 | 3,120 | 624,000 | 8 h |
| **Total proposed** | **5,328** | **72** | **5,400** | **1,080,000** | **14 h** |

The eight repeats use seed 3201000 at the largest outward displacement dose and seed 3201024 at the longest transport dose. Repeat unprotected, locked reference, delay zero, and forced regrasp for each. Verify matched native outcomes, intervention timing, and the trace and restore receipts. Each proposed stage needs authorization. The sealed confirmation split has no execution allotment in this draft.

Create any approved later study in a separate versioned directory. Verify the protected M9 digests, archived V2 evidence, and both complete P1 directory inventories and hashes before and after its execution. Preserve the original blocked P1 verdicts, the amended P1 NO-GO decisions, and their raw traces. This request authorized saved-trace inspection and a draft only. No implementation, experiments, training, or deployment were performed. [Blocked P1 result](../experiments/p1/recovery-opportunity-v1/result.json) · [Amended P1 evidence](../experiments/p1/recovery-opportunity-v1a-workspace-guard/independent-verification.json)
