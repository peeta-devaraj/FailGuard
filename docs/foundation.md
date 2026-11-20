# Milestone 1 foundation contract

## Runtime and configuration

The package exposes `failguard run`, `failguard replay`, `failguard verify-snapshot`, and `failguard benchmark`, also available through `python -m failguard`. YAML task configurations live in `configs/`. Configuration parsing rejects unsupported tasks, controllers, seeds, unknown keys, and changes to the 200-control-step comparison horizon.

The current task set is PickCube-v1 and StackCube-v1 with one Panda robot and CPU PhysX. Windows uses the joint-position controller and the host-memory Vulkan image path. WSL also supports the end-effector translation controller. Each run emits an environment contract containing package versions, physics settings, timing, action bounds, and observation field order. Its SHA-256 identifies compatible snapshots and logs. A controller or observation change requires a new contract and corresponding demonstration conversion.

The initial implementation path uses Windows joint-position simulation, CPU inference for small state policies, and CUDA for training. WSL provides motion planning and end-effector conversion. The controller remains subject to the Week 3 baseline/recovery pilot before the final experimental configuration is frozen.

## Observation access

The state-based experiment explicitly uses simulator-provided robot and object states. Vectors follow ManiSkill's ordered flattening, with a leading single-environment batch dimension.

- Both tasks include nine robot joint positions and nine joint velocities, covering the arm and two gripper joints.
- PickCube has 42 features. Additional fields are the simulator-provided grasp flag, TCP pose, goal position, object pose, TCP-to-object vector, and object-to-goal vector.
- StackCube has 48 features. Additional fields are TCP pose, both cube poses, TCP-to-each-cube vectors, and the source-to-target cube vector.
- Poses use ManiSkill's position and quaternion ordering. The emitted per-run contract records each field's shape and offset order.

The base policy will receive only this declared observation vector. Future monitors may receive histories of declared observations, policy predictions, and past executed actions. The selector may additionally receive alert history, previously selected primitives, remaining steps, and declared action availability.

Reward, task success, event labels, episode outcomes, and the complete physical snapshot are evaluator outputs. They are logged under separate fields and must be selected explicitly by future data-processing code. The PickCube grasp flag already belongs to the declared state observation and must be disclosed in any comparison with visual inputs. Future phase features must document their source before becoming learned-model inputs. Phase and monitor fields remain null in these foundation rollouts.

## Actions and timing

- `pd_joint_pos` has eight actions. The first seven specify arm joint angles in radians with the limits recorded in `contract.json`. The final action controls the coupled gripper using its normalized interval from -1 to 1. This matches the official raw demonstrations.
- `pd_ee_delta_pos` has four normalized actions, consisting of three end-effector translation commands and one gripper command. The pinned Panda configuration scales translation to a maximum magnitude of 0.1 metres per axis per command. Its four-dimensional action space requires converted demonstrations.
- Both tasks currently run at 20 control steps per simulated second and 100 physics steps per simulated second. The 200-step cap represents 10 simulated seconds. Read the recorded timing fields when converting future lead-time metrics to seconds.
- The foundation's hold-position controller exercises these interfaces. Its rollout outcomes provide installation and throughput evidence. Learned-policy performance will be measured in Milestone 2.

## Run artifacts and failure handling

Every invocation creates an exclusive UTC timestamp/UUID run directory. It contains `manifest.json`, `contract.json`, `initial-state.pt`, `steps.jsonl`, and `summary.json`, with `rollout.mp4` when recording is enabled. Generated run directories and binary snapshots are excluded from Git. Small benchmark/result JSON files can be versioned.

The manifest stores resolved configuration, runtime platform, policy identity, environment contract ID, and initial-snapshot checksum. Step records contain the pre-action observation, proposed/executed action, next observation, reward, termination flags, evaluator information, and reserved failure-monitor/recovery fields. Records are flushed after each step. A recoverable Python exception marks the manifest failed with an error and completed-step count. A process kill can leave a running manifest and a partial log for inspection.

Summary timing distinguishes physics stepping, rendering, encoding, and total run time. Physics throughput excludes logging, rendering, and initialization. RAM is process resident memory at episode end, with system available RAM reported separately. NVML device memory includes other GPU users and is an end-of-episode sample. PyTorch allocator measurements describe the synthetic model workload. These samples do not establish worst-case training memory.

## Experimental snapshots and replay

Capture snapshots at control boundaries. They include the registered physical/task state, controller state and interpolation fields, drive position/velocity targets, base and wrapper step counters, environment seeds/RNGs, Python/NumPy/PyTorch RNG state, CUDA RNG state when available, Gym space generators, and the supplied rollout generator.

Restore rebuilds the scene before applying this state. PhysX contact caches are internal and unavailable through the public state export. Rebuilding gives both experimental branches the same initialization procedure. This adds branching overhead and can differ from uninterrupted physics execution. The paired protocol must restore both baseline and guarded branches using the same procedure.

`verify-snapshot` saves and reloads a snapshot, compares two 25-step continuations of demonstration actions, checks RNG continuation, and checks the final truncation boundary. Observation/reward comparisons use absolute tolerance 0.001 and relative tolerance 0.0001. Each report records the observed maximum drift. The current checks cover these two pinned tasks/controllers and seed 0. Broader seed/contact stress tests belong in the paired-evaluation milestone.

`replay` verifies the initial snapshot checksum and environment identity, then executes the logged actions and checks observations, rewards, and termination. Snapshot files contain pickled Python RNG data. Load only trusted local snapshots. Snapshot restoration is an experimental operation.

Milestone 2 adds optional learned-policy state to capture/restoration, including the action-chunk queue. Recorded-action replay explicitly skips policy execution/state restoration. Future monitor windows, alert cooldowns, disturbance generators, and recovery-controller state must be included when those components are implemented.

## Commands

Run from the repository root in PowerShell after `uv sync --locked`.

```powershell
.\.venv\Scripts\python.exe -m failguard run --config configs/pick_cube.yaml
.\.venv\Scripts\python.exe -m failguard replay --run-dir experiments/runs/<run-id>
.\.venv\Scripts\python.exe -m failguard verify-snapshot --config configs/stack_cube.yaml --output experiments/results/stack-snapshot.json
.\.venv\Scripts\python.exe -m failguard benchmark --config configs/stack_cube.yaml --output experiments/results/windows-stack-benchmark.json
.\.venv\Scripts\python.exe -m pytest -q
```

Set `render: true` in a task configuration to record a run. The benchmark automatically measures both recording modes, followed by a synthetic 48→256→256→8 MLP at batch size 1. It uses 20 warmup calls and 100 measured calls per device, with CUDA synchronization around each timed call.

The existing WSL wrapper exposes the repository source through `PYTHONPATH` and preserves the isolated CPU package environment.

```powershell
wsl -d Ubuntu-22.04 -- bash <LOCAL_PATH> -m failguard verify-snapshot --config configs/stack_cube.yaml --controller pd_ee_delta_pos --output experiments/results/wsl-stack-ee-snapshot.json
wsl -d Ubuntu-22.04 -- bash <LOCAL_PATH> -m failguard benchmark --config configs/stack_cube.yaml --output experiments/results/wsl-stack-benchmark.json
```

## Measured foundation results

The final recorded Windows trials measured approximately 399 physics steps/second for both tasks without recording. With rendering and encoding enabled, 200-step runs took 3.29 seconds for PickCube and 3.00 seconds for StackCube, including initialization and logging. The WSL StackCube trial measured approximately 325 physics steps/second without recording and 12.06 seconds for a recorded episode using software Vulkan.

The final Windows StackCube MLP trial measured median inference latency of 0.027 ms on CPU and 0.254 ms on CUDA at batch size 1. The CUDA allocator peak for this synthetic workload was approximately 9.4 MiB. Process RAM at the end of the Windows StackCube episode was approximately 711 MiB without recording and 1,001 MiB with recording. Whole-device NVIDIA memory at those sampling points was approximately 221 MiB and 402 MiB, including other processes. Concurrent applications and warmup affect these single-run results. Training throughput and memory remain to be measured with the actual BC workload.

These measurements support Windows joint-position simulation and recording as the initial main workflow, CPU inference for small state policies, and CUDA training. WSL retains the motion-planning and end-effector paths. The JSON reports preserve the configuration, timing definitions, memory scope, and run directory for each measurement.

Windows snapshot checks for both tasks and the WSL StackCube end-effector check reproduced two 25-step branches with zero observed maximum observation drift. A full 200-step Windows StackCube logged episode replayed with zero observed drift. Python, NumPy, PyTorch, environment/action-space RNG continuations and the episode-limit boundary passed. The regression suite contains 10 passing tests, including invalid configuration and failed-run manifest handling.
