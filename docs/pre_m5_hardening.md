# Hardening before Milestone 5

This implements the six requested improvements after M4. The frozen base checkpoint, core-v1 dataset, core test split, and original event labels are unchanged. The complete measured receipt is `experiments/results/pre-m5-hardening.json`. No failure classifier, volatility monitor, alert threshold, or RL selector is trained in this batch.

## Coverage expansion and separate evaluation populations

The nominal supplement adds 520 fixed-count episodes: 300 training, 100 validation, 20 calibration-pool, and 100 nominal test episodes. Seeds are 80000–80299, 81000–81099, 82000–82019, and 83000–83099 respectively. Every outcome is retained. Its settings and collection are `configs/rollouts_nominal_supplement_v1.json` and `data/rollouts/stackcube-nominal-supplement-v1/`.

The initial batch added only two training placement events. A separate geometry-conditioned challenge was therefore frozen using core training observations: source/target xy separation 0.055–0.085 m, with target x below source x. The discovery association was three placement failures in five qualifying clean training initializations. No validation/test outcomes were used to choose that rule.

Fresh candidate pools starting at seeds 84000, 85000 and 86000 yielded 40 training, 15 validation and 20 test initializations. Selection examined 780/168/376 candidates and used only initial cube geometry. All selected episodes were run and retained; actors were never repositioned by assignment. The generated explicit seed lists are in `configs/rollouts_geometry_stress_v1.json`, with accepted and rejected candidate records in `experiments/manifests/geometry-stress-selection.json`. Fresh-run initial geometry was checked against every selected record during final verification.

The geometry hypothesis did not reproduce its discovery-set association: placement events occurred in only 1/40 training, 1/15 validation and 1/20 test challenge episodes. This negative finding is retained. It is evidence that the small discovery association was an unreliable enrichment rule.

Across the three versions there are **1,161 episodes and 765 environment seeds**, with no cross-version seed/scenario overlap. The M5 training union has 640 episodes, validation has 175, and the nominal calibration pool has 100 episodes, including 93 successful event-free references. The combined H=15 supervised histories are 44,154 training samples with 1,899 positives, and 11,802 validation samples with 405 positives.

Placement coverage increased from three to **six training cases**, with two validation cases and one geometry-test case. This remains sparse. Placement-specific accuracy and uncertainty remain exploratory; the new collection does not establish reliable subtype performance.

`configs/monitor_data_v2.json` explicitly identifies training/validation/calibration sources. `dataset_registry.py` checks compatible label definitions and rejects overlapping seeds, cases, and initial physical states. It exposes training/validation mixtures through `load_monitor_windows`. Scaling and class weighting must be derived from that training union only.

The three test populations stay separate: core-v1 contains 126 episodes across the original conditions; the nominal supplement has 100 unperturbed episodes; the geometry challenge has 20 conditioned initializations. Report each population independently. The 75 geometry-selected episodes are outside the nominal calibration reference distribution, and their calibration partition is empty.

## Dense label audit and timestamp semantics

The additional audit reviews **every control frame in 13 contiguous segments, totaling 339 inspected frames**. It includes the three original training placement cases, two newly collected placement failures, a missed grasp with transient contact, a drop, a complete stall interval, ordinary successful grasp/placement boundaries, temporary contact loss followed by successful re-grasp, and a validation episode that eventually succeeds after an operational placement event. Selection uses training and validation only.

The source videos and numerical traces match exactly. Artifacts are under `data/audits/pre-m5-v1/`; per-case review notes are in `docs/dense-audit-reviews.json`. The status and complete annotations are in `experiments/results/dense-label-audit.json`. This is an agent visual audit, with no independent human review claimed.

The dense inspection revealed why timestamp roles must remain explicit. A grasp-failure onset is the first qualifying closing attempt, confirmed later by the stable-grasp deadline. A placement-failure onset is an opening command near the target, which can precede actual release. An object-drop onset is the retrospective contact-loss frame, confirmed by later near-floor observations.

`annotation_semantics.py` adds a versioned sidecar interpretation with attempt/onset, criterion-met time, first native loss, and two-frame stable-release evidence. A one-frame contact-query gap followed by recontact no longer qualifies as stable release evidence. Placement subtypes distinguish a release not achieved by the deadline from release without timely task success. These annotations do not replace the frozen training labels.

The validation example at seed 50009 has attempt onset 96, criterion-met time 111, and task success at 113. Its operational placement label disappears under a 20-control deadline instead of 15. The audit stores 10/15/20/25-control deadline sensitivity and flags this case. Future lead-time reporting must distinguish retrospective onset/attempt from criterion-met time and include this sensitivity; a deadline overrun is not an irreversible physical failure.

Successful control segments are named according to the observed behavior. The observed successful grasp delay was only two controls, so the audit does not claim it was close to the 15-control deadline. The temporary-contact-loss success is retained as a genuine hard negative for over-sensitive monitoring.

## Complete-episode scoring API

`iter_causal_episodes` in `rollout_dataset.py` supplies all T causal state/base-command rows and history windows ending at controls 9 through T−1. It keeps the episode tail and post-event decisions independently of supervised label validity. Features contain 48 current/past state values and four current/past base commands; evaluator flags, labels, final outcomes and disturbance identity remain outside the feature tensor.

This interface is used for passive scoring, episode maxima and alarm-rate evaluation. `load_rollout_windows` remains the supervised reader, with the existing future-window and post-onset masks. The separate interface prevents future-label censoring from shortening calibration exposure. Tests verify tail retention, post-event retention, partition ownership, checksums and explicit calibration reference filtering. `scripts/check_full_episode_scoring.py` validates these properties across all 1,161 stored episodes.

Calibration reference filtering is explicit and limited to calibration. The population remains successful, event-free nominal episodes; eventual false-alarm claims must state that conditioning and separately report alarms across all nominal episodes. No threshold is fitted here.

## Longer paired replay checks

The replay matrix requests snapshots at frames 20, 50 and 80 for four development seeds across clean, source-impulse and grasp-disruption conditions. Thirty-three boundaries are active; three requested boundaries occur after task completion and remain recorded as unavailable.

Both restored continuations ran to success or the remaining 200-control limit. **All 33 pairs reproduced exactly**, including observations, actions, phase histories, event timing and evaluator flags. The matrix tracks joint positions, velocities, TCP position, both object positions, rewards, terminal flags and label timing separately. Logs, snapshots and warm-reference traces are under `experiments/hardening/replay-final/`, with the receipt in `experiments/results/replay-matrix.json`.

Warm natural continuations and restored continuations agree on final task success in these 33 cases, while contact/event timing and completion timing can differ. Only six warm/restored comparisons satisfy the unchanged full-observation tolerance, and 30 preserve the complete stepwise outcome/length sequence. These mismatches remain visible. Exact warm contact-state continuation is not established by the saved simulator state.

`verification.paired_continuations` now enforces a restore before **each** branch, including the baseline. A regression test checks the first restoration explicitly. Future intervention-point comparisons must use this protocol, retain each continuation's own labels, and compare the two restored branches. The original warm rollout's future event times cannot be reused as that baseline's paired reference. Full-episode fresh-scene evaluations remain valid observed trajectories.

## Training-seed variability

Three independent BC replicas were trained with seeds 0/1/2, the same 200 demonstrations, gated features, eight-action output chunks and exactly 10,000 updates each. All development evaluations use fresh scenes. The robustness evaluation uses the fixed final checkpoint for every seed, with no selection on these results. The original base checkpoint remains unchanged; the retrained seed-0 parameters exactly match it.

On the same 30 fresh development clean seeds, the replicas achieved 30/30, 29/30 and 30/30 success. On ten matched medium source-impulse seeds, success was 6/10, 3/10 and 9/10. On ten medium grasp-disruption seeds, all three achieved 0/10. The frozen base scored 30/30, 6/10 and 0/10 on those same cells.

Clean behavior was stable in this study, while source-disturbance performance varied substantially with training seed. Three training seeds and ten disturbed scenarios per cell provide limited precision. Do not interpret the shared evaluation seeds as independent pooled model trials. The checkpoints, settings, training logs and manifest are under `data/checkpoints/bc-replicas-v1/`; results are in `experiments/results/bc-training-seed-robustness.json`. These are development robustness results and possible future ensemble members, with no failure monitor claimed yet.

## Version control and one-command verification

The original verified M0–M4 work was saved as local commit `3bf335f13862fa757123b8625f9e31be9abff811`. The hardening changes receive a second local checkpoint after verification. No remote push or publication is performed. `.gitattributes` preserves LF text checkout across Windows/WSL, and generated datasets, videos and checkpoints remain ignored with retrieval/generation metadata retained.

Run from the repository root:

```powershell
.\scripts\verify.ps1
```

This runs all regression tests, verifies every full-episode scoring split and registry, and executes a real WSL learned-policy/controller/paired-restoration smoke test. The final suite has 71 passing tests. The command writes `experiments/results/verification.json` and the JUnit receipt. `-UnitOnly` skips the extra dataset/WSL checks; the foundation tests still require the installed local simulator and demonstration assets. The first full run exposed a Windows-to-WSL path escaping error; it was corrected using direct execution and portable path conversion, and the complete command then passed.

New data can be reproduced using `collect_rollouts.py` and `prepare_rollout_dataset.py` with fresh output paths. Geometry seed selection uses `select_geometry_seeds.py` and the frozen rule, followed by the generated explicit-seed collection config. Replica training/evaluation, dense auditing, and replay each have their named scripts. Read-only complete dataset versions stay intact; resuming collection requires its original source/configuration identity.

The next milestone can use `configs/monitor_data_v2.json`, the verified full-episode reader, and the three measured BC replicas. It must preserve separate test populations, account for dependent episode windows, and qualify placement-specific and deadline-sensitive conclusions.
