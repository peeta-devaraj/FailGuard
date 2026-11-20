# Milestone 2 behavior-cloning baselines

## Results and scope

The frozen PickCube policy succeeded on 25/30 fresh held-out initializations, or 83.3%, with a 95% Wilson interval of 66.4–92.7%. StackCube succeeded on 28/30, or 93.3%, with an interval of 78.7–98.2%. Both models use training seed 0, 200 demonstrations, and a 200-control-step episode cap. Training-seed variation remains to be measured in later experiments.

The StackCube eight-action pilot reached 6/10, 7/10, and 10/10 development successes with 50, 100, and 200 demonstrations. Selection used seeds 10000–10009, then validation loss to break ties. Both frozen models were selected at update 10000. Final evaluation used seeds 20000–20029 after freezing.

Full episode outcomes, confidence intervals, checkpoint hashes/configurations, data counts, and 16 pilot summaries are in `experiments/results/milestone2.json`. Original curves and optimizer checkpoints are under `experiments/bc/`. Evaluation receipts and four videos per task, including success and failure cases, are under `experiments/bc-evaluation/`.

Final held-out evaluation rebuilds the scene independently for each seed. A review identified contact-cache carryover in the earlier evaluation loop. Re-evaluating the unchanged frozen weights with independent scenes changed PickCube's measured outcome from 20/30 to 25/30. StackCube's outcome stayed 28/30. Earlier receipts are retained in the directories ending in `-shared-scene`. Checkpoint selection scores were recorded under the earlier shared-scene development reset protocol. Current training and evaluation rebuild scenes for each episode, and resumption checks the recorded protocol.

## Data preparation

`scripts/prepare_demos.py` replays official demonstrations into the declared state/action contract. It validates source hashes, finite values, shapes, final outcomes, and alignment of T actions with T pre-action observations and a separate terminal observation. Fresh scene resets clear previous contact queries before the initial observation. The earlier joint-v1 data and unsuccessful pilot remain as diagnostic artifacts. Joint-v2 contains the corrected replay data.

`scripts/prepare_ee_demos.py` invokes ManiSkill's official end-effector conversion in WSL. It maps the source wrist-camera articulation name to the declared Panda articulation, preserves episode/seed partitions, records conversion failures, and excludes trajectories beyond the 200-step budget from fitting.

The final `data/processed/<task>/ee-v1/` datasets contain 220 training, 30 validation, and 30 reserved test demonstrations for PickCube, and 217/29/30 for StackCube. One selected StackCube source trajectory exceeded the budget and three conversions failed. The manifests retain these exclusions. Final rollout measurements use fresh environment seeds.

Split seed 20261118 assigns complete initialization-seed groups. Training subsets of 50/100/200 demonstrations are nested. Feature/action normalization is fitted exclusively on the chosen training subset and saved in each checkpoint. Dataset and manifest hashes protect resumption against changed data. Future action targets stay inside their original episode, with terminal padding repeating the final action.

## Policy decisions

Both selected models use a 256/256 ReLU MLP and the four-dimensional `pd_ee_delta_pos` interface. The initial full-state joint-position models and single-action alternatives had poor autonomous performance. An inspected single-action StackCube rollout grasped and carried its object, then stalled above the required release height. Earlier candidates and negative outcomes are retained.

PickCube uses nine inputs consisting of two finger positions, the simulator-provided grasp flag already in the declared observation, TCP-to-object displacement, and object-to-goal displacement. Goal displacement is zeroed when the grasp flag is false.

StackCube uses nine inputs consisting of two finger positions, source-cube height, TCP-to-source displacement, and source-to-target displacement. Target displacement is enabled by an engineered holding proxy when finger separation is below 0.07 m and TCP-to-source distance is below 0.08 m. The proxy uses the declared observation. Evaluator grasp/success flags are excluded from its computation.

Feature selection and grasp conditioning are engineered. All motor commands are learned network outputs. The feature indices, thresholds implemented by the encoder, and training normalization are part of the reproducible policy design and must be disclosed in later comparisons.

PickCube predicts one action per observation. StackCube predicts eight actions and executes them in order before predicting the next sequence. This gives a 32-value output head and a 0.4-second observation-to-sequence interval at 20 Hz. Its queued actions are included when capturing/restoring learned-policy state.

Training adds Gaussian observation noise with standard deviation 0.05 times the training feature standard deviation. Action targets are standardized using training data, decoded, and clamped at inference. The original full observation remains available for logging and future monitors.

## Training and reproducibility

The trainer uses Adam at learning rate 0.0003, batch size 256, gradient clipping at norm 10, and a 30000-update cap. Validation runs every 1000 updates and development rollouts every 5000. Early stopping applies after 15 validation checks without sufficient improvement, once 15000 updates have run. The commands below reproduce the policy families with the corrected independent-scene evaluation procedure. The archived model hashes identify the original frozen weights.

`best.pt` is selected by development success and validation MSE. `last.pt` stores optimizer state, normalization, sampling state, Python/NumPy/PyTorch RNGs, stopping counters, configuration, and dataset identity. `--resume` continues an interrupted run on its recorded device. Changes to data, seed, features, chunk size, or demonstration count require a separate output directory.

The selected workflow uses WSL CPU PyTorch, Pinocchio, and CPU simulation. Earlier CUDA pilots remain recorded. Use the existing WSL wrapper for these end-effector models. The frozen files are `data/checkpoints/pickcube-bc-v1/policy.pt` and `data/checkpoints/stackcube-bc-v1/policy.pt`, each with `training-config.json` alongside it.

Run from the repository root. Existing output directories are protected against overwrite. Use fresh output paths for additional experiments. First generate the corrected joint datasets for both task IDs, then convert them in WSL.

```powershell
.\.venv\Scripts\python.exe scripts/prepare_demos.py --task StackCube-v1 --output data/processed/StackCube-v1/joint-v2
wsl -d Ubuntu-22.04 -- bash <LOCAL_PATH> scripts/prepare_ee_demos.py --task StackCube-v1 --output data/processed/StackCube-v1/ee-v1
wsl -d Ubuntu-22.04 -- bash <LOCAL_PATH> scripts/train_bc.py --dataset data/processed/StackCube-v1/ee-v1 --output experiments/bc/stack-reproduction --demonstrations 200 --updates 30000 --features gated --chunk-size 8
wsl -d Ubuntu-22.04 -- bash <LOCAL_PATH> scripts/evaluate_bc.py --checkpoint data/checkpoints/stackcube-bc-v1/policy.pt --output experiments/bc-evaluation/stack-reproduction --videos 4
wsl -d Ubuntu-22.04 -- bash <LOCAL_PATH> -m failguard run --config configs/stack_cube.yaml --controller pd_ee_delta_pos --checkpoint data/checkpoints/stackcube-bc-v1/policy.pt
wsl -d Ubuntu-22.04 -- bash <LOCAL_PATH> scripts/check_bc_snapshot.py --checkpoint data/checkpoints/stackcube-bc-v1/policy.pt --output experiments/results/stackcube-bc-snapshot.json
```

Substitute PickCube-v1, pickcube-bc-v1, and configs/pick_cube.yaml for the PickCube commands, and omit `--chunk-size 8` during its training. For the 50/100/200 pilot, change `--demonstrations` and the output directory for each run.

A logged learned StackCube run at seed 0 completed in 87 controls. Its recorded-action replay passed with maximum observation drift 0.000373 against absolute tolerance 0.001. At step 13, paired snapshot verification preserved three queued actions and reproduced 25 controls with identical actions and zero observed observation drift. The snapshot API accepts the learned policy; recorded-action replay restores the environment and executes the logged actions.

All 20 regression tests passed, covering the foundation plus independent evaluation scenes, dataset alignment, trajectory budgets, normalization, checkpoint compatibility, action bounds, exact CPU training resumption, chunk boundaries, queue reset, and queued-policy restoration. Saved videos were checked against actual episode outcomes and decoded frame counts.

## Next gate

Milestone 3 establishes physically meaningful recoverable disturbances around the frozen StackCube policy. Its current clean success exceeds 90% in the 30-episode sample. Declare severity and distribution shifts during the development pilot before final guarded/unguarded evaluation, preserving clean and disturbed outcomes.
