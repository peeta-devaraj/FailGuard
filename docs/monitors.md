# Milestone 5 passive monitors

FailGuard records three individual scores around the frozen StackCube base policy. The scores do not select actions. Calibration, thresholds, alerts, fusion and recovery remain later milestones.

## Prediction and timing contracts

`BCPolicy.predict_actions(observations)` returns decoded, clamped commands shaped `[B, 8, 4]` for the frozen StackCube models. It does not read or modify the execution queue. The existing `act` execution path remains unchanged. Three independently loaded replicas, with training seeds 0, 1 and 2, predict from the same current observation. The frozen base remains the sole action source. Replica seed 0 has the same parameters as the base and is counted once in the ensemble.

`PassiveMonitor.observe(observation, base_action, step)` receives observation `o_t` and the base command `a_t` before disturbance application and before physics step `t`. A queued base command is still the command for that control. Ensemble predictions instead query each member afresh at `o_t`. Current externally overridden commands, native evaluator flags, outcomes, event labels, disturbance identity and future observations are absent from this interface.

The monitor reconstructs its own phase with `PhaseTracker.update(o_t, t, a_(t-1))`. At the first control there is no previous command. The phase is a causal geometry proxy, not a native success or grasp label. `monitor_phase` records this reconstructed phase. The existing `task_phase` field keeps its disturbance-tracker semantics.

Each call advances one contiguous decision. Disagreement is available at `t=0`, volatility at `t=7`, and the classifier at `t=9`. Earlier unavailable scores are JSON null with explicit `monitor_validity` flags. Phase transitions preserve the rolling windows. Episode reset clears the phase tracker, previous command, seven transition energies and ten feature rows. Short episodes receive no padding.

## Score definitions and training statistics

`fit_monitor_statistics` reads only the declared training union for fitted values. Its 640 episodes provide 74,760 unique causal control rows. Normalization does not count a row repeatedly because it appears in overlapping histories. Frozen registry identities include all dataset manifests and HDF5 checksums; reading their identities is separate from fitting statistics.

For action dimension `j`, let `s_j = max(training_std(a_j), 0.05)`. The disagreement score is the mean across four dimensions of the population variance across three decoded first-command predictions divided by `s_j`. The mean reduction differs from the MVP's summed squared norm by the fixed factor of four. This declared dimension average preserves ranking and gives equal weight to standardized dimensions. Disagreement is not a calibrated failure probability.

For every within-episode training transition, delta energy is `d_t = mean_j(((a_tj - a_(t-1)j) / s_j)^2)`. The destination phase's mean training energy supplies its normalizer. A phase with fewer than 32 training transitions uses the global training mean. Every denominator is floored at `max(0.01 * global_mean, 1e-6)`. Counts, denominators and floors are saved. All six phases have at least 32 transitions in this training union.

Volatility is the mean of the seven normalized transition energies ending at the current control. Each transition uses its own receiving phase. The score keeps the squared-energy convention and does not take a square root. A constant command has zero volatility even across phase changes. Legitimate transitions and queued-policy chunk boundaries can still produce large scores.

The classifier is one GRU layer with 64 hidden units followed by a scalar logit. Each call uses exactly ten `[observation, base_command]` rows, giving `[10,52]`, with a fresh zero hidden state for that window. Phase is not appended to the learned input. Feature standard deviations have a fixed floor of 0.001. The logged sigmoid is a supervised ranking score; weighted training does not establish probability calibration.

Training uses the frozen H=15 physical-failure targets. There are 44,154 eligible histories and 1,899 positives. Weighted BCE uses `negative_count / positive_count = 22.2511848341`, computed from training only. Stall and timeout are separate outcomes and are not silently added as physical positives. Frozen H=10 and H=25 labels remain available for later sensitivity work.

## Training and selection

`configs/failure_model_v1.json` records the bounded experiment. A 100-update seed-0 pilot established finite optimization and improved validation discrimination. It justified a fixed ceiling of 500 updates for predefined seeds 0, 1 and 2. Each uses CPU PyTorch with one thread, batch 256, Adam at 0.001, gradient clipping at 10, and validation every 50 updates. No GPU training is needed.

Seed 0 is the predeclared primary model. Within each seed, the checkpoint with highest validation AUPRC is selected, with unweighted validation BCE as the tie-break. The selected updates are 350, 450 and 500. Their validation AUPRC values are 0.272909, 0.242606 and 0.271941 against prevalence 0.034316. These windows are correlated and are not independent trials. Training does not inspect calibration or held-out scores for selection. No additional training follows test scoring.

The trainer saves an untrained validation baseline, optimization records, `best.pt`, `last.pt`, a configuration and a summary. The last checkpoint contains optimizer and random-generator state for CPU resumption. Resume rejects changed settings, normalization and dataset identities. Checkpoints carry training statistics and dataset provenance. Runtime loading checks scaling buffers against the statistics artifact and verifies the pinned classifier checksum.

## Runtime and snapshot interfaces

`load_monitor(config_path)` loads the pinned ensemble, statistics and classifier. `run_episode(..., monitor=monitor)` resets the monitor, checks the frozen base checkpoint and controller identity, and records all three scores before intervention and physics. The logger also records monitor identity, phase, validity and measured inference time. Monitoring does not change the 200-control budget.

`snapshot.capture(..., monitor=monitor)` and `snapshot.restore(..., monitor=monitor)` include phase state, rolling histories, transition energies and the next expected decision. A monitor artifact fingerprint prevents restoration into another model bundle. Old snapshots remain usable without monitoring; supplying a monitor requires its recorded state. Recorded-action replay explicitly skips monitor restoration. `paired_continuations(..., monitor=monitor)` restores both branches before execution.

`score_episode(monitor, features)` resets a session and uses the same `observe` operation as live logging. Complete scoring retains every causal row through `T-1`, including final-H and post-event decisions. Supervised masks are used only for training and anticipation metrics, never to shorten score exposure.

## Artifact and command reference

- `configs/monitor_data_v2.json` and `experiments/manifests/monitor-data-v2.json` define and freeze the data populations.
- `configs/monitor_ensemble_v1.json` pins the existing three replica hashes, roles and controller contract.
- `data/monitors/m5-v1/statistics.json` stores fitted training statistics and their identity.
- `experiments/failure-model/m5-v1-seed-{0,1,2}/` contains new GRU artifacts. Existing BC checkpoints are unchanged.
- `configs/monitors_v1.json` pins the primary classifier at `experiments/failure-model/m5-v1-seed-0/best.pt`.
- `scripts/prepare_monitors.py --output <new-statistics-path>` creates statistics without overwriting an existing artifact.
- `scripts/train_failure_model.py --output <new-model-directory> --seed 0 --updates 100 --validation-interval 50` runs the pilot. `--resume --updates 500` extends that run. Seeds 1 and 2 start fresh at the same 500-update cap. Generated settings and `configs/failure_model_v1.json` record the remaining parameters.
- `scripts/evaluate_monitors.py --partition validation --output <new-directory>` and `--partition test` produce full score traces and separate population metrics. The default monitor config is `configs/monitors_v1.json`.
- `scripts/check_monitors.py --latency --output <new-directory>` checks saved interfaces and five repeated full-monitor latency runs. `--physics` adds real paired-policy and restored-monitor checks and requires the established WSL end-effector environment.
- `python -m failguard run --config configs/stack_cube.yaml --controller pd_ee_delta_pos --checkpoint data/checkpoints/stackcube-bc-v1/policy.pt --monitor-config configs/monitors_v1.json` enables passive logging in WSL.
- `scripts/verify.ps1` runs regressions, complete causal scoring, saved-monitor checks, existing WSL replay and monitored WSL physics. `-UnitOnly` omits artifact and extra WSL checks.

Run Python commands through `.venv/Scripts/python.exe` for Windows training and evaluation. Run end-effector physics through `scripts/run-wsl-python.sh` in Ubuntu-22.04. Inference loads no training-only scikit-learn dependency in the WSL environment. Generated binaries and full traces remain ignored; small measured receipts are stored under `experiments/results/`.

A fresh reproduction uses new artifact paths and a separate inference configuration with the regenerated checksums. Training wall-time metadata changes serialized file identities even when model parameters reproduce. The existing frozen inference configuration stays unchanged. The archived artifacts already present in this workspace support independent verification without retraining.

## Task completion evidence

- **FG-027:** `bc.py` adds stateless `predict_actions`; `monitors.py` loads the three hash-pinned replica members from `configs/monitor_ensemble_v1.json`. Analytic decoding, bounds, deterministic predictions, queue independence and replacement-policy rejection pass in `tests/test_monitors.py` and saved-artifact checks. All existing BC files retain their hashes. Three seeds trained on the same demonstrations provide limited ensemble diversity.
- **FG-028:** `monitors.disagreement` compares the three current-observation first commands with training-derived dimension scales. Hand-computed variance/scaling, identical-member zero and member-order tests pass. Core test AUROC/AUPRC is 0.606721/0.271712; nominal is 0.758501/0.352622; geometry is 0.545388/0.074197. Agreement can accompany a bad command, and the weak geometry result is retained.
- **FG-029:** `PassiveMonitor.observe` reconstructs phase and scores the eight-command window. Tests cover training-only unique-row statistics, exact energy/scaling, warmup, previous-command phase timing, transitions, reset and restored state. Core AUROC/AUPRC is 0.776470/0.357875; nominal is 0.741681/0.255262; geometry is 0.669937/0.106115. Legitimate transitions and chunk changes can still look volatile.
- **FG-030:** `failure_model.py` and `scripts/train_failure_model.py` train and load the specified GRU. `tests/test_failure_model.py` covers finite learning, aligned inputs/targets, class weights, serialization, exact CPU resumption and independent ten-row inference. Existing loader/label tests verify causal target alignment. Three fixed-budget checkpoints, logs and settings are saved. The primary core AUROC/AUPRC is 0.852867/0.476578; nominal is 0.673456/0.073462; geometry is 0.580887/0.077983. The core AUROC's seed-cluster 95% interval is 0.836397–0.870792. Sparse nominal/geometry positives give wide intervals, and weighted sigmoid outputs remain uncalibrated.
- **FG-031:** `runtime.py`, `cli.py`, `snapshot.py` and `verification.py` integrate passive logging and state restoration. `scripts/check_monitors.py` verifies exact offline/live scores and unchanged actions, observations, events and outcomes across 103 clean and 200 disturbed controls. Two cold-restored 60-control continuations reproduce monitor scores and physical traces. Five WSL full-monitor latency rounds have p95 values between 0.603 and 0.628 ms; actual logged run p95 values are 3.182 and 3.006 ms, below the 50 ms period. The untimed profile attributes most work to CPU neural calls. These warmed, selected-scenario measurements are not hard realtime guarantees; baseline/run wall times are not presented as a speedup comparison.

The extended `scripts/verify.ps1` passed **94 tests with zero failures, errors or skips**, full registry/causal-data checks, saved-monitor verification, the existing WSL replay smoke test, and monitored WSL physics. Tests run in a byte-identical isolated copy; its 93 checked inputs match the working source/configuration/test files. All 1,249 checked original data/checkpoint files and pre-existing modified verification receipts remain unchanged. Receipts are `experiments/results/milestone5-verification.json`, `milestone5-tests.xml`, `milestone5-preservation.json`, and the consolidated `milestone5.json`.

All 175 validation and 246 held-out test episodes were scored through their final causal rows. Full traces and per-population AUROC/AUPRC with 200 environment-seed bootstrap resamples are under `experiments/monitor-evaluation/m5-v1-{validation,test}/`. Bootstrap draws without both classes have undefined AUROC; the report retains defined-draw counts rather than treating those draws as evidence. `scripts/summarize_milestone5.py` checks these receipts, selected checkpoints and data identities before producing the completion report.

## Interpretation limits

Individual AUROC and AUPRC use the same frozen valid H=15 decision rows from `t>=9`. Separate full score traces retain all other exposure. Confidence intervals resample complete environment-seed groups, retaining matched conditions and overlapping histories together. Core, nominal and geometry test populations are reported separately. No fitted thresholds, fusion, episode false-alarm guarantees or lead-time claims are part of M5.

Placement coverage remains six training, two validation and one geometry-test example. Placement-specific accuracy is exploratory. Operational placement deadlines can precede eventual success; the frozen label is not evidence of irreversible physical failure. The classifier has a supervision advantage over disagreement and volatility. Three GRU seeds provide limited evidence about training variability. Real passive equivalence checks cover selected development scenarios and do not establish invariance under every simulator state.
