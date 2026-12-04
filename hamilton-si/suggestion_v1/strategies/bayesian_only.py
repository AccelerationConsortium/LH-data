from __future__ import annotations

from typing import Any, Dict, List

from .screening_then_bayesian import ScreeningThenBayesianStrategy


class BayesianOnlyStrategy(ScreeningThenBayesianStrategy):
    name = "bayesian_only"
    label = "Bayesian Only"
    description = "Uses the optimizer immediately without an initial screening stage."
    initial_stage_name = "bayesian"
    supported_stage_names = ("bayesian",)

    def next_target_initial_stage(self, next_target_index: int) -> str:
        return "bayesian"

    def generate_round(
        self,
        *,
        stage_name: str,
        stage_round: int,
        parameter_schema: Dict[str, Any],
        objective_config: Dict[str, Any],
        override_config: Dict[str, Any],
        state_json: Dict[str, Any],
        history: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        if stage_name != "bayesian":
            raise ValueError(f"Unsupported stage for bayesian_only: {stage_name}")
        return super().generate_round(
            stage_name=stage_name,
            stage_round=stage_round,
            parameter_schema=parameter_schema,
            objective_config=objective_config,
            override_config=override_config,
            state_json=state_json,
            history=history,
        )
