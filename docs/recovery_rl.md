# Milestone 8 sequential Double DQN recovery

M8 trains a small Double DQN selector through real WSL CPU physics. It preserves the M5/M6 detector bundle, the M7 executor and its two-physical-attempt accounting, the 200-control horizon, and all earlier datasets and test populations. No held-out test results or oracle-assisted recovery triggers enter this study.

**Status at M8 freeze: engineering complete, scientific efficacy unproven pending M9.** Independent verification passed FG-041 through FG-044. FG-045 passed implementation and reproducibility checks. Its qualification remains: development-only greedy improvement does not establish generalizable RL improvement. The bounded [M9 evaluation](evaluation.md) retains that qualification.

## Recovery SMDP

`RecoveryMDP.reset` runs the frozen base policy until the first frozen combined-detector alert or episode termination. After an alert, decisions occur whenever a continue interval or primitive finishes, independently of subsequent alerts. This is the M8 sequential decision schedule. Matched M8 baselines use the same schedule; the M7 alert-only baseline results remain separate.

The four actions are continue, abort, realign, and regrasp. Eligibility comes directly from `RecoveryExecutor.eligibility`, including remaining-time and two-physical-attempt limits. Continue lasts up to ten controls; abort takes one terminal hold control; realign takes up to 16; regrasp takes up to 58 and may fail earlier. Every actual duration is recorded. Physical completion or failure clears stale queued BC commands when the episode remains live, exactly as in M7. Continue preserves the queue. The detector keeps its causal history during interventions.

The selector receives 72 features: current 48-state observation plus four base commands using frozen M5 scaling; three log-scaled normalized detector scores; their three availability flags; six causal phase indicators; remaining time; physical-attempt count; previous option; its observable completion proxy; and the detector cooldown remainder. Features exclude evaluator flags, rewards, disturbances, event labels, outcomes, and future observations. Reward and termination may use native evaluator feedback. The feature vector is a partially observed approximation, not a proof that hidden physical contacts or queued future commands are Markov.

The wrapper prepares each base prediction and detector row once, caches it at the decision boundary, and consumes it at the next physical control. Thus neither observing a state nor selecting an action advances the base queue twice. Nonterminal transitions end at the next decision boundary. Native termination, abort, and truncation at 200 controls all end this finite-horizon task and have no bootstrap. Terminal next masks are all false. Episodes ending before any alert have no selector transition and remain in outcome denominators.

## Rewards and TD learning

Each control costs 0.001. Starting a physical primitive costs 0.05, including unsuccessful attempts. Native terminal success pays +1; non-successful termination pays -1. Abort adds a 0.5 penalty, greater than the maximum 0.3 of avoidable time/physical-attempt costs. No primitive-progress, evaluator-phase, or grasp-proxy reward is paid. Time costs, finite horizons, and attempt caps prevent positive retry loops. Successful task completion remains more valuable than failure; saving time by aborting does not improve the failed-episode return.

For actual option duration `d`, the replay reward is the sum of its control rewards discounted by `0.98 ** (i/10)`. The target adds `0.98 ** (d/10)` times the target-network Q-value. The online network chooses the masked maximizing next action; the target network evaluates it. Terminal targets contain only the option reward. Reported episode returns are undiscounted and include the uncontrollable prefix costs, which are excluded from TD action credit.

The network is 72/64/64/4 with ReLU. Adam uses learning rate 0.001, batch 32, capacity 20,000, a 16-transition warmup, four updates per new transition, target synchronization every 50 updates, and gradient clipping at 10. Epsilon decays from 0.8 toward 0.1 over 160 decisions. Masks apply to exploration, greedy inference, and target selection. There is no supervised action target.

Checkpoints save online/target networks, optimizer, replay, exploration/sampling RNG, Torch RNG, episode index, curves, counters, configuration and source/environment provenance. Resume is supported at completed episode boundaries; mid-option physics resume is not claimed. Independent checks restore all three actual checkpoints and reproduce the next TD update and its weights exactly on a clone. Frozen artifacts are unchanged by these checks.

## Bounded training and selection

`configs/recovery_rl_v1.json` predates training. Training seeds are 0/1/2. Training scenes are drawn from 40000–40011, and development scenes are 50000/50009/50011, with both medium disturbance families. These sets are disjoint and remain outside the frozen test populations. The initial pilot uses 12 episodes per seed. Any extension toward the maximum 36 requires all seeds to have at least 20 finite updates, adequate measured throughput, and at least one improving last-four versus first-four training return. That return criterion failed, so no extension occurred.

The pilot produced 84 transitions, including 54 nonterminal sequential transitions, and 156 TD parameter updates over 3,472 physical controls. Update counts by seed are 112/24/20; transition counts are 43/21/20. Parameter L2 changes from initialization are approximately 1.751/1.378/1.200. Checkpoints, control traces, transition streams, Q/target/loss/gradient logs, and raw learning curves are retained.

Exploratory returns worsened over these different sampled scenarios. Each training seed had only two successful episodes, both without selector decisions; no triggered exploratory trajectory completed successfully. This is a significant data-coverage limitation. Greedy development success changed from 1/6 for every untrained model to 5/6, 5/6, and 1/6 after training. Seeds 0/1 also improved greedy development return substantially, so the declared global DQN-failure condition did not invoke the multi-step Q-learning fallback. Seed 2's unsuccessful policy and all negative exploratory results remain retained.

Reproducible TD updates and parameter changes verify sequential Double DQN training. Reduced TD loss alone does not establish policy improvement. The greedy gains are development-only, and the selected policy does not outperform fixed retry. Six development scenarios across three environment seeds, reused for checkpoint selection, leave generalization inconclusive. These results neither establish nor exclude memorization.

Only trained pilot/final checkpoints are selection candidates. Initialization is a diagnostic, not a candidate. The predeclared criterion uses development success count, then return, then fewer interventions, then lower training seed. Seed 1 wins the tie on return and is pinned by `configs/recovery_selector_v1.json`. No model or reward adjustment followed the comparison.

The M8 documentation closeout preserves the selected seed-1 checkpoint, training records, experimental settings, frozen baselines, and all existing results. Scientific efficacy was unproven at the M8 freeze. M9 evaluates these same frozen artifacts and does not establish DQN superiority or generalizable RL improvement.

## Matched development results and uncertainty

All six scenarios remain in every denominator, including one episode that finishes without an alert. No recovery achieves 2/6 successes, fixed retry 6/6, random-valid 1/6, and trained DQN seeds 0/1/2 achieve 5/6, 5/6, and 1/6. Random-valid uses one declared seed and aborts five times. No trained greedy policy aborts in these six scenarios.

The selected seed 1 averages 1.5 physical interventions and 159.5 controls to termination, or 7.975 simulated seconds. Its successful episodes average 151.4 controls, or 7.57 seconds. Fixed retry averages 0.833 interventions and 128.83 controls, or 6.44 seconds, with all six successful. The learned selector is therefore less successful, slower, and more intervention-heavy than fixed retry. Random-valid's short termination time is dominated by aborts, not faster successful completion.

Intervals resample the three whole environment-seed groups with both families retained. The selected success interval is 50–100%; its paired success difference versus no recovery is +50 percentage points with a 0–100-point interval, and versus fixed retry is -16.7 points with a -50–0-point interval. Fixed retry's 100% percentile interval degenerates because only six outcomes are available; it does not imply certain population success. Development selection makes these results optimistic. They are not M9 held-out efficacy evidence.

## Runtime evidence

Measured median instrumented training-loop throughput is approximately 140/119/119 controls per second across seeds, with per-episode ranges approximately 112–163, 65–152, and 72–147. Each seed supplies eleven unprofiled episode measurements. These include independent-scene resets, frozen policy/detector/selector inference, physical stepping, TD updates, and streaming transition/update logs. Model startup, evaluation, episode JSON and checkpoint writes are excluded. The first profiled episode is excluded from throughput, but included in training costs. Profiles identify physical stepping and scene reconstruction as major CPU costs. All counted controls reached `env.step`, produced finite physical traces, and passed accounting checks; no errors or skipped work are counted as throughput.

The loops total 28.43 recorded seconds over 3,472 training controls. Native stepping alone measures approximately 341/313/324 controls per second. Model startup takes approximately 4.06/2.97/3.48 seconds. Initial and post-training development evaluation adds 4,414 physical controls, followed by the separate matched comparison. Full process wall time and checkpoint-write time were not instrumented; the archived field named `end_to_end_training_controls_per_second` is a loop measurement with the exclusions above. It is insufficient to establish the plan's full-process speed condition. The independent learning-return condition already rejects extension, so this qualification does not change the stop decision. These are current-machine measurements, not speedup or real-time claims.

## Reproduction and artifacts

Run end-effector physics through the existing WSL `scripts/run-wsl-python.sh` launcher, with one Torch thread as set by the scripts:

```text
scripts/train_recovery_rl.py --seed 0 --episodes 12 --output <new-seed-directory>
scripts/evaluate_recovery_rl.py --root <root-containing-m8-v1-seed-0/1/2> --output <new-development-directory>
scripts/run_recovery_rl.py --seed 50000 --family grasp_disruption --output <new-run-directory>
```

The trainer refuses existing output directories unless `--resume` explicitly extends a saved boundary within the declared cap. The evaluator refuses to replace an existing frozen-selector pointer. Reproducing in another directory requires a separate pointer/workspace rather than overwriting the frozen policy. Source and environment identities must match for resumption.

Full artifacts are under ignored `experiments/recovery-rl/`. Small results, raw learning-curve PNG, verification and reproduction receipts are under `experiments/results/milestone8*`. `check_recovery_rl.py` recomputes rewards, durations, masks, episode grouping, costs, TD counts, parameter changes and baseline metrics from saved records. Its physics mode reproduces a frozen-selector development trace exactly. M8 extends `verify.ps1`; earlier verification and frozen M5–M7 sources remain intact. See the [M9 evaluation](evaluation.md) for held-out comparisons.
