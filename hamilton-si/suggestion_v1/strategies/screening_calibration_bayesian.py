from __future__ import annotations

from typing import Any, Dict, List

from .base import StageTransition
from .helpers import local_refinement_suggestions
from .screening_then_bayesian import ScreeningThenBayesianStrategy


class ScreeningCalibrationBayesianStrategy(ScreeningThenBayesianStrategy):
    name = "screening_calibration_bayesian"
    label = "Screening Calibration Bayesian"
    description = "Adds a calibration probe stage before Bayesian optimization."
    supported_stage_names = ("screening", "calibration", "bayesian")

    def initial_state(self, objective_config: Dict[str, Any] | None = None) -> Dict[str, Any]:
        state = super().initial_state(objective_config)
        state["strategy_state"]["calibration"] = {"completed_rounds": 0}
        state["derived_constraints"] = {}
        return state

    def next_target_initial_stage(self, next_target_index: int) -> str:
        return "calibration"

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
        if stage_name != "calibration":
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
        calibration_param = override_config.get("calibration.parameter_name", "overaspirate_vol")
        center = dict(best_candidate.get("params") or objective_config.get("seed_params", {}))
        if calibration_param in parameter_schema:
            spec = parameter_schema[calibration_param]
            minimum = float(spec.get("min", 0))
            maximum = float(spec.get("max", minimum))
            center_value = float(center.get(calibration_param, (minimum + maximum) / 2))
            delta = float(override_config.get("calibration.delta_fraction", 0.1)) * max(maximum - minimum, 0.1)
            first = dict(center)
            second = dict(center)
            first[calibration_param] = max(minimum, center_value - delta)
            second[calibration_param] = min(maximum, center_value + delta)
            return [
                {
                    "params": first,
                    "fixed_context": fixed_context,
                    "suggestor_type": "probe_baseline",
                    "result_requirements": self.stage_result_requirements(stage_name, override_config),
                },
                {
                    "params": second,
                    "fixed_context": fixed_context,
                    "suggestor_type": "probe_perturb",
                    "result_requirements": self.stage_result_requirements(stage_name, override_config),
                },
            ]
        return local_refinement_suggestions(
            parameter_schema=parameter_schema,
            center_params=center,
            round_size=2,
            search_fraction=0.1,
            fixed_context=fixed_context,
            result_requirements=self.stage_result_requirements(stage_name, override_config),
            suggestor_type="probe_fallback",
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
        if stage_name == "screening":
            best = self._best_for_round({**campaign, "state_json": state}, suggestion_details)
            state["best_candidate"] = best
            history = list(state.get("history", []))
            history.append({"target_index": state["current_target_index"], "target_volume_ul": state["current_target_volume_ul"], "stage_name": stage_name, "stage_round": stage_round, "best": best})
            state["history"] = history
            return StageTransition(action="advance_stage", stage_name="calibration", stage_round=1, state_json=state)

        if stage_name == "calibration":
            best = self._best_for_round({**campaign, "state_json": state}, suggestion_details)
            state["best_candidate"] = best
            derived = dict(state.get("derived_constraints", {}))
            derived["calibration_parameter"] = campaign["override_config"].get("calibration.parameter_name", "overaspirate_vol")
            derived["narrow_search_fraction"] = float(campaign["override_config"].get("bayesian.search_fraction", 0.1))
            state["derived_constraints"] = derived
            history = list(state.get("history", []))
            history.append({"target_index": state["current_target_index"], "target_volume_ul": state["current_target_volume_ul"], "stage_name": stage_name, "stage_round": stage_round, "best": best})
            state["history"] = history
            return StageTransition(action="advance_stage", stage_name="bayesian", stage_round=1, state_json=state)

        return super().on_round_complete(
            campaign={**campaign, "state_json": state},
            stage_name=stage_name,
            stage_round=stage_round,
            suggestion_details=suggestion_details,
        )
