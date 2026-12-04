from __future__ import annotations

from typing import Any, Dict, List

from .base import StageTransition
from .screening_calibration_bayesian import ScreeningCalibrationBayesianStrategy


class ScreeningCalibrationBayesianValidationStrategy(ScreeningCalibrationBayesianStrategy):
    name = "screening_calibration_bayesian_validation"
    label = "Screening Calibration Bayesian Validation"
    description = "Adds a final validation stage after calibration and Bayesian rounds."
    supported_stage_names = ("screening", "calibration", "bayesian", "validation")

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
        if stage_name != "validation":
            return super().generate_round(
                stage_name=stage_name,
                stage_round=stage_round,
                parameter_schema=parameter_schema,
                objective_config=objective_config,
                override_config=override_config,
                state_json=state_json,
                history=history,
            )
        best_candidate = (state_json or {}).get("best_candidate") or {}
        params = dict(best_candidate.get("params") or objective_config.get("seed_params", {}))
        return [
            {
                "params": params,
                "fixed_context": self.build_fixed_context(state_json),
                "suggestor_type": "validation_best_candidate",
                "result_requirements": self.stage_result_requirements(stage_name, override_config),
            }
        ]

    def stage_result_requirements(self, stage_name: str, override_config: Dict[str, Any]) -> Dict[str, Any]:
        if stage_name == "validation":
            replicates = int(override_config.get("validation.replicates", 2))
            metrics = override_config.get("validation.required_metrics", ["volume_ul", "elapsed_s"])
            return {
                "replicates": replicates,
                "required_metrics": metrics,
                "completion_policy": "all_required_metrics_present",
            }
        return super().stage_result_requirements(stage_name, override_config)

    def on_round_complete(
        self,
        *,
        campaign: Dict[str, Any],
        stage_name: str,
        stage_round: int,
        suggestion_details: List[Dict[str, Any]],
    ) -> StageTransition:
        state = self.ensure_state(campaign["objective_config"], campaign.get("state_json"))
        if stage_name == "bayesian":
            transition = super().on_round_complete(
                campaign={**campaign, "state_json": state},
                stage_name=stage_name,
                stage_round=stage_round,
                suggestion_details=suggestion_details,
            )
            if transition.action == "complete":
                state = dict(transition.state_json or {})
                state["stop_reason"] = None
                if state["current_target_index"] < len(state["targets"]) - 1:
                    return transition
                return StageTransition(action="advance_stage", stage_name="validation", stage_round=1, state_json=state)
            return transition
        if stage_name == "validation":
            best = self._best_for_round({**campaign, "state_json": state}, suggestion_details)
            state["best_candidate"] = best
            history = list(state.get("history", []))
            history.append({"target_index": state["current_target_index"], "target_volume_ul": state["current_target_volume_ul"], "stage_name": stage_name, "stage_round": stage_round, "best": best})
            state["history"] = history
            state["stop_reason"] = "validation_complete"
            return self.finalize_target_or_campaign(campaign, state, next_target_stage=self.next_target_initial_stage(state["current_target_index"] + 1))
        return super().on_round_complete(
            campaign={**campaign, "state_json": state},
            stage_name=stage_name,
            stage_round=stage_round,
            suggestion_details=suggestion_details,
        )
