from dataclasses import asdict, dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True)
class EpisodeConfig:
    task: str = "PickCube-v1"
    controller: str = "pd_joint_pos"
    seed: int = 0
    policy_seed: int = 0
    max_episode_steps: int = 200
    render: bool = False
    output_dir: str = "experiments/runs"

    def __post_init__(self):
        if self.task not in ("PickCube-v1", "StackCube-v1"):
            raise ValueError("Supported tasks are PickCube-v1 and StackCube-v1")
        if self.controller not in ("pd_joint_pos", "pd_ee_delta_pos"):
            raise ValueError("Unsupported controller")
        for name in ("seed", "policy_seed"):
            value = getattr(self, name)
            if type(value) is not int or not 0 <= value < 2**32:
                raise ValueError(f"{name} must be an integer in [0, 2**32)")
        if type(self.max_episode_steps) is not int or self.max_episode_steps != 200:
            raise ValueError("The foundation comparison contract uses 200 control steps")
        if type(self.render) is not bool:
            raise ValueError("render must be a boolean")
        if not isinstance(self.output_dir, str) or not self.output_dir:
            raise ValueError("output_dir must be a nonempty path string")

    @classmethod
    def load(cls, path):
        content = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        if not isinstance(content, dict):
            raise ValueError("Configuration must be a YAML mapping")
        return cls(**content)

    def to_dict(self):
        return asdict(self)
