# FailGuard project task breakdown

Based on the supplied MVP specification v1.0 and the verified local setup on 18 November 2026.

The intended outcome is a learned StackCube policy protected by three failure signals, a calibrated alert mechanism, physical recovery behaviors, and a trained sequential DQN recovery selector, supported by reproducible paired experiments and recorded demonstrations.

Checked tasks have been verified in this workspace. Other tasks are planned. Task IDs are stable references for implementation and review. Completion targets below are proposed engineering gates from the specification, subject to the stated pilot decisions.

## Milestone 0 — Development prerequisites

- [x] FG-001 — Install and pin the Windows Python, CUDA PyTorch, ManiSkill, SAPIEN, analysis, and video dependencies. Verify dependency compatibility and a CUDA forward/backward pass.
- [x] FG-002 — Download and verify the official PickCube, StackCube, PushCube, and PegInsertionSide demonstrations. Gather the relevant ManiSkill source and eight cited research papers.
- [x] FG-003 — Verify Windows CPU physics, one-step physical state replay, Vulkan rendering, FFmpeg encoding/decoding, and successful replay of two demonstrations per core task.
- [x] FG-004 — Configure the existing Ubuntu WSL environment for MPLib and end-effector control. Verify motion planning and two successful demonstration conversions per core task.
- [x] FG-005 — Install React/Vite and verify a production build for the future Rescue Lab.

**Completion evidence** — `README.md`, `uv.lock`, `scripts/requirements-wsl.txt`, and the logs and clips in `data/setup-check/`.

## Milestone 1 — Project foundation and experimental contracts

**Depends on** — Milestone 0.

- [x] FG-006 — Establish the implementation repository, package structure, configuration loading, and command-line entry points. Keep generated data and checkpoints outside source control.
- [x] FG-007 — Define the initial observation, action, controller, task phase, and timing contracts. Document each input available to the policy, monitors, and selector, plus the simulator information used by the evaluator. Use the verified joint-position path initially and retain final controller selection as part of the Week 3 baseline/recovery pilot in FG-021.
- [x] FG-008 — Implement reproducible episode execution, configuration snapshots, seeds, checkpoint metadata, step logs, and artifact paths. Enforce a common 200-control-step episode cap for comparisons.
- [x] FG-009 — Benchmark the actual Windows and WSL workflows for step throughput, rendering, policy inference, RAM, VRAM, and CPU/GPU model execution. Select the simulation/training arrangement using these measurements.
- [x] FG-010 — Build and test complete experimental snapshots, including physical, controller, episode, and relevant random-generator state. Verify branched continuations under equal actions and record any simulator drift.

**Completion check** — A configured episode can run, be logged, and be replayed through the selected workflow. The observation/action contract and measured compute limits are documented.

**Verified evidence** — `docs/foundation.md`, the installed CLI, 10 passing regression tests, and the snapshot/benchmark JSON reports in `experiments/results/`. Windows joint-position and WSL end-effector 25-step branches showed zero observed drift in the tested seed-0 cases. A full 200-step Windows logged run also replayed with zero observed drift. Broader contact/seed validation is scheduled in Milestone 9.

## Milestone 2 — Demonstration processing and learned base policy

**Depends on** — Milestone 1.

- [x] FG-011 — Implement `prepare_demos.py`. Convert selected trajectories into the frozen observation/control representation, preserve provenance, and validate finite values, shapes, step alignment, and task outcomes.
- [x] FG-012 — Create train/validation/evaluation manifests split by complete trajectories and initialization seeds. Fit normalization using the training partition and save it with checkpoints.
- [x] FG-013 — Implement the small state-based BC MLP, initially with two 256-unit hidden layers, action bounds, and deterministic evaluation behavior.
- [x] FG-014 — Implement `train_bc.py` with batched data loading, validation, early stopping, checkpoint selection, resumable training, and a saved training configuration.
- [x] FG-015 — Train a PickCube policy and run autonomous held-out evaluation. Save success counts, completion steps, videos, and representative failures.
- [x] FG-016 — Train and evaluate StackCube using a bounded pilot over 50, 100, and 200 demonstrations. Use the specification's initial 30,000–50,000-update cap, adjusted by the measured runtime budget.
- [x] FG-017 — Fix the baseline configuration, tune using development data, and freeze the selected checkpoint and inference settings. Record the baseline's limitations. If clean success stays below roughly 40% after the tuning budget, investigate or replace the baseline before collecting monitor data.

**Completion check** — A learned policy performs StackCube autonomously at a measured success rate on unseen initializations. The clean-success aspiration is at least 70%, with the achieved result reported.

**Verified evidence** — `docs/behavior_cloning.md` and `experiments/results/milestone2.json`. Frozen models achieved PickCube 25/30 and StackCube 28/30 held-out successes with training seed 0 and independent scenes for each evaluation episode. The selected 256/256 MLPs use declared grasp-conditioned state features and end-effector control in WSL. StackCube uses an eight-action output sequence. The 50/100/200-demo sequence-policy pilot reached 6/10, 7/10, and 10/10 development successes. Checkpoints, normalization, provenance, independent episode partitions, success/failure videos, and 20 passing regression tests are saved. Negative pilot outcomes, the corrected evaluation procedure, and excluded trajectories are documented.

## Milestone 3 — Controlled disturbances and failure events

**Depends on** — Milestones 1 and 2.

- [x] FG-018 — Implement observable phase tracking for approach, grasp, lift, alignment, release, and completion, with the input sources documented.
- [x] FG-019 — Implement bounded source-object displacement before grasp, using a physically meaningful perturbation and recording the resulting displacement.
- [x] FG-020 — Implement temporary grasp/control disruption during lifting. Log the affected commands, duration, and physical outcome.
- [x] FG-021 — Pilot both disturbance families at three severity levels. Establish reachability and recoverability, then freeze definitions and phase triggers. Evaluate the PushCube fallback if StackCube lacks a useful baseline or recoverable failures by the Week 3 gate.
- [x] FG-022 — Define and implement grasp failure, object drop, placement failure, stalled execution, and timeout events. Store onset steps and add focused tests for disturbance bounds, timing, and event boundaries.

**Completion check** — The disturbances produce a measured mixture of successful, failed, and physically recoverable episodes. Event definitions and severity settings are frozen before final testing.

**Verified evidence** — `docs/disturbances.md`, `configs/disturbances/protocol_v1.json`, and `experiments/results/milestone3.json`. The 70-episode development pilot retains unreached triggers and matched initial physical hashes. Clean success was 7/10; source-impulse low/medium/high success was 7/10, 3/10, 1/10; grasp disruption was 7/10, 0/10, 1/10. Four selected common-state oracle-assisted physical continuations, starting after confirmed failure, succeeded within 159–164 total controls while their unchanged-policy counterparts failed. These establish feasibility, with deployed recovery work remaining in M7. Two 25-step paired disturbance branches had zero observed drift. Six episode recordings and eight continuation recordings were decoded and audited; 37 regression tests pass. Full-horizon replay velocity-tolerance failures and missing positive placement-failure coverage are explicitly recorded for later validation. StackCube is retained.

## Milestone 4 — Rollout collection and failure-label dataset

**Depends on** — Milestones 2 and 3.

- [x] FG-023 — Implement `collect_rollouts.py` using the frozen unprotected policy. Save observation/action histories, outcomes, event onsets, disturbances, seeds, configurations, and video references.
- [x] FG-024 — Create disjoint rollout manifests for monitor training, validation, calibration, and held-out testing. Split by whole episodes, seeds, and disturbance configurations. Check for overlap automatically.
- [x] FG-025 — Generate failure-within-horizon labels, initially at 15 control steps, with sensitivity datasets at 10 and 25. Censor incomplete future windows and retain timeout as a separate outcome.
- [x] FG-026 — Collect an initial dataset, inspect class balance and coverage, and audit 20–30 failure videos against the labels. Correct systematic boundary errors before expanding collection.

**Completion check** — Versioned datasets and manifests support repeatable monitor training. The specification's collection ranges are planning targets, to be adjusted using observed event coverage and runtime.

**Verified evidence** — `docs/rollout_dataset.md`, `configs/rollouts_v1.json`, `experiments/manifests/rollouts-v1.json`, and `experiments/results/milestone4.json`. All 566 requested episodes completed: 300 training, 60 validation, 80 unperturbed calibration-pool episodes, and 126 test episodes across 170 distinct environment seeds. High severity is reserved for testing. Initial physical hashes, raw traces and event reconstruction are checked. Physical/stall labels are separate at 10/15/25 controls, with incomplete, post-onset and unresolved-candidate windows censored; timeout remains separate. H=15 training has 21,411 usable ten-step histories, including 1,524 positives. Twenty-four failed training episodes from distinct seeds were recorded and visually audited through 144 boundary frames with full trace checks; all rendered observations matched source runs exactly. All three training placement failures were included, with their rarity disclosed. Calibration has 74 successful event-free reference episodes; the entire 80-episode pool is retained. The 57-test regression suite passes. The next milestone trains monitors using these frozen partitions.

## Pre-Milestone 5 — Requested hardening

- [x] FG-H01 — Expand independent nominal/placement coverage while retaining every outcome and preserving the core-v1 test set. Add an explicit multi-dataset training registry and separate evaluation populations.
- [x] FG-H02 — Review dense event segments plus successful/hard-negative controls. Separate attempts, contact evidence and criterion-met times; record deadline-sensitive operational labels.
- [x] FG-H03 — Add a complete-episode causal scoring reader with tail/post-event retention and explicit nominal-reference filtering.
- [x] FG-H04 — Broaden replay checks across seeds, phases and full remaining budgets. Enforce restoration before both experimental branches and retain warm/restored mismatches.
- [x] FG-H05 — Train and measure three independent fixed-budget BC replicas under corrected independent-scene evaluation, retaining the frozen base policy.
- [x] FG-H06 — Create local Git checkpoints and a single verification command covering tests, artifacts and real learned-policy physics.

**Verified evidence** — `docs/pre_m5_hardening.md` and `experiments/results/pre-m5-hardening.json`. Added 595 episodes for 1,161 total, including a separately reported geometry-conditioned challenge. The M5 union has 640 training and 175 validation episodes, with six/two placement cases; the geometry test contains one placement example. Coverage remains sparse, and the enrichment hypothesis did not reproduce its discovery association. Thirteen dense segments (339 frames) include successful controls and an operational label that resolves under a longer deadline. All 33 valid long restored branch pairs reproduce exactly; three requested boundaries are unavailable after completion. Warm/restored timing mismatches are retained. Three BC seeds achieved clean success 30/30, 29/30, 30/30 and medium source-impulse success 6/10, 3/10, 9/10 on paired development scenarios. The complete `scripts/verify.ps1` command passes with 71 regression tests and a real WSL paired-restoration smoke check. Frozen core data/labels/test membership and the base checkpoint are unchanged.

## Milestone 5 — Three failure monitors

**Depends on** — Milestones 2 and 4.

- [x] FG-027 — Freeze the three pre-trained hardening replicas as ensemble members and verify their prediction interface. Training seeds 0/1/2 and fixed 10,000-update checkpoints are already available; keep the evaluated base policy fixed and record each member's role.
- [x] FG-028 — Implement the action-disagreement score over predictions for the same observation and validate its scale across action dimensions.
- [x] FG-029 — Implement action volatility over a rolling 5–10-step window, using training-derived normalization and the declared phase features.
- [x] FG-030 — Implement `train_failure_model.py` for the temporal GRU classifier, initially using 10 observation/action vectors and 64 hidden units. Derive class weights and feature normalization from training data.
- [x] FG-031 — Integrate all scores into the passive rollout logger. Verify window resets, finite outputs, input availability, inference latency, and reproducibility across episode boundaries.

**Completion check** — All three signals operate on held-out rollouts with traceable inputs and saved models. Their measured predictive value is reported separately.

**Verified evidence** — `docs/monitors.md`, `configs/monitor_ensemble_v1.json`, `configs/failure_model_v1.json`, `configs/monitors_v1.json`, and `experiments/results/milestone5.json`. Stateless decoded first-command predictions preserve the frozen base queue. Eight-control volatility uses causal phase reconstruction and training-only normalization. A seed-0 100-update pilot justified a fixed 500-update cap for seeds 0/1/2; the predeclared primary seed 0 selects update 350 using validation only. Separate core/nominal/geometry test scoring retains full causal tails. Core AUROC/AUPRC is 0.607/0.272 for disagreement, 0.776/0.358 for volatility, and 0.853/0.477 for the classifier. The classifier is weaker on nominal and geometry populations, with AUROC 0.673 and 0.581; these results are retained without test-informed tuning. Confidence intervals cluster environment seeds. All 94 regression tests and extended WSL verification pass. Selected clean and disturbed runs preserve physical behavior exactly, offline/live scores agree, and restored monitor branches reproduce. Original data/checkpoint hashes and pre-existing receipts are unchanged. Calibration and alerting remain unimplemented M6 work; placement-specific claims remain exploratory.

## Milestone 6 — Calibration, fusion, and passive detection evaluation

**Depends on** — Milestone 5.

- [x] FG-032 — Implement `calibrate_monitor.py`. Select and freeze thresholds using episode-maximum scores from independent clean calibration episodes, targeting approximately 5% false alarms per clean episode.
- [x] FG-033 — Implement alert state, cooldowns, and signal fusion. Compare individual signals with a declared combined detector. Fit any learned fusion weights using a separate development partition.
- [x] FG-034 — Evaluate AUROC, AUPRC, sensitivity at the declared false-positive operating point, clean episode false alarms, and detection lead time against baseline physical-failure onset. Retain misses and evaluate timeout-only episodes separately.
- [x] FG-035 — Compare fixed and calibrated thresholds, inspect false alarms, and test the frozen detector on held-out episodes. Add regression checks for calibration partitions, alert timing, and lead-time calculations.

**Completion check** — Individual and fused detectors have measured held-out performance and frozen operating thresholds. Report uncertainty and shift conditions alongside the achieved false-alarm rate.

**Measured evidence** — `docs/detection.md`, `configs/detector_protocol_v1.json`, `configs/detector_v1.json`, and `experiments/results/milestone6.json`. Validation-only scaling over 175 complete episodes defines fixed max fusion; 93 clean references from all 100 calibration-pool episodes set strict episode-maximum thresholds. Each calibrated detector alerts on 3/93 references. Combined held-out AUROC/AP is 0.837/0.460 core, 0.797/0.346 nominal, and 0.599/0.079 geometry. Combined pre-onset detections are 20/62, 4/4, and 2/5; clean false alarms are 5/18, 1/96, and 1/14. The core false-alarm rate misses the 5% target. Fixed-threshold comparisons, misses, timeout-only outcomes, seed-cluster uncertainty, and every combined clean false alarm are retained. No test-informed retuning or M5 retraining occurred. Passive alert reset/restoration and real physics equivalence are checked; verification receipts are linked from the M6 report. Sparse positives, placement coverage, operational labels, and degenerate bootstrap intervals limit scientific conclusions. M7 proceeds separately below.

## Milestone 7 — Physical recovery behaviors and fixed baselines

**Depends on** — Milestones 3 and 6. Primitive development can begin after Milestone 3 while monitor work continues.

- [x] FG-036 — Define the recovery executor interface, reachable-state preconditions, action availability, completion conditions, duration limits, and return-to-policy behavior.
- [x] FG-037 — Implement continue and safe abort, including correct episode termination and logging.
- [x] FG-038 — Implement realignment using bounded robot motion. Validate safe retraction, approach alignment, and resumption of the base policy.
- [x] FG-039 — Implement re-grasp using release/reposition/re-approach actions. Validate reachability, collision behavior, and completion conditions in multiple failure states.
- [x] FG-040 — Build no-recovery, fixed-retry, and random-valid-action baselines. Test primitive eligibility, action bounds, the two-intervention limit, and the shared 200-step budget. Measure which recoveries actually help.

**Completion check** — Two distinct physical recovery behaviors execute successfully in qualifying states, with successful and unsuccessful attempts retained in the measurements. Experimental snapshot restoration is recorded as a branching operation.

**Measured evidence** — `docs/recovery.md`, `configs/recovery_v1.json`, `configs/recovery_pilot_v1.json`, and `experiments/results/milestone7.json`. The corrected M6 full verification gate passed with 101 tests before M7 began. The final M7 development pilot retains 36 episodes across six matched medium-disturbance scenarios. Controlled no-recovery/realignment/re-grasp task success is 2/6, 5/6, and 6/6; four retractions and three lifts physically complete, with one guarded-descent failure and a separate post-realignment task failure retained. Frozen-detector no-recovery/fixed-retry/random-valid success is 2/6, 6/6, and 5/6. All runs obey 200 controls and at most two physical attempts. Five decoded recordings reproduce their source traces exactly. Recovery commands, costs, prefixes, eligibility, and stage outcomes independently reconstruct exactly across Windows/WSL. Active cold snapshot branches reproduce. Full verification and preservation receipts accompany the M7 report. These are sparse development feasibility results, not held-out efficacy. M8 proceeds separately below.

## Milestone 8 — Sequential RL recovery selector

**Depends on** — Milestone 7.

**Status at M8 freeze: engineering complete, scientific efficacy unproven pending M9.** FG-041 through FG-044 passed independent verification. FG-045 passed implementation and reproducibility checks, with the scientific qualification below. M9 results are recorded in the next milestone.

- [x] FG-041 — Implement the recovery MDP/SMDP wrapper. Define selector observations, valid actions, primitive execution, transition boundaries, remaining time, and termination/truncation handling.
- [x] FG-042 — Implement rewards and time/intervention costs. Check for spurious aborts, retry loops, and incentives that suppress task completion.
- [x] FG-043 — Implement a small DQN or Double DQN with a target network, replay buffer, epsilon-greedy exploration, action availability, and duration-aware discounting.
- [x] FG-044 — Implement `train_recovery_rl.py` with checkpoints, resumption, environment-step accounting, training curves, and development evaluation. Start with a small interaction pilot, then scale toward the specification's 1,000–3,000 recovery episodes per seed if runtime permits.
- [x] FG-045 — Train and evaluate across three predefined training seeds where feasible. Compare with fixed and random selectors on development scenarios, inspect learned decisions, and freeze the chosen model/settings before final evaluation. Use the specified multi-step Q-learning fallback if DQN remains unstable after a bounded debugging effort. **Qualification:** Implementation and reproducibility passed. Generalizable RL improvement remains inconclusive after the bounded M9 evaluation.

**Completion check** — Saved transitions, parameter updates, exploration logs, Q-values, checkpoints, and learning curves verify sequential Double DQN implementation and training. Greedy improvement is development-only. The selected policy does not outperform fixed retry, and no triggered exploratory training trajectory succeeds. Six development scenarios across three environment seeds do not establish generalization.

**Measured evidence** — `docs/recovery_rl.md`, `configs/recovery_rl_v1.json`, `configs/recovery_selector_v1.json`, and `experiments/results/milestone8.json`. A frozen-executor SMDP uses 72 causal features, valid-action masks, actual option durations and finite-horizon terminal targets. Three predefined Double DQN seeds each ran 12 real-physics training episodes: 84 transitions, 54 nonterminal transitions, 156 TD updates, and 3,472 controls in total. Checkpoints restore their next update exactly; initial parameters change for every seed. Exploratory returns did not improve, so the declared training extension was rejected. Greedy development success changes from 1/6 for each initialization to 5/6, 5/6 and 1/6. Seed 1 is frozen using development-only selection. On the same six matched SMDP scenarios, no-recovery/fixed/random achieve 2/6, 6/6 and 1/6. The selected policy is worse, slower and more intervention-heavy than fixed retry. All exploratory successes occur before any selector decision; the pilot has no successful triggered exploration trajectory. Negative seeds, returns, aborts, costs, coarse seed-cluster uncertainty, scoped runtime measurements and full traces remain retained. The multi-step Q-learning fallback is not invoked because two seeds improve greedy development return and success. Frozen M5–M7 sources, datasets and thresholds remain unchanged. M9 results are recorded below.

## Milestone 9 — Paired evaluation, ablations, and final results

**Depends on** — Milestones 6 and 8, with the snapshot work from Milestone 1.

**Status: engineering complete.** The selected DQN underperforms fixed retry on the measured held-out core scenarios. Its lift over no recovery is uncertain. Generalizable RL improvement remains unproven.

- [x] FG-046 — Freeze the final test manifest, model checkpoints, detector thresholds, disturbance protocol, action budgets, and comparison methods.
- [x] FG-047 — Implement `evaluate.py` for common-state branching and full-episode guarded/unguarded comparisons. Match initial conditions, phases, disturbances, and budgets, and record cases where a scheduled phase is never reached.
- [x] FG-048 — Run clean and disturbed evaluation across both disturbance families, three severity levels, and predefined seeds. The specification proposes 20 matched scenarios per severity cell per seed and 30 clean episodes per seed, expanded for the main comparison if measured runtime permits. The documented runtime budget fixed six core scenarios per severity cell for each frozen DQN seed, 30 nominal clean scenarios, and ten geometry clean scenarios before outcomes.
- [x] FG-049 — Compute success lift, conditional recovery success, false alarms, detection lead time, intervention frequency, unnecessary aborts, completion time, latency, and paired confidence intervals. Preserve failed attempts and unmatched cases in the reporting.
- [x] FG-050 — Complete experiments E1–E10, including signal comparison/fusion, fixed versus calibrated thresholds, recovery selector comparisons, severity, removal of each monitor/recovery behavior, and held-out configurations. Generate measured result files and figures with seed variation.
- [x] FG-051 — Re-run representative configurations, audit paired-state and label assumptions, and review successful interventions, failed interventions, and missed detections. Add focused regression tests for pairing and recovery accounting.

**Completion check** — Results can be regenerated from saved configurations and manifests. All claimed outcomes trace to recorded experiments, including negative findings.

**Measured evidence** — `docs/evaluation.md`, `configs/evaluation_v1.json`, and `experiments/results/milestone9.json`. All 828 frozen jobs completed across 82 scenarios. Disturbed-core success is 19/36 for selected DQN seed 1, 36/36 for fixed retry, and 16/36 for no recovery. Paired seed-cluster 95% intervals give DQN lift of +8.3 percentage points versus no recovery, interval 0 to +19.4, and -47.2 points versus fixed retry, interval -55.6 to -38.9. Nominal clean success is 28/30 for DQN and no recovery, versus 29/30 for fixed retry. Geometry clean success is 8/10 for all three. All E1–E10 results, including signal-removal gains, are retained without changing the frozen system. The established suite passed once with 125 tests and existing physics checks. Independent reconstruction checked 828 records and 816 pairs. Two cold restorations of each of 94 states, eight repeated trajectories, and six decoded, trace-matched videos passed. One evaluator-only snapshot observation correction and its technical duplicate attempt remain documented. No model, threshold, reward, primitive, selector, or partition was retuned. Core intervals use only six environment-seed groups. M10 and M11 have not begun.

## Milestone 10 — Rescue Lab and presentation assets

**Depends on** — Milestone 9 for final results. Playback infrastructure can begin earlier using clearly identified setup recordings.

**Status: engineering complete, prepared locally and not published.** The inspector leads with fixed retry. M9 scientific qualifications and all frozen artifacts remain intact.

- [x] FG-052 — Implement `export_demo.py` to produce paired videos, synchronized risk/action/event timelines, and outcome metadata from real experiment logs.
- [x] FG-053 — Build Rescue Lab with synchronized baseline/guarded playback and selection by disturbance family, severity, and recorded episode.
- [x] FG-054 — Add the three signal traces, calibrated threshold, disturbance/alert/recovery markers, and measured results. Check synchronization and include missed detections or failed interventions.
- [x] FG-055 — Produce the approximately 60-second demonstration and verify captions, selected outcomes, accessibility, and playback. Prepare a free static-hosting build and publish when authorized. The production build is ready locally. Publication was explicitly excluded from this milestone run.

**Completion check** — A viewer can inspect the same recorded scenario with both controllers and connect the displayed intervention to the corresponding logs and results.

**Measured evidence** — `docs/rescue_lab.md`, `rescue-lab/`, and `experiments/results/milestone10.json`. The exporter copies six verified M9 videos unchanged and exports causal pre-control scores, calibrated thresholds, aligned events, native task outcomes, and the full study metrics. Rescue Lab provides synchronized play/pause, seek, restart, speed control, comparison of all three methods, filters, historical traces, and event jumps. It distinguishes primitive completion from task success and preserves the 36/36 fixed, 19/36 DQN, and 16/36 unprotected held-out comparison and its uncertainty. The silent captioned demo is exactly 60 seconds at 20 fps, with genuine footage, labeled replays/crop, and held recorded end frames. Seven Python tests, six Node tests, ten production browser checks, and desktop/mobile, playback-rate, and native-caption checks passed. Vite compiled the production bundle once; final static media and the modal shell were synchronized and checked. All 4,703 pre-existing protected files and shared M9 source hashes remain unchanged. Only two filmed scenarios are available, with no low-severity footage. M11 has not begun, and nothing was published.

## Milestone 11 — Reports, reproducibility, and release

**Depends on** — Milestones 9 and 10.

- [x] FG-056 — Complete the README, architecture, reproduction guide and final results summary, including contracts, reused work, authentic evidence and failure cases.
- [x] FG-057 — Prepare separate Robotics and RL reports with methods, training evidence, uncertainty, ablations and negative results. Faculty approval for cross-course submission remains separate and unconfirmed.
- [x] FG-058 — Prepare dependency locks, source/static packages, exact original evidence archives and checksummed manifests. Verify saved records and an isolated frontend install/build. **Qualification:** A fresh-machine physics bootstrap is not certified. Historical dependency advisories and original archive privacy require release review.
- [x] FG-059 — Prepare source and deployment artifacts, licenses, attribution, AI-assistance disclosure and release instructions for review. **Qualification:** No publication, push, deployment or GitHub release is authorized or performed. Follow the M11 receipt for unresolved release blockers.

**M11 closeout** — `README.md`, `docs/architecture.md`, `docs/reproduction.md`, `docs/robotics_report.md`, `docs/rl_report.md`, `docs/final_results.md`, `docs/v2_archive.md` and `docs/release.md` provide the review material. `releases/m11/` contains local release artifacts and verification receipts. V1 and the five V2 investigations remain byte-preserved. No V2 improvement is promoted, FG-045 retains its learning qualification, and fixed retry remains the strongest demonstrated baseline.

**Completion check** — A reviewer can follow the documented setup, run a saved evaluation configuration, inspect authentic results, and understand the system's limits.

## Optional extensions after the core system works

These tasks are outside the core completion count and can be selected using the remaining time and compute budget.

- [ ] FG-X01 — Add a compact RGB encoder and compare visual and state-based policies with disclosed inputs.
- [ ] FG-X02 — Evaluate ACT as an alternative base policy, then freeze the chosen architecture before any final comparison that uses it.
- [ ] FG-X03 — Add a rule-based selector and contextual-bandit baseline to the mandatory recovery comparisons.
- [ ] FG-X04 — Add intervention-point counterfactual replay using separately recorded continuations.
- [ ] FG-X05 — Evaluate PegInsertionSide after the StackCube objectives are complete.
- [ ] FG-X06 — Add automatic organization of failure videos if it improves analysis or the demo.

## User-owned coordination task

- [ ] FG-U01 — Confirm faculty rules for sharing this project across the Robotics and RL courses. Use the result to determine the report/submission arrangement.

## Dependency order and schedule guide

The main dependency chain runs from prerequisites through foundation, base policy, disturbances, rollout labels, monitors, calibration, recovery, RL, evaluation, demo, and release. Primitive development can overlap monitor work after disturbances exist. Reporting notes and provenance records should be maintained as each milestone produces evidence.

The specification proposes a 10-week, 100–200-developer-hour budget. This remains a planning assumption. Compute time and compatibility fixes may change elapsed duration.

- Week 1 — Finish Milestone 1 using the completed setup.
- Week 2 — Implement the data/training pipeline and establish learned PickCube behavior.
- Week 3 — Establish StackCube behavior, pilot disturbances, and make the task/controller decisions.
- Week 4 — Collect and label rollouts, then implement the monitors.
- Week 5 — Calibrate alerts and evaluate passive detection.
- Week 6 — Validate recovery primitives and fixed/random baselines.
- Week 7 — Train and inspect the sequential RL selector.
- Week 8 — Run the main paired evaluation.
- Week 9 — Complete ablations, audits, and reproducibility checks.
- Week 10 — Finalize Rescue Lab, video, reports, and release artifacts.

## Next implementation batch

M11 documentation, research archiving and local release preparation close the approved work. FG-045 retains its qualification on generalizable RL improvement. Fixed retry achieves 36/36 disturbed-core held-out successes, selected DQN 19/36 and no recovery 16/36. Preserve every original V1/V2 artifact and the frozen Rescue Lab. Review the M11 receipt and release guide before any separately authorized publication. Stop after M11. No optional extension, new training, recovery development, held-out evaluation or deployment follows automatically.
