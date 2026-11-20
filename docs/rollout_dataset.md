# Frozen-policy rollout dataset

Milestone 4 collects the unprotected StackCube policy into an episode-indexed dataset with causal histories, independent partitions, prospective failure labels, and a visual event audit. Collection settings are frozen in `configs/rollouts_v1.json`. The small experiment manifest is `experiments/manifests/rollouts-v1.json`; measured statistics and verification are in `experiments/results/milestone4.json`.

## Episode partitions and provenance

The initial collection contains 566 episodes, generated with the M2 frozen checkpoint and M3 disturbance protocol. Every episode uses a fresh scene and the common 200-control cap. The policy weights and inference settings remain unchanged.

- **Training:** 300 episodes, seeds 40000–40059. Each seed has a clean episode and source/grasp disturbances at low and medium severity.
- **Validation:** 60 episodes, seeds 50000–50011, with the same five conditions and independent initializations.
- **Calibration pool:** 80 unperturbed episodes, seeds 60000–60079. All outcomes are retained. The predeclared nominal reference subset requires success and no confirmed physical/stall event; 74 episodes qualify.
- **Testing:** 126 episodes, seeds 70000–70017. Each seed has a clean episode and both disturbance families at all three severities. High severity is reserved for this split. Low/medium test conditions provide an independent-seed comparison; high severity is an additional configuration shift.

The original demonstration seeds, M2 development/evaluation seeds, and M3 pilot seeds are excluded. An environment seed's conditions stay together in one partition. Disturbance family/severity/seed configurations have unique deterministic case IDs. Audits reject duplicate episodes, seed overlap, prior-seed reuse, calibration perturbations, and high-severity configurations outside testing. Final packing also checks matched initial physical hashes within each seed and rejects identical initial physical states across partitions.

There is no timestep-level train/test split. Paired conditions sharing a seed and adjacent histories are dependent; later uncertainty estimates must account for episode/seed grouping. Test data are reserved for evaluation rather than model or threshold selection. The visual audit uses training data only.

Every raw episode retains its initial experimental snapshot, environment contract, observations, base/executed actions, phases, evaluator information, disturbance records, event onsets/confirmations, terminal outcome, seeds, resolved configuration, and checkpoint identity. Collected files are checksummed. Collection resumption verifies settings, code, scenarios, and existing artifacts; failed attempts stay recorded. The first five official episodes were followed by a successful resume, with no duplicate completed scenarios.

## Files and storage layout

- `data/rollouts/stackcube-v1/manifest.json` is the complete collection index. `raw/<case-id>/<run-id>/` contains per-episode artifacts.
- `data/rollouts/stackcube-v1/audit/` contains 24 recorded reruns, boundary strips, six review pages, and the audit index. Every video links back to the original action-log checksum.
- `data/processed/stackcube-rollouts-v1/episodes.h5` stores one group per case. Observations have T+1 rows; base/executed actions, rewards, phases and terminal flags have T rows. Evaluator-only contact/static flags are stored separately.
- Each group contains physical and stall labels for horizons 10, 15, and 25, validity masks, censor-reason codes, and eligible ten-step history endpoints.
- The processed `manifest.json` identifies split membership, source checksums, labels, outcomes, videos and counts. `collection-manifest.json` preserves the exact collection-index snapshot used for packing.

Large data and videos stay under the ignored `data/` directory. Preflight and development-check folders are excluded from the completed dataset. The feature loader refuses an index marked as preflight.

## Prediction targets and censoring

The primary target is the first confirmed **grasp failure, object drop, or placement failure** in the episode. Stalled execution has its own secondary target. Timeout remains a separate terminal outcome and does not become an early physical-failure label.

At decision time t, a label is positive when the first target onset lies in **(t, t+H]**, with H initially 15 controls (0.75 seconds), plus sensitivity variants at 10 and 25. The onset may be established retrospectively by a later confirmation. Confirmation time does not replace onset time. Failure-event definitions remain those frozen in M3.

Masks exclude:

1. Any window with t+H beyond the last recorded observation, including a confirmed positive with an incomplete H-step window.
2. Times at or after the first target onset. This dataset trains anticipation of the first event; recognition of an ongoing failure is a separate task.
3. Windows containing an unresolved candidate onset, and subsequent times after that possible onset. Missing confirmation at the episode boundary does not establish a negative label.

Invalid values are −1 with a reason code; usable labels are 0 or 1. Histories also require ten recorded frames from the same episode, with no cross-episode padding. A confirmed event stays recorded if later execution improves or ultimately succeeds. Event occurrence and terminal success are separate concepts.

The training partition contains 102 episodes with a physical event: 30 first grasp failures, 69 first drops and three first placement failures. At H=15 there are 21,411 usable ten-step histories, including 1,524 positives (about 7.1%). Training-derived class weights will be needed in M5. Placement coverage is present but sparse: validation has one placement event and testing has none, so placement-specific test metrics are undefined. Three training examples cannot support a precise subtype-performance claim. One validation episode and two test episodes have a physical event followed by eventual success; their event labels are retained. The final receipt reports all splits, horizon variants, censored counts and disturbance reachability.

## Causal monitor inputs

`load_rollout_windows` returns float32 histories shaped `[N, 10, 52]`: the 48-dimensional state observation and four-dimensional **base command** available at each decision. It also returns targets, case IDs, and decision indices separately. The terminal observation is never shifted into the current input.

The feature tensor excludes future observations, evaluator-only grasp/success flags, failure labels, final outcomes, disturbance identity/timing, and current externally overridden commands. The state observation itself includes simulator-provided robot/object geometry under the existing state-based observation contract. Monitor features are richer than the BC policy's engineered nine-dimensional input; this difference is disclosed.

No normalization is fitted during collection or packing. M5 must fit feature scaling and class weights using training data only. The complete HDF5 episode traces remain available for passive scoring. **The supervised future-validity mask must not trim the time interval used for episode-maximum calibration or clean episode alarm rates.** Those calculations need all scoreable decision times, including the episode's final H controls. No detector threshold is fitted in M4.

Calibration reference eligibility is conditioned on successful, event-free nominal execution. Future false-alarm reporting must state that reference population and separately report alarms across all unperturbed episodes, including natural failures. Clean calibration does not establish false-alarm control under the held-out high-severity shift.

## Numerical and visual audits

Packing validates finite values, observation/action shapes, command bounds, contiguous observation chains, timing/seeds, terminal boundaries, file hashes, and exact causal reconstruction of phases, one-shot disturbances, and failure annotations. Every collected episode is checked; pending and unreached disturbances are retained.

The visual selection is fixed to the first 40 training seeds. It selects 24 failed episodes from distinct seeds, cycling through event/family/severity strata. Three placement failures, ten missed grasps, ten drops, and one stall were inspected. All 24 recorded reruns reproduced the original observations exactly, with the same failure onset and confirmation frames. The 4,800-frame recordings were decoded and 144 boundary/terminal frames were visually reviewed alongside the full numerical checks. Per-case notes are in `docs/rollout-audit-reviews.json`, with the machine receipt in `experiments/results/rollout-video-audit.json`.

No systematic boundary error was found in this selected audit. Inspection clarified two operational details: a single transient native grasp flag does not establish the required two-frame stable grasp; placement failures include inability to release after the opening command. One audited episode later re-grasps the cube at the time limit, correctly retaining the earlier missed-grasp event. Requested lifting disturbances that never trigger remain natural-failure cases.

This was an agent visual inspection using boundary strips and complete trace checks. It does not claim independent human review or exhaustive visual inspection of every frame. The sampled audit provides evidence for the operational labels, rather than a measured population label-error rate. The prior M3 contact-sensitive long-replay limitation remains documented; these M4 videos use fresh-scene rendered reruns rather than snapshot-based long action replays.

## Reproduction and use

Run collection/rendering in the verified WSL environment. Use fresh output paths for new versions; `--resume` continues an unchanged existing collection. Packing and feature loading can run in the Windows project environment. The default scripts reference the archived v1 paths, so choose explicit new outputs when reproducing collection and packing.

```powershell
wsl -d Ubuntu-22.04 -- bash <LOCAL_PATH> scripts/collect_rollouts.py --config configs/rollouts_v1.json --output data/rollouts/stackcube-v1-reproduction
wsl -d Ubuntu-22.04 -- bash <LOCAL_PATH> scripts/collect_rollouts.py --config configs/rollouts_v1.json --output data/rollouts/stackcube-v1-reproduction --resume
wsl -d Ubuntu-22.04 -- bash <LOCAL_PATH> scripts/audit_rollout_videos.py --collection data/rollouts/stackcube-v1-reproduction
.\.venv\Scripts\python.exe scripts/prepare_rollout_dataset.py --collection data/rollouts/stackcube-v1-reproduction --output data/processed/stackcube-rollouts-v1-reproduction
.\.venv\Scripts\python.exe -m pytest -q
```

Visual review must precede claiming an audit complete. `finalize_rollout_audit.py` attaches the explicit v1 per-case notes after inspection; additional datasets need their own inspected notes. The summarization script verifies the completed v1 artifacts and writes the reproducibility receipt.

```python
from failguard.rollout_dataset import load_rollout_windows

x, y, case_ids, decision_steps = load_rollout_windows(
    "data/processed/stackcube-rollouts-v1", partition="train", horizon=15
)
```

The next milestone implements the three passive monitors: independently trained BC ensemble disagreement, action volatility, and a supervised temporal failure classifier. It must preserve these episode partitions and input restrictions.
