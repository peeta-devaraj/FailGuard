import gymnasium as gym
import mani_skill.envs
from mani_skill.examples.motionplanning.panda.run import MP_SOLUTIONS


for task in ("PickCube-v1", "StackCube-v1"):
    env = gym.make(
        task,
        obs_mode="none",
        control_mode="pd_joint_pos",
        sim_backend="physx_cpu",
        render_backend="none",
    )
    try:
        for seed in range(4):
            result = MP_SOLUTIONS[task](env, seed=seed, debug=False, vis=False)
            if result != -1 and result[-1]["success"].item():
                print(f"{task}: Linux motion planning succeeded at seed {seed}", flush=True)
                break
        else:
            raise RuntimeError(f"{task}: no successful motion plan across four seeds")
    finally:
        env.close()
