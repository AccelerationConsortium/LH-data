from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..history import CampaignHistory


@dataclass(frozen=True)
class OptimizerDescriptor:
    key: str
    label: str
    description: str = ""
    supported_objective_modes: tuple[str, ...] = ("multi", "single")
    supports_resume_state: bool = True
    tags: tuple[str, ...] = ()


@dataclass
class OptimizerOutput:
    suggestions: list[dict[str, Any]]
    state: dict[str, Any] = field(default_factory=dict)
    progress: dict[str, Any] = field(default_factory=dict)
    telemetry: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


class OptimizerBase:
    key = "base"
    label = "Base Optimizer"
    description = ""
    supported_objective_modes = ("multi", "single")
    supports_resume_state = True
    tags: tuple[str, ...] = ()

    def descriptor(self) -> OptimizerDescriptor:
        return OptimizerDescriptor(
            key=self.key,
            label=self.label,
            description=self.description,
            supported_objective_modes=tuple(self.supported_objective_modes),
            supports_resume_state=bool(self.supports_resume_state),
            tags=tuple(self.tags),
        )

    def generate_candidates(
        self,
        *,
        parameter_schema: dict[str, Any],
        fixed_context: dict[str, Any],
        objective_config: dict[str, Any],
        override_config: dict[str, Any],
        history: CampaignHistory,
        batch_size: int,
        state: dict[str, Any] | None,
        context: dict[str, Any] | None = None,
        optimizer_config: dict[str, Any] | None = None,
    ) -> OptimizerOutput:
        raise NotImplementedError
