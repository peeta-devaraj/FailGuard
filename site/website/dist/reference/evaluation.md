# Milestone 9 paired held-out evaluation

M9 evaluates the frozen M8 selector, detectors, base policy, and physical recovery actions. The selected DQN remains seed 1. Seeds 0 and 2 measure variation across the three existing training runs and cannot replace the selected model. No M9 outcome changes a model, threshold, reward, recovery action, or partition.

**Status: engineering complete.** Generalizable RL improvement remains unproven. All FG-046 through FG-051 evidence is archived in [milestone9.json](../experiments/results/milestone9.json).

## Measured held-out findings

All 828 planned jobs completed. The primary disturbed-core comparison contains 36 matched scenarios across six environment-seed groups. Selected DQN seed 1 succeeds in 19/36, fixed retry in 36/36, and no recovery in 16/36. The paired DQN lift versus no recovery is +8.3 percentage points, with a 95% interval of 0 to +19.4. Its difference versus fixed retry is -47.2 points, interval -55.6 to -38.9. DQN seeds 0 and 2 succeed in 18/36 and 16/36. Random-valid succeeds in 14/36. Seed 1 remains selected.

The selected DQN averages 155.81 termination controls and 0.778 physical interventions per disturbed episode. Fixed retry averages 126.92 controls and 0.556 interventions. Among episodes with a physical intervention, DQN task success is 3/16 and fixed retry success is 20/20. All 28 DQN physical action attempts satisfy their completion proxy, but most intervened episodes still fail the task. Neither selected DQN nor fixed retry aborts in these core comparisons.

The strict subset gives DQN and no recovery 5/12 successes each, versus 12/12 for fixed retry. Separate oracle-assisted fixed retry also achieves 12/12, including seven episodes with a physical intervention. Oracle outcomes are not pooled with deployed performance.

Nominal clean success is 28/30 for DQN and no recovery, versus 29/30 for fixed retry. Geometry clean success is 8/10 for all three. Core clean success is 6/6 for all three. Calibrated passive fusion has zero false alarms in six eligible core clean episodes and 28 nominal episodes. It has one false alarm in eight eligible geometry episodes, with a 95% interval of 0 to 37.5%. Zero-event percentile intervals do not establish zero population risk.

On the unprotected core traces, calibrated fusion misses 14 of 20 physical-event episodes. Its median lead among the six detected episodes is 3.5 controls, or 0.175 seconds. Core H15 AUROC is approximately 0.540 for ensemble disagreement, 0.761 for volatility, 0.826 for the classifier, and 0.826 for fusion. Nominal and geometry ranking results remain separate and have only two physical-event episodes each. The fixed normalized threshold raises core clean false alarms to 4/6 while detecting 8/20 physical-event episodes, versus 6/20 for calibration.

All eight ablations use the same 36 disturbed core scenarios. Removing continue gives 14 successes, abort 19, realign 16, regrasp 19, ensemble score 23, volatility score 21, and classifier score 19. The fixed-threshold DQN gives 12. Ensemble removal improves success by 11.1 percentage points in this sample, interval +2.8 to +22.2. It changes trigger and selector contributions together and does not isolate a single causal mechanism. This held-out finding does not change the deployed model or component choices. The [severity figure](../experiments/results/milestone9-severity.png) and [ablation figure](../experiments/results/milestone9-ablations.png) show measured points and uncertainty.

The established suite passed once with 125 tests and existing physical checks. Independent reconstruction passed for 828 records and 816 pairs. Every full and strict pair has matching disturbance onset and trigger reach in this sample. Two real cold restorations of each of 94 states agree between branches. The maximum difference from a saved physical state is approximately `1.49e-8`. Eight fixed-prefix trajectories and six representative rendered trajectories reproduce exactly. Event-frame review covers a successful DQN intervention, a failed task despite completed retractions, and a missed advance detection.

One technical validation attempt is retained separately from the 828 completed job results. It reaches native task success in 110 controls, as does its corrected repeat. Keeping one result per frozen job avoids duplicate scenario weight. All unsuccessful experimental outcomes remain in the efficacy denominators. The main study, its shared prefixes, and the technical duplicate use 105,380 physical controls. Verification, trajectory reproduction, and video recording are separate work.

## Frozen design and sample budget

`configs/evaluation_v1.json` defines the methods, scenario prefixes, ablations, and uncertainty calculation. `experiments/evaluation/m9-v1/manifest.json` records the complete job list and input hashes before execution.

The bounded design contains 82 scenarios and 828 episode jobs:

- Core: seeds 70000 through 70005, each with a clean episode and both disturbance families at low, medium, and high severity.
- Nominal: 30 clean seeds, 83000 through 83029.
- Geometry: the first ten test seeds from the frozen geometry partition, with clean episodes. This covariate-selected population is reported separately.
- Full episodes: no recovery, fixed retry, random-valid, and frozen DQN seeds 0, 1, and 2 on every scenario.
- Ablations: remove each of the four actions or each of the three monitor signals, plus the existing fixed normalized threshold, on all 36 disturbed core scenarios.
- Strict branches: the three primary methods on the first two core seeds and all six disturbance conditions.
- Oracle-assisted feasibility: confirmed-failure fixed retry on the same two core seeds and disturbance conditions, reported separately.

This is a runtime reduction from the specification's 20 scenarios per severity cell per training seed. The planning budget is 30 minutes of evaluation-loop work. M8's approximately 119 controls per second gives an estimate of 1,392 seconds for the 165,600-control maximum. This estimate excludes process overhead and is not a measured M9 throughput claim. The sample list does not expand or shrink in response to outcomes.

## Pairing and disturbance execution

Every full-episode method restores the same saved physical, controller, policy-queue, detector-history, disturbance, and RNG state. All methods use the same controller contract, phase definitions, 200-control horizon, and two-physical-attempt limit. Recovery stays physical. State restoration only initializes experimental branches.

Full episodes enable the guard from the start. An intervention can change whether or when the disturbance phase is reached. The records retain these differences rather than treating them as perfectly matched disturbance executions.

Strict branches first run an unprotected common prefix to the frozen disturbance eligibility condition. The saved branch includes the cached policy command and detector row. Each continuation restores this state before the same force or gripper override. If the phase is never reached, the common episode outcome remains in the planned denominator, with zero executed continuation controls. Shared prefixes are counted once in physical-work totals.

One contact-rich strict branch exposed a maximum observation recomputation difference of about `5.96e-8` at restoration. The evaluator now preserves the captured causal observation associated with the cached command and detector history. It records the recomputation difference and rejects differences above `1e-6`. The original freeze, failed attempt, and source-only correction remain in `runtime-correction.json` and `attempts/`. The correction changes no experimental setting or controller.

## Metrics and uncertainty

Task success comes from native evaluator feedback. Physical intervention counts include unsuccessful realign and regrasp attempts. Intermediate action completion is reported separately from task completion.

Conditional recovery success is task success among episodes with a physical intervention. The report also conditions on matched baseline failure. Neither quantity alone estimates the causal effect of an intervention. An unnecessary abort means an abort on a scenario whose matched unprotected baseline succeeds.

Clean false alarms use no-disturbance scenarios whose unprotected baseline succeeds without a confirmed physical event. All-clean alert rates include natural failures and timeouts and have a separate denominator. Detection lead time uses only the unprotected logging-only baseline, from a post-disturbance alert strictly before the first physical event onset. Misses, timeout-only outcomes, and pending unconfirmed events remain explicit.

The report contains mean termination controls, success-only completion controls, interventions, additional simulated time at 20 Hz, and instrumented inference latency. Latency estimates average the per-episode time per control or decision. All controllers log passive monitor scores, including no recovery. The component timers therefore describe observed inference costs rather than an uninstrumented baseline speed comparison. The execution timer includes model initialization and record writes. It excludes interpreter startup, imports, later statistics, audits, and videos.

Confidence intervals resample whole environment seeds 1,000 times with the declared RNG seed. Matched families and severities stay together. Success differences use the same cases in both methods. Conditional estimates retain their actual denominators and count undefined bootstrap draws. Intervals based on six core seed groups are coarse and can degenerate at zero or all observed successes.

E2 through E4 compare every individual signal with fusion and fixed with calibrated thresholds on unprotected records. H15 ranking uses the existing censoring rules. The empirical ROC sensitivity at 5% FPR is descriptive and never selects a deployed threshold. E8 and E9 remove components without retraining or recalibration. Their paired differences are against the selected frozen DQN. Signal ablations remove contributions to the trigger and selector inputs. All scores remain computed for audit logging, so these ablations do not measure computational savings.

## Reproduction

Run physics with the existing WSL launcher and one Torch thread, as set by the scripts:

```text
scripts/evaluate.py freeze --output <new-directory>
scripts/evaluate.py run --output <new-directory>
scripts/evaluate.py summarize --output <new-directory>
scripts/check_evaluation.py --root <new-directory> --receipt <new-receipt.json>
scripts/check_evaluation_states.py --root <new-directory>
scripts/reproduce_evaluation.py --root <new-directory>
scripts/reproduce_evaluation.py --root <new-directory> --render
scripts/plot_evaluation.py --root <new-directory> --output <figure-directory>
```

`run --resume` resumes the fixed job list and preserves failed attempts. Freeze and recording commands require fresh output locations. Compressed episode records contain every control, observation, action, score, decision, disturbance, failure event, and primitive outcome. Small consolidated evidence and figures are under `experiments/results/milestone9*`. Representative videos use deterministic outcome strata for inspection and are not estimates of outcome frequency.

The established verification suite runs once in an isolated workspace prepared by `scripts/prepare_m9_verification.ps1`. This preserves previous result receipts. M9 checks then reconstruct metrics from the saved episode records and cold-restore every saved state. M10 and M11 are outside this milestone.
