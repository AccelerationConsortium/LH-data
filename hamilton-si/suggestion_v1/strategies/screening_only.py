from __future__ import annotations

from typing import Any, Dict, List

from .base import StageTransition
from .helpers import evenly_spaced_suggestions
from .screening_then_bayesian import ScreeningThenBayesianStrategy


class ScreeningOnlyStrategy(ScreeningThenBayesianStrategy):
    name = "screening_only"
    label = "Screening Only"
    description = "Runs only the deterministic screening stage for each target."
    initial_stage_name = "screening"
    supported_stage_names = ("screening",)
    optimizer_stage_names = ()
    default_optimizer_key = None

    def next_target_initial_stage(self, next_target_index: int) -> str:
        return "screening"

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
        state_json = self.ensure_state(objective_config, state_json)
        if stage_name != "screening":
            raise ValueError(f"Unsupported stage for screening_only: {stage_name}")
        round_size = int(override_config.get("screening.round_size", 4))
        return evenly_spaced_suggestions(
            parameter_schema=parameter_schema,
            round_size=round_size,
            fixed_params=objective_config.get("seed_params", {}),
            fixed_context=self.build_fixed_context(state_json),
            suggestor_type="grid",
            result_requirements=self.stage_result_requirements(stage_name, override_config),
        )

    def on_round_complete(
        self,
        *,
        campaign: Dict[str, Any],
        stage_name: str,
        stage_round: int,
        suggestion_details: List[Dict[str, Any]],
    ) -> StageTransition:
        state = self.ensure_state(campaign["objective_config"], campaign.get("state_json"))
        best = self._best_for_round({**campaign, "state_json": state}, suggestion_details)
        state["best_candidate"] = best
        history = list(state.get("history", []))
        history.append({
            "target_index": state["current_target_index"],
            "target_volume_ul": state["current_target_volume_ul"],
            "stage_name": stage_name,
            "stage_round": stage_round,
            "best": best,
        })
        state["history"] = history
        state["stop_reason"] = "screening_complete"
        return self.finalize_target_or_campaign(campaign, state, next_target_stage="screening")
