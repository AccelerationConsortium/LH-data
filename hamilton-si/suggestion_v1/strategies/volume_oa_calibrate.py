from __future__ import annotations

import logging
import math
from typing import Any, Dict, List

from ..calibration.planner import plan_volume
from ..calibration.prior import prior_calibration_entries
from ..calibration.store import CalibrationStore
from ..calibration.two_point import (
    clamp_and_round_oa,
    interpolate_oa_from_points,
    two_point_oa_values,
)
from .base import StageTransition, StrategyBase, summarize_suggestion, target_volume_ul
from .volume_param_extrapolation import propose_calibration_adjustment, volume_tolerance_ul

logger = logging.getLogger(__name__)

CONFIRM_SUGGESTOR_TYPE = "volume_oa_confirm"
DEFAULT_CONFIRM_TOLERANCE_PCT = 3.0


def effective_calibration_spec(
    *,
    parameter_schema: Dict[str, Any],
    override_config: Dict[str, Any],
    calibration_param: str,
) -> Dict[str, Any]:
    """Intersection of override calibration bounds and device parameter schema."""

    schema_spec = dict(parameter_schema.get(calibration_param) or {})
    bounds = dict(override_config.get("calibrate.parameter_bounds") or {})
    minimum = float(bounds.get("min", schema_spec.get("min", 0.0)))
    maximum = float(bounds.get("max", schema_spec.get("max", minimum)))
    if "min" in schema_spec:
        minimum = max(minimum, float(schema_spec["min"]))
    if "max" in schema_spec:
        maximum = min(maximum, float(schema_spec["max"]))
    spec: Dict[str, Any] = {"min": minimum, "max": maximum}
    round_to = bounds.get("round_to", schema_spec.get("round_to"))
    if round_to is not None:
        spec["round_to"] = round_to
    return spec


class VolumeOaCalibrateStrategy(StrategyBase):
    """Fast OA calibration: two-point interpolation, verify, optional adapt.

    Locks a shared liquid recipe (flow rates, settling, etc.) and tunes only the
    volume-dependent calibration parameter (default overaspirate_vol) per target
    volume. Skips two-point when anchors already bracket the target with high
    confidence.
    """

    name = "volume_oa_calibrate"
    label = "Volume OA Calibrate"
    description = (
        "Multi-target OA calibration with locked shared params: two-point "
        "interpolation, verification, and deterministic adapt rounds. Accepts "
        "prior_calibration from earlier sessions to seed OA; every scheduled "
        "target volume is recalibrated today."
    )
    initial_stage_name = "two_point"
    supported_stage_names = ("two_point", "verify", "adapt")
    optimizer_stage_names = ()
    default_optimizer_key = None
    supports_multi_target = True

    def initial_state(self, objective_config: Dict[str, Any] | None = None) -> Dict[str, Any]:
        state = super().initial_state(objective_config)
        state["volume_oa_calibrate"] = {
            "tuned_params_by_volume": {},
            "working_params": None,
            "adapt_round": 0,
            "last_mean_volume_ul": None,
            "two_point": None,
            "interpolated_oa": None,
            "current_plan": None,
        }
        return state

    def ensure_state(self, objective_config: Dict[str, Any], state_json: Dict[str, Any] | None) -> Dict[str, Any]:
        state = super().ensure_state(objective_config, state_json)
        volume_state = dict(state.get("volume_oa_calibrate") or {})
        volume_state.setdefault("tuned_params_by_volume", {})
        volume_state.setdefault("working_params", None)
        volume_state.setdefault("adapt_round", 0)
        volume_state.setdefault("last_mean_volume_ul", None)
        volume_state.setdefault("two_point", None)
        volume_state.setdefault("interpolated_oa", None)
        volume_state.setdefault("current_plan", None)
        state["volume_oa_calibrate"] = volume_state
        return state

    def _planner_override_from_objective(self, objective_config: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "volume_oa_calibrate.verify_only": bool(
                objective_config.get("volume_oa_calibrate_verify_only", False)
            ),
            "volume_oa_calibrate.verify_only_on_seed_anchors": bool(
                objective_config.get("volume_oa_calibrate_verify_only_on_seed_anchors", False)
            ),
            "volume_oa_calibrate.min_measured_anchors_for_verify_only": int(
                objective_config.get("volume_oa_calibrate_min_measured_anchors_for_verify_only", 2)
            ),
            "volume_oa_calibrate.max_extrapolation_ul_for_verify_only": float(
                objective_config.get("volume_oa_calibrate_max_extrapolation_ul_for_verify_only", 0.0)
            ),
            "volume_oa_calibrate.always_recalibrate_targets": bool(
                objective_config.get("volume_oa_calibrate_always_recalibrate_targets", True)
            ),
        }

    def get_initial_stage_name(self, objective_config: Dict[str, Any] | None = None) -> str:
        objective_config = objective_config or {}
        store = CalibrationStore(objective_config=objective_config)
        targets = objective_config.get("target_volumes_ul") or [100.0]
        plan = plan_volume(store, float(targets[0]), self._planner_override_from_objective(objective_config), objective_config=objective_config)
        return plan.entry_stage

    def next_target_initial_stage(self, next_target_index: int) -> str:
        return "two_point"

    def _objective_config_hints(self) -> List[Dict[str, Any]]:
        hints = super()._objective_config_hints()
        hints.extend(
            [
                self._config_hint(
                    "shared_params",
                    "Shared transfer params",
                    "Fixed device parameters shared across volumes (non-OA recipe).",
                    kind="object",
                    default={},
                ),
                self._config_hint(
                    "overaspirate_by_volume",
                    "Overaspirate by volume",
                    "Known OA anchors keyed by target volume in microliters.",
                    kind="object",
                    default={},
                ),
                self._config_hint(
                    "seed_params_by_volume",
                    "Seed params by volume",
                    "Optional full parameter sets keyed by volume.",
                    kind="object",
                    default={},
                ),
                self._config_hint(
                    "prior_calibration",
                    "Prior calibration",
                    "Historical volume/OA pairs from earlier sessions (seed only; targets are still rerun).",
                    kind="array",
                    default=[],
                ),
                self._config_hint(
                    "prior_oa_by_volume",
                    "Prior OA by volume",
                    "Shorthand map of historical volume_ul to overaspirate_vol.",
                    kind="object",
                    default={},
                ),
            ]
        )
        return hints

    def _override_config_hints(self) -> List[Dict[str, Any]]:
        hints = super()._override_config_hints()
        hints.extend(
            [
                self._config_hint(
                    "calibrate.parameter_name",
                    "Calibration parameter",
                    "Volume-dependent parameter tuned during calibration.",
                    kind="string",
                    default="overaspirate_vol",
                ),
                self._config_hint(
                    "two_point.delta_fraction",
                    "Two-point delta fraction",
                    "Fraction of calibration parameter range used for two-point spread.",
                    kind="number",
                    default=0.1,
                ),
                self._config_hint(
                    "two_point.min_spread_ul",
                    "Two-point minimum spread",
                    "Minimum OA spread between two-point calibration runs (uL).",
                    kind="number",
                    default=2.0,
                ),
                self._config_hint(
                    "calibrate.max_adapt_rounds",
                    "Max adapt rounds",
                    "Maximum adaptive OA correction rounds after failed verify.",
                    kind="integer",
                    default=2,
                ),
                self._config_hint(
                    "calibrate.oa_error_gain",
                    "OA error gain",
                    "Microliters of OA change per microliter of volume error.",
                    kind="number",
                    default=0.67,
                ),
                self._config_hint(
                    "calibrate.tolerance_pct",
                    "Volume tolerance (%)",
                    "Acceptable volume error as percent of target.",
                    kind="number",
                    default=1.0,
                ),
                self._config_hint(
                    "volume_oa_calibrate.verify_only",
                    "Verify only",
                    "Skip two-point and run verify using extrapolated OA (not applied to scheduled targets when always_recalibrate_targets is true).",
                    kind="boolean",
                    default=False,
                ),
                self._config_hint(
                    "volume_oa_calibrate.always_recalibrate_targets",
                    "Always recalibrate targets",
                    "When true, every target_volumes_ul entry runs two-point even if prior calibration exists for that volume.",
                    kind="boolean",
                    default=True,
                ),
                self._config_hint(
                    "volume_oa_calibrate.conditional_verify",
                    "Conditional verify",
                    "When true, append a confirmation measurement on verify/adapt rounds whose first reading is within confirm tolerance.",
                    kind="boolean",
                    default=False,
                ),
                self._config_hint(
                    "conditional.confirm_tolerance_pct",
                    "Confirm tolerance (%)",
                    "First verify/adapt reading must be within this percent of target to trigger a confirmation measurement.",
                    kind="number",
                    default=DEFAULT_CONFIRM_TOLERANCE_PCT,
                ),
            ]
        )
        return hints

    def _override_config_defaults(self) -> Dict[str, Any]:
        defaults = super()._override_config_defaults()
        defaults.update(
            {
                "calibrate.parameter_name": "overaspirate_vol",
                "two_point.delta_fraction": 0.1,
                "two_point.min_spread_ul": 2.0,
                "calibrate.max_adapt_rounds": 2,
                "calibrate.oa_error_gain": 0.67,
                "calibrate.oa_min_step": 0.5,
                "calibrate.tolerance_pct": 1.0,
                "calibrate.tolerance_abs_floor": 1.0,
                "calibrate.allow_extrapolation": True,
                "two_point.replicates": 1,
                "verify.replicates": 1,
                "adapt.replicates": 1,
                "volume_oa_calibrate.always_recalibrate_targets": True,
            }
        )
        return defaults

    def _calibration_param(self, override_config: Dict[str, Any]) -> str:
        return str(override_config.get("calibrate.parameter_name", "overaspirate_vol"))

    def _calibration_parameter_schema(self, override_config: Dict[str, Any]) -> Dict[str, Any]:
        calibration_param = self._calibration_param(override_config)
        bounds = dict(override_config.get("calibrate.parameter_bounds") or {})
        return {
            calibration_param: {
                "min": bounds.get("min", 0.0),
                "max": bounds.get("max", 1000.0),
                "round_to": bounds.get("round_to", 0.1),
            }
        }

    def _volume_state(self, state_json: Dict[str, Any]) -> Dict[str, Any]:
        return dict(state_json.get("volume_oa_calibrate") or {})

    def _store(self, objective_config: Dict[str, Any], state_json: Dict[str, Any]) -> CalibrationStore:
        volume_state = self._volume_state(state_json)
        tuned = {
            float(volume): dict(params)
            for volume, params in (volume_state.get("tuned_params_by_volume") or {}).items()
        }
        return CalibrationStore(
            objective_config=objective_config,
            tuned_params_by_volume=tuned,
            calibration_param=self._calibration_param({}),
        )

    def _store_for_campaign(
        self,
        objective_config: Dict[str, Any],
        state_json: Dict[str, Any],
        override_config: Dict[str, Any],
    ) -> CalibrationStore:
        volume_state = self._volume_state(state_json)
        tuned = {
            float(volume): dict(params)
            for volume, params in (volume_state.get("tuned_params_by_volume") or {}).items()
        }
        return CalibrationStore(
            objective_config=objective_config,
            tuned_params_by_volume=tuned,
            calibration_param=self._calibration_param(override_config),
        )

    def _plan_for_current_target(
        self,
        *,
        objective_config: Dict[str, Any],
        state_json: Dict[str, Any],
        override_config: Dict[str, Any],
    ):
        target_ul = float(state_json["current_target_volume_ul"])
        store = self._store_for_campaign(objective_config, state_json, override_config)
        return plan_volume(store, target_ul, override_config, objective_config=objective_config)

    def _prepare_target_plan(
        self,
        state: Dict[str, Any],
        *,
        objective_config: Dict[str, Any],
        override_config: Dict[str, Any],
    ) -> str:
        plan = self._plan_for_current_target(
            objective_config=objective_config,
            state_json=state,
            override_config=override_config,
        )
        volume_state = self._volume_state(state)
        volume_state["current_plan"] = plan.as_dict()
        volume_state["prior_calibration"] = prior_calibration_entries(objective_config)
        volume_state["two_point"] = None
        volume_state["interpolated_oa"] = None
        volume_state["working_params"] = None
        volume_state["adapt_round"] = 0
        volume_state["last_mean_volume_ul"] = None
        state["volume_oa_calibrate"] = volume_state
        logger.info(
            "volume_oa_calibrate_plan target_ul=%s entry_stage=%s confidence=%s predicted_oa=%.3f",
            plan.target_volume_ul,
            plan.entry_stage,
            plan.confidence,
            plan.predicted_oa,
        )
        return plan.entry_stage

    def _suggestion_item(
        self,
        *,
        params: Dict[str, Any],
        state_json: Dict[str, Any],
        override_config: Dict[str, Any],
        stage_name: str,
        suggestor_type: str,
    ) -> Dict[str, Any]:
        return {
            "params": params,
            "fixed_context": self.build_fixed_context(
                state_json,
                extra={"calibration_stage": stage_name},
            ),
            "suggestor_type": suggestor_type,
            "result_requirements": self.stage_result_requirements(stage_name, override_config),
        }

    def _resolve_base_params(
        self,
        *,
        objective_config: Dict[str, Any],
        parameter_schema: Dict[str, Any],
        override_config: Dict[str, Any],
        state_json: Dict[str, Any],
        oa_value: float | None = None,
    ) -> Dict[str, Any]:
        target_ul = float(state_json["current_target_volume_ul"])
        store = self._store_for_campaign(objective_config, state_json, override_config)
        if oa_value is None:
            plan = self._plan_for_current_target(
                objective_config=objective_config,
                state_json=state_json,
                override_config=override_config,
            )
            oa_value = plan.predicted_oa
        calibration_param = self._calibration_param(override_config)
        param_spec = effective_calibration_spec(
            parameter_schema=parameter_schema,
            override_config=override_config,
            calibration_param=calibration_param,
        )
        rounded_oa = clamp_and_round_oa(float(oa_value), param_spec)
        params = store.resolve_params(
            target_ul,
            parameter_schema=parameter_schema,
            override_config=override_config,
            oa_override=rounded_oa,
        )
        return params

    def generate_round(
        self,
        *,
        stage_name: str,
        stage_round: int,
        parameter_schema: Dict[str, Any],
        objective_config: Dict[str, Any],
        override_config: Dict[str, Any],
        state_json: Dict[str, Any],
        history,
    ) -> List[Dict[str, Any]]:
        state = self.ensure_state(objective_config, state_json)
        calibration_param = self._calibration_param(override_config)
        param_spec = effective_calibration_spec(
            parameter_schema=parameter_schema,
            override_config=override_config,
            calibration_param=calibration_param,
        )
        minimum = float(param_spec.get("min", 0.0))
        maximum = float(param_spec.get("max", minimum))

        if stage_name == "two_point":
            plan = self._plan_for_current_target(
                objective_config=objective_config,
                state_json=state,
                override_config=override_config,
            )
            center_oa = min(max(float(plan.predicted_oa), minimum), maximum)
            delta_fraction = float(
                override_config.get(
                    "two_point.delta_fraction",
                    override_config.get("calibration.delta_fraction", 0.1),
                )
            )
            min_spread = float(override_config.get("two_point.min_spread_ul", 2.0))
            low_oa, high_oa = two_point_oa_values(
                center_oa,
                minimum=minimum,
                maximum=maximum,
                delta_fraction=delta_fraction,
                min_spread=min_spread,
            )
            low_params = self._resolve_base_params(
                objective_config=objective_config,
                parameter_schema=parameter_schema,
                override_config=override_config,
                state_json=state,
                oa_value=low_oa,
            )
            high_params = self._resolve_base_params(
                objective_config=objective_config,
                parameter_schema=parameter_schema,
                override_config=override_config,
                state_json=state,
                oa_value=high_oa,
            )
            return [
                self._suggestion_item(
                    params=low_params,
                    state_json=state,
                    override_config=override_config,
                    stage_name=stage_name,
                    suggestor_type="volume_oa_two_point_low",
                ),
                self._suggestion_item(
                    params=high_params,
                    state_json=state,
                    override_config=override_config,
                    stage_name=stage_name,
                    suggestor_type="volume_oa_two_point_high",
                ),
            ]

        if stage_name in {"verify", "adapt"}:
            volume_state = self._volume_state(state)
            params = dict(volume_state.get("working_params") or {})
            if not params:
                interpolated = volume_state.get("interpolated_oa")
                params = self._resolve_base_params(
                    objective_config=objective_config,
                    parameter_schema=parameter_schema,
                    override_config=override_config,
                    state_json=state,
                    oa_value=interpolated,
                )
            suggestor_type = "volume_oa_verify" if stage_name == "verify" else "volume_oa_adapt"
            return [
                self._suggestion_item(
                    params=params,
                    state_json=state,
                    override_config=override_config,
                    stage_name=stage_name,
                    suggestor_type=suggestor_type,
                )
            ]

        raise ValueError(f"Unsupported stage: {stage_name}")

    def _conditional_verify_enabled(self, override_config: Dict[str, Any]) -> bool:
        return bool(override_config.get("volume_oa_calibrate.conditional_verify", False))

    def _confirm_tolerance_pct(self, override_config: Dict[str, Any]) -> float:
        return float(
            override_config.get("conditional.confirm_tolerance_pct", DEFAULT_CONFIRM_TOLERANCE_PCT)
        )

    @staticmethod
    def _is_confirmation(detail: Dict[str, Any]) -> bool:
        fixed_context = detail.get("fixed_context") or {}
        return detail.get("suggestor_type") == CONFIRM_SUGGESTOR_TYPE or bool(
            fixed_context.get("is_confirmation")
        )

    def _merge_round_details(self, suggestion_details: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        confirmations_by_primary: Dict[Any, List[Dict[str, Any]]] = {}
        primaries: List[Dict[str, Any]] = []
        for detail in suggestion_details:
            if self._is_confirmation(detail):
                primary_id = (detail.get("fixed_context") or {}).get("primary_suggestion_id")
                confirmations_by_primary.setdefault(primary_id, []).append(detail)
            else:
                primaries.append(detail)
        merged: List[Dict[str, Any]] = []
        for primary in primaries:
            analyzed = list(primary.get("analyzed_results") or [])
            for confirm in confirmations_by_primary.get(primary["suggestion_id"], []):
                analyzed = analyzed + list(confirm.get("analyzed_results") or [])
            merged.append({**primary, "analyzed_results": analyzed})
        return merged

    def _make_confirmation_spec(
        self,
        primary: Dict[str, Any],
        stage_name: str,
        override_config: Dict[str, Any],
    ) -> Dict[str, Any]:
        primary_context = dict(primary.get("fixed_context") or {})
        confirm_context = {
            **primary_context,
            "is_confirmation": True,
            "primary_suggestion_id": primary["suggestion_id"],
        }
        return {
            "params": dict(primary["params"]),
            "fixed_context": confirm_context,
            "suggestor_type": CONFIRM_SUGGESTOR_TYPE,
            "result_requirements": self.stage_result_requirements(stage_name, override_config),
        }

    def _absolute_deviation_pct(self, mean_volume_ul: float, target_ul: float) -> float:
        return abs(float(mean_volume_ul) - float(target_ul)) / float(target_ul) * 100.0

    def _maybe_extend_with_confirmation(
        self,
        *,
        stage_name: str,
        stage_round: int,
        suggestion_details: List[Dict[str, Any]],
        target_ul: float,
        override_config: Dict[str, Any],
        state: Dict[str, Any],
    ) -> StageTransition | None:
        if not self._conditional_verify_enabled(override_config):
            return None
        if any(self._is_confirmation(detail) for detail in suggestion_details):
            return None
        primary = next(detail for detail in suggestion_details if not self._is_confirmation(detail))
        summary = self._round_summary([primary], target_ul, override_config)
        mean_volume = summary.get("mean_volume_ul")
        if mean_volume is None:
            return None
        deviation_pct = self._absolute_deviation_pct(float(mean_volume), target_ul)
        if deviation_pct > self._confirm_tolerance_pct(override_config):
            return None
        logger.info(
            "volume_oa_calibrate_conditional_confirm stage=%s round=%s deviation_pct=%.3f tolerance_pct=%.3f suggestion_id=%s",
            stage_name,
            stage_round,
            deviation_pct,
            self._confirm_tolerance_pct(override_config),
            primary.get("suggestion_id"),
        )
        return StageTransition(
            action="extend_round",
            stage_name=stage_name,
            stage_round=stage_round,
            state_json=state,
            suggestions=[
                self._make_confirmation_spec(primary, stage_name, override_config),
            ],
        )

    def _round_summary(
        self,
        suggestion_details: List[Dict[str, Any]],
        target_ul: float,
        override_config: Dict[str, Any],
    ) -> Dict[str, Any]:
        if not suggestion_details:
            raise ValueError("Expected at least one suggestion detail for round completion")
        merged = self._merge_round_details(suggestion_details)
        if len(merged) != 1:
            raise ValueError("Expected exactly one primary suggestion for round summary")
        volume_weight = float(override_config.get("objective.volume_weight", 0.9))
        time_weight = float(override_config.get("objective.time_weight", 0.1))
        return summarize_suggestion(
            merged[0],
            target_ul,
            volume_weight=volume_weight,
            time_weight=time_weight,
        )

    def _within_tolerance(
        self,
        summary: Dict[str, Any],
        target_ul: float,
        override_config: Dict[str, Any],
    ) -> bool:
        mean_volume = summary.get("mean_volume_ul")
        if mean_volume is None:
            return False
        tolerance = volume_tolerance_ul(target_ul, override_config)
        return abs(float(mean_volume) - float(target_ul)) <= tolerance

    def _apply_adaptation(
        self,
        *,
        summary: Dict[str, Any],
        target_ul: float,
        parameter_schema: Dict[str, Any],
        override_config: Dict[str, Any],
        state: Dict[str, Any],
    ) -> Dict[str, Any]:
        schema = dict(parameter_schema)
        schema.update(self._calibration_parameter_schema(override_config))
        params = dict(summary["params"])
        calibration_param = self._calibration_param(override_config)
        measured = float(summary["mean_volume_ul"])
        current_value = float(params[calibration_param])
        params[calibration_param] = propose_calibration_adjustment(
            current_value,
            measured_volume_ul=measured,
            target_volume_ul=target_ul,
            parameter_schema=schema,
            override_config=override_config,
            calibration_param=calibration_param,
        )
        volume_state = self._volume_state(state)
        volume_state["working_params"] = params
        volume_state["last_mean_volume_ul"] = measured
        volume_state["adapt_round"] = int(volume_state.get("adapt_round") or 0) + 1
        state["volume_oa_calibrate"] = volume_state
        logger.info(
            "volume_oa_calibrate_adapt target_ul=%s measured_ul=%s old_%s=%s new_%s=%s adapt_round=%s",
            target_ul,
            measured,
            calibration_param,
            current_value,
            calibration_param,
            params[calibration_param],
            volume_state["adapt_round"],
        )
        return params

    def _finalize_two_point(
        self,
        *,
        suggestion_details: List[Dict[str, Any]],
        target_ul: float,
        override_config: Dict[str, Any],
        state: Dict[str, Any],
    ) -> None:
        if len(suggestion_details) < 2:
            raise ValueError("Two-point calibration requires two completed suggestions")
        calibration_param = self._calibration_param(override_config)
        summaries = [self._round_summary([detail], target_ul, override_config) for detail in suggestion_details]
        summaries = sorted(summaries, key=lambda item: float(item["params"][calibration_param]))
        low = summaries[0]
        high = summaries[1]
        low_oa = float(low["params"][calibration_param])
        high_oa = float(high["params"][calibration_param])
        min_slope = float(override_config.get("two_point.min_slope", 0.1))
        max_slope = float(override_config.get("two_point.max_slope", 1.5))
        if math.isclose(low_oa, high_oa):
            logger.warning(
                "volume_oa_calibrate_two_point_degenerate target_ul=%s oa=%.3f "
                "volumes=(%.3f, %.3f); using shared OA for verify",
                target_ul,
                low_oa,
                float(low["mean_volume_ul"]),
                float(high["mean_volume_ul"]),
            )
            optimal_oa = low_oa
            slope = 0.0
            slope_trusted = False
        else:
            result = interpolate_oa_from_points(
                target_volume_ul=target_ul,
                oa_a=low_oa,
                volume_a=float(low["mean_volume_ul"]),
                oa_b=high_oa,
                volume_b=float(high["mean_volume_ul"]),
                min_slope=min_slope,
                max_slope=max_slope,
            )
            optimal_oa = result.optimal_oa
            slope = result.slope_ul_per_ul
            slope_trusted = result.slope_trusted
        schema = self._calibration_parameter_schema(override_config)
        optimal_oa = clamp_and_round_oa(optimal_oa, schema.get(calibration_param))
        volume_state = self._volume_state(state)
        volume_state["two_point"] = {
            "low": low,
            "high": high,
            "slope_ul_per_ul": slope,
            "slope_trusted": slope_trusted,
            "degenerate": math.isclose(low_oa, high_oa),
        }
        volume_state["interpolated_oa"] = optimal_oa
        volume_state["working_params"] = None
        state["volume_oa_calibrate"] = volume_state
        logger.info(
            "volume_oa_calibrate_two_point target_ul=%s optimal_oa=%.3f slope=%.3f trusted=%s",
            target_ul,
            optimal_oa,
            slope,
            slope_trusted,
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
        override = campaign["override_config"]
        target_idx = int(state["current_target_index"])
        target_ul = target_volume_ul(campaign["objective_config"], state)
        history = list(state.get("history", []))
        volume_state = self._volume_state(state)
        calibration_param = self._calibration_param(override)
        max_adapt_rounds = int(override.get("calibrate.max_adapt_rounds", 2))
        schema = self._calibration_parameter_schema(override)

        if stage_name == "two_point":
            self._finalize_two_point(
                suggestion_details=suggestion_details,
                target_ul=target_ul,
                override_config=override,
                state=state,
            )
            history.append(
                {
                    "target_index": target_idx,
                    "stage_name": stage_name,
                    "stage_round": stage_round,
                    "two_point": state["volume_oa_calibrate"].get("two_point"),
                    "interpolated_oa": state["volume_oa_calibrate"]["interpolated_oa"],
                }
            )
            state["history"] = history
            return StageTransition(action="advance_stage", stage_name="verify", stage_round=1, state_json=state)

        if stage_name == "verify":
            extend = self._maybe_extend_with_confirmation(
                stage_name=stage_name,
                stage_round=stage_round,
                suggestion_details=suggestion_details,
                target_ul=target_ul,
                override_config=override,
                state=state,
            )
            if extend is not None:
                return extend

            summary = self._round_summary(suggestion_details, target_ul, override)
            state["best_candidate"] = summary
            adapt_round = int(volume_state.get("adapt_round") or 0)
            within = self._within_tolerance(summary, target_ul, override)
            should_complete = within or adapt_round > 0
            history.append(
                {
                    "target_index": target_idx,
                    "stage_name": stage_name,
                    "stage_round": stage_round,
                    "summary": summary,
                    "within_tolerance": within,
                    "confirmed": any(self._is_confirmation(detail) for detail in suggestion_details),
                }
            )
            state["history"] = history

            if not should_complete:
                logger.info(
                    "volume_oa_calibrate_verify_miss target_ul=%s error_abs_ul=%s",
                    target_ul,
                    summary.get("error_abs_ul"),
                )
                self._apply_adaptation(
                    summary=summary,
                    target_ul=target_ul,
                    parameter_schema=schema,
                    override_config=override,
                    state=state,
                )
                return StageTransition(action="advance_stage", stage_name="adapt", stage_round=1, state_json=state)

            tuned = dict(volume_state.get("tuned_params_by_volume") or {})
            tuned[str(target_ul)] = dict(summary["params"])
            volume_state["tuned_params_by_volume"] = tuned
            volume_state["working_params"] = None
            volume_state["adapt_round"] = 0
            state["volume_oa_calibrate"] = volume_state
            logger.info(
                "volume_oa_calibrate_verify_complete target_ul=%s %s=%s error_abs_ul=%s within=%s",
                target_ul,
                calibration_param,
                summary["params"].get(calibration_param),
                summary.get("error_abs_ul"),
                within,
            )
            transition = self.finalize_target_or_campaign(
                campaign,
                state,
                next_target_stage="two_point",
            )
            if transition.action == "advance_stage" and transition.state_json is not None:
                next_stage = self._prepare_target_plan(
                    transition.state_json,
                    objective_config=campaign["objective_config"],
                    override_config=override,
                )
                return StageTransition(
                    action="advance_stage",
                    stage_name=next_stage,
                    stage_round=1,
                    state_json=transition.state_json,
                )
            return transition

        if stage_name == "adapt":
            extend = self._maybe_extend_with_confirmation(
                stage_name=stage_name,
                stage_round=stage_round,
                suggestion_details=suggestion_details,
                target_ul=target_ul,
                override_config=override,
                state=state,
            )
            if extend is not None:
                return extend

            summary = self._round_summary(suggestion_details, target_ul, override)
            volume_state = self._volume_state(state)
            volume_state["working_params"] = dict(summary["params"])
            state["volume_oa_calibrate"] = volume_state
            state["best_candidate"] = summary
            history.append(
                {
                    "target_index": target_idx,
                    "stage_name": stage_name,
                    "stage_round": stage_round,
                    "summary": summary,
                }
            )
            state["history"] = history
            within = self._within_tolerance(summary, target_ul, override)
            if within or int(volume_state.get("adapt_round") or 0) >= max_adapt_rounds:
                return StageTransition(action="advance_stage", stage_name="verify", stage_round=1, state_json=state)
            self._apply_adaptation(
                summary=summary,
                target_ul=target_ul,
                parameter_schema=schema,
                override_config=override,
                state=state,
            )
            return StageTransition(action="next_round", stage_name="adapt", stage_round=stage_round + 1, state_json=state)

        return StageTransition(action="complete", state_json=state)
