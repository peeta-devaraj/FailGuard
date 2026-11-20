# FailGuard architecture

FailGuard separates a frozen manipulation policy, causal monitoring, calibrated alerting, physical recovery, and evaluation. Retrospective labels supervise and evaluate the monitors. They never enter deployed selector inputs.

```mermaid
flowchart LR
    State[48 causal state values] --> BC[Frozen chunked BC policy]
    BC --> Queue[Pending base commands]
    State --> Monitor[Disagreement, volatility, GRU]
    BC --> Monitor
    Monitor --> Alert[Frozen scaling, fusion, thresholds]
    Alert --> Selector[Fixed retry or experimental DQN]
    State --> Mask[Geometry and budget eligibility]
    Mask --> Selector
    Selector --> Executor[Continue, abort, realign, regrasp]
    Queue --> Executor
    Executor --> Physics[Physical controller]
    Physics --> State
    State --> Labels[Retrospective annotations]
    Labels --> Evidence[Saved outcomes and traces]
    Evidence --> Lab[Static Rescue Lab]
```

The main contract is StackCube-v1, Panda, `pd_ee_delta_pos`, 48 flattened state values and four command dimensions. Translation and gripper commands remain bounded. Physics runs at 100 Hz, controls at 20 Hz, and the task horizon is 200 controls. Native task success is separate from an intermediate physical proxy.

`bc.py` implements supervised action regression, training-only normalization, gated task-relative features, two hidden layers and bounded decoded commands. The selected StackCube model executes eight-command chunks. Ensemble monitoring uses stateless first-command predictions at the same observation, preserving the base queue.

`monitors.py` combines three frozen BC replicas' disagreement, eight-control phase-normalized volatility, and a hidden-64 GRU over ten rows of 48 state values plus four base commands. Future labels remain separate targets. Incomplete windows, unresolved candidates and post-onset samples are explicitly censored. Stall and timeout are separate outcomes.

`detection.py` and `detector_runtime.py` apply validation-derived scaling, fixed max fusion, clean episode-maximum calibration and a 20-control cooldown. Ninety-three successful clean references supply thresholds. The observed 3/93 calibration alerts do not guarantee test false alarms under shift. Missing warmup scores remain unavailable. Scores are not failure probabilities.

`recovery.py` owns eligibility, stages, bounded commands, completion proxies and a two-physical-attempt limit. Realign reserves 16 controls, regrasp 58 and continue normally uses ten. Abort terminates without success. Raised sources, unsafe geometry, unreachable states and insufficient budgets can block physical actions. Return from a physical attempt clears the base queue. Failed attempts remain charged.

Fixed retry chooses eligible regrasp, then realign, then continue. The experimental selector starts at the first detector alert and decides after each option. Its 72 features include normalized observation/base command, monitor scores and availability, phase, remaining budget, interventions, previous action/completion and cooldown. Rewards, evaluator outcomes, future states and disturbance identity are excluded.

`recovery_mdp.py` records actual option durations. `recovery_dqn.py` uses masked Double DQN, replay with replacement, Huber loss, target synchronization and optimizer updates. The online network selects the next valid action and the target network evaluates it. Terminal and finite-horizon truncated transitions never bootstrap. The [RL report](rl_report.md) gives the exact target.

Snapshots preserve simulator/controller state, elapsed controls, policy queue, monitor histories, detector cooldowns, executor, disturbances, RNGs and cached predictions. Restoration initializes matched experimental branches. Physical recovery never teleports objects or resets the horizon. The documented M9 correction preserves a captured causal observation when recomputation differs slightly, with rejection above 1e-6.

`evaluation_runtime.py` supports common-initial-state full episodes and strict common-prefix disturbance branches. Full-episode recovery can alter phase reachability. Oracle-assisted feasibility remains separate. Whole environment seeds are the uncertainty clusters. All planned failures, technical attempts and unreached cases remain recorded.

`demo_export.py` exports saved M9 traces and existing footage. Video frame t follows control t, while score t precedes it. The [clock conventions](rescue_lab.md) separate causal scores from retrospective events. Rescue Lab consumes static JSON and MP4, with no simulator backend.

Archived V2 modules are experimental. `near_target_recovery.py` and `incremental_descent.py` are not deployed V1 actions. No V2 pilot trains DQN, retunes the frozen detector, or promotes a setting using held-out V1 results.
