# FailGuard: sequential Double DQN recovery selection

## Abstract

FailGuard implements a causal finite-horizon recovery SMDP with action masks and duration-aware Double DQN. Three bounded training seeds verify optimizer updates, sequential execution and checkpoint resumption. Greedy development success improves for two seeds, but exploratory returns do not improve. The selected policy achieves 19/36 disturbed held-out core successes, versus 36/36 fixed retry and 16/36 no recovery. Implementation and training are verified. Generalizable RL improvement remains unproven.

## Formulation

The manipulation policy, detector and executor are frozen. The first detector alert activates selection. Decisions recur after each option. Actions are continue, abort, realign and regrasp, consuming actual variable durations. Every method shares the 200-control horizon and two physical attempts. Abort is terminal without task success.

The 72 causal features contain normalized state and base command, monitor scores and availability, phase, remaining controls, interventions, previous action/completion and cooldown. Rewards, evaluator labels, disturbance identity, future observations and outcome flags are excluded. Eligibility masks enforce physical conditions and budget reservations.

Per-control reward is -0.001, plus -0.05 at each physical attempt. Episode termination adds +1 for native success or -1 for failure. Abort adds -0.5, exceeding avoidable remaining time/intervention costs. Physical completion earns no artificial task-success reward. Components reconstruct from raw controls.

With option duration d and gamma=0.98 per ten controls, stored option return sums each control reward discounted by gamma^(i/10). Nonterminal targets are:

```text
a* = argmax over eligible a of Q_online(next_state, a)
y  = option_return + gamma^(d/10) Q_target(next_state, a*)
```

Terminal and finite-horizon truncated targets contain only option return. The online network selects and the target network evaluates, following [Double DQN](https://arxiv.org/abs/1509.06461). Invalid actions are masked before selection. Target construction does not backpropagate.

## Implementation and training

The network has two hidden layers of 64 units. Replay capacity is 20,000, sampled with replacement. Adam uses learning rate 0.001 and batch size 32. Sixteen transitions warm up replay. Four updates follow each added transition, with Huber loss, gradient clipping and target synchronization every fifty updates. Epsilon starts at 0.8 and decays toward 0.1 over 160 decisions. Checkpoints store replay, optimizer, networks and RNGs for exact next-update restoration.

Training environment seeds 40000 through 40011 are separate from development seeds 50000, 50009 and 50011. Three predefined training seeds each run twelve episodes. Saved evidence contains 84 transitions, 54 nonterminal transitions, 156 updates and 3,472 controls. Parameter changes and reproducible next updates establish actual training. This bounded pilot does not fulfill the original 1,000-to-3,000-episode planning target.

Exploratory returns do not improve, so the registered extension rule rejects more training. Greedy development success changes from 1/6 per initialization to 5/6, 5/6 and 1/6. Seed 1 is selected by the declared development rule. The fallback is not invoked because two seeds improve development return and success. No held-out outcome selects parameters or checkpoints.

## Learning evidence and test results

Falling TD loss does not prove policy improvement. A small replay buffer, repeated samples and limited development states permit value fitting or memorization. No triggered exploratory training trajectory succeeds. Exploratory successes occur before any selector decision. Greedy development gains are compatible with learned behavior but do not establish generalization.

On six M8 development scenarios, fixed retry achieves 6/6, selected DQN 5/6, no recovery 2/6 and random-valid selection 1/6. DQN is less successful and more costly than fixed retry. This SMDP random baseline is not pooled with M9's separate full-episode study.

M9 freezes all inputs before testing. Selected DQN achieves 19/36, fixed retry 36/36 and no recovery 16/36 disturbed-core successes. DQN minus no recovery is +8.3 percentage points [0.0, 19.4], using paired six-seed-cluster 95% intervals. DQN minus fixed retry is -47.2 points [-55.6, -38.9]. Strict matched disturbance branches give DQN and no recovery 5/12 each, against fixed retry 12/12. Oracle-assisted feasibility is separate.

Nominal, geometry, other training seeds and ablations remain separately reported. Favorable held-out ablations select no new model. Native success, intermediate physical completion, intervention costs, abortion and duration are distinct measurements.

## Interpretation and research decision

Implementation correctness is supported. Superiority over fixed retry is contradicted in this test. Generalizable improvement over no recovery is inconclusive. Training volume, unsuccessful exploration, reward structure, features, action choices, primitive limitations and timing are possible contributors, not isolated proven causes.

V2-01 finds insufficient decision difficulty for more adaptive training. V2-02 and V2-04 reject experimental near-target methods. V2-05 finds timing-sensitive cases but fails the detector-research gate. These development findings support stronger experimental decision conditions and simple baselines before assuming deep RL is necessary. Nothing is promoted into V1.

Evidence is in the [M8 reference](recovery_rl.md), [M8 receipt](../experiments/results/milestone8.json), [M9 receipt](../experiments/results/milestone9.json) and [V2 archive](v2_archive.md). AI assistance is disclosed in [NOTICE](../NOTICE). This report is prepared for academic review. Cross-course approval remains unresolved. No submission or publication is performed.
