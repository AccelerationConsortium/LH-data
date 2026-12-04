from __future__ import annotations

import logging
from typing import Any, Dict, List

from .base import StageTransition, StrategyBase, best_summary, target_volume_ul
from .helpers import evenly_spaced_suggestions

logger = logging.getLogger(__name__)


class ScreeningThenBayesianStrategy(StrategyBase):
    name = "screening_then_bayesian"
    label = "Screening Then Bayesian"
    description = "Starts with a broad screening round, then refines with an optimizer."
    initial_stage_name = "screening"
    supported_stage_names = ("screening", "bayesian")
    optimizer_stage_names = ("bayesian",)
    default_optimizer_key = "ax"

    def initial_state(self, objective_config: Dict[str, Any] | None = None) -> Dict[str, Any]:
        state = super().initial_state(objective_config)
        state["strategy_state"] = {
            "screening": {"completed_rounds": 0},
            "bayesian": {"completed_rounds": 0},
        }
        return state

    def next_target_initial_stage(self, next_target_index: int) -> str:
        return "bayesian"

    def _best_for_round(self, campaign: Dict[str, Any], suggestion_details: List[Dict[str, Any]]) -> Dict[str, Any]:
        state = campaign.get("state_json") or {}
        target_ul = target_volume_ul(campaign["objective_config"], state)
        target_index = int(state.get("current_target_index", 0))
        volume_weight = float(campaign["override_config"].get("objective.volume_weight", 0.9))
        default_time_weight = 0.1 if target_index == 0 else 0.02
        time_weight = float(campaign["override_config"].get("objective.time_weight", default_time_weight))
        return best_summary(suggestion_details, target_ul, volume_weight=volume_weight, time_weight=time_weight)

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
        fixed_context = self.build_fixed_context(state_json)
        if stage_name == "screening":
            round_size = int(override_config.get("screening.round_size", 4))
            return evenly_spaced_suggestions(
                parameter_schema=parameter_schema,
                round_size=round_size,
                fixed_params=objective_config.get("seed_params", {}),
                fixed_context=fixed_context,
                suggestor_type=override_config.get("screening.suggestor_type", "sobol"),
                result_requirements=self.stage_result_requirements(stage_name, override_config),
            )
        if stage_name == "bayesian":
            round_size = int(override_config.get("bayesian.round_size", 3))
            logger.info(
                "strategy_bayesian_generate strategy=%s stage=%s round=%s target_index=%s target_ul=%s history_items=%s round_size=%s",
                self.name,
                stage_name,
                stage_round,
                state_json["current_target_index"],
                state_json["current_target_volume_ul"],
                len(history),
                round_size,
            )
            return self.generate_optimizer_suggestions(
                stage_name=stage_name,
                stage_round=stage_round,
                parameter_schema=parameter_schema,
                objective_config=objective_config,
                override_config=override_config,
                state_json=state_json,
                history=history,
                fixed_context=fixed_context,
                result_requirements=self.stage_result_requirements(stage_name, override_config),
                batch_size=round_size,
                optimizer_config={
                    "target_volume_ul": state_json["current_target_volume_ul"],
                    "objective_mode": "multi",
                },
            )
        raise ValueError(f"Unsupported stage: {stage_name}")

    def on_round_complete(
        self,
        *,
        campaign: Dict[str, Any],
        stage_name: str,
        stage_round: int,
        suggestion_details: List[Dict[str, Any]],
    ) -> StageTransition:
        state = self.ensure_state(campaign["objective_config"], campaign.get("state_json"))
        strategy_state = dict(state.get("strategy_state", {}))
        history = list(state.get("history", []))
        best = self._best_for_round({**campaign, "state_json": state}, suggestion_details)
        state["best_candidate"] = best
        history.append({
            "target_index": state["current_target_index"],
            "target_volume_ul": state["current_target_volume_ul"],
            "stage_name": stage_name,
            "stage_round": stage_round,
            "best": best,
        })
        state["history"] = history

        convergence_threshold = float(campaign["override_config"].get("bayesian.convergence_threshold", campaign["override_config"].get("convergence_threshold", 1.0)))

        if stage_name == "screening":
            screening_state = dict(strategy_state.get("screening", {}))
            screening_state["completed_rounds"] = stage_round
            strategy_state["screening"] = screening_state
            state["strategy_state"] = strategy_state
            if best["error_abs_ul"] <= convergence_threshold:
                state["stop_reason"] = "screening_converged"
                return self.finalize_target_or_campaign(campaign, state, next_target_stage=self.next_target_initial_stage(state["current_target_index"] + 1))
            return StageTransition(action="advance_stage", stage_name="bayesian", stage_round=1, state_json=state)

        bayesian_state = dict(strategy_state.get("bayesian", {}))
        bayesian_state["completed_rounds"] = stage_round
        strategy_state["bayesian"] = bayesian_state
        state["strategy_state"] = strategy_state
        max_rounds = int(campaign["override_config"].get("bayesian.max_rounds", 3))
        logger.info(
            "strategy_bayesian_result strategy=%s stage_round=%s best_params=%s error_abs_ul=%s mean_elapsed_s=%s max_rounds=%s",
            self.name,
            stage_round,
            best["params"],
            best["error_abs_ul"],
            best["mean_elapsed_s"],
            max_rounds,
        )
        if best["error_abs_ul"] <= convergence_threshold:
            state["stop_reason"] = "bayesian_converged"
            logger.info(
                "strategy_bayesian_transition strategy=%s action=complete_target reason=converged next_target_index=%s",
                self.name,
                state["current_target_index"] + 1,
            )
            return self.finalize_target_or_campaign(campaign, state, next_target_stage=self.next_target_initial_stage(state["current_target_index"] + 1))
        if stage_round >= max_rounds:
            state["stop_reason"] = "bayesian_max_rounds"
            logger.info(
                "strategy_bayesian_transition strategy=%s action=complete_target reason=max_rounds next_target_index=%s",
                self.name,
                state["current_target_index"] + 1,
            )
            return self.finalize_target_or_campaign(campaign, state, next_target_stage=self.next_target_initial_stage(state["current_target_index"] + 1))
        logger.info(
            "strategy_bayesian_transition strategy=%s action=next_round next_stage=%s next_round=%s",
            self.name,
            "bayesian",
            stage_round + 1,
        )
        return StageTransition(action="next_round", stage_name="bayesian", stage_round=stage_round + 1, state_json=state)
