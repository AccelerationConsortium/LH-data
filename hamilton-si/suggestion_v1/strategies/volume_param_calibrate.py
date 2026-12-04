from __future__ import annotations

import logging
from typing import Any, Dict, List

from .base import StageTransition, StrategyBase, summarize_suggestion, target_volume_ul
from .volume_param_extrapolation import (
    propose_calibration_adjustment,
    resolve_params_for_volume,
    volume_tolerance_ul,
)

logger = logging.getLogger(__name__)


class VolumeParamCalibrateStrategy(StrategyBase):
    """Adaptive volume calibration: one initial test, OA tuning, then verification.

    Accepts partial seed data (shared params + overaspirate anchors for some volumes),
    extrapolates missing volumes linearly, adapts overaspirate after each test, and
    finishes each target with a verification run.
    """

    name = "volume_param_calibrate"
    label = "Volume Param Calibrate"
    description = (
        "Multi-target volume calibration with seed/extrapolated params, one initial test "
        "per target, adaptive overaspirate tuning, and a final verification run."
    )
    initial_stage_name = "initial_test"
    supported_stage_names = ("initial_test", "adapt", "verify")
    optimizer_stage_names = ()
    default_optimizer_key = None
    supports_multi_target = True

    def initial_state(self, objective_config: Dict[str, Any] | None = None) -> Dict[str, Any]:
        state = super().initial_state(objective_config)
        state["volume_calibrate"] = {
            "working_params": None,
            "tuned_params_by_volume": {},
            "adapt_round": 0,
            "last_mean_volume_ul": None,
        }
        return state

    def ensure_state(self, objective_config: Dict[str, Any], state_json: Dict[str, Any] | None) -> Dict[str, Any]:
        state = super().ensure_state(objective_config, state_json)
        volume_state = dict(state.get("volume_calibrate") or {})
        volume_state.setdefault("working_params", None)
        volume_state.setdefault("tuned_params_by_volume", {})
        volume_state.setdefault("adapt_round", 0)
        volume_state.setdefault("last_mean_volume_ul", None)
        state["volume_calibrate"] = volume_state
        return state

    def next_target_initial_stage(self, next_target_index: int) -> str:
        return "initial_test"

    def _objective_config_hints(self) -> List[Dict[str, Any]]:
        hints = super()._objective_config_hints()
        hints.extend(
            [
                self._config_hint(
                    "shared_params",
                    "Shared transfer params",
                    "Device parameters shared across target volumes (flow rates, blowout, etc.).",
                    kind="object",
                    default={},
                ),
                self._config_hint(
                    "overaspirate_by_volume",
                    "Overaspirate by volume",
                    "Known overaspirate_vol anchors keyed by target volume in microliters.",
                    kind="object",
                    default={},
                ),
                self._config_hint(
                    "seed_params_by_volume",
                    "Seed params by volume",
                    "Optional full parameter sets keyed by volume; overrides shared/overaspirate anchors when present.",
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
                    "Volume-dependent parameter tuned during adapt rounds.",
                    kind="string",
                    default="overaspirate_vol",
                ),
                self._config_hint(
                    "transfer.volume_dependent_params",
                    "Volume-dependent params",
                    "Parameters extrapolated across volumes when anchors exist.",
                    kind="array",
                    default=["overaspirate_vol"],
                ),
                self._config_hint(
                    "calibrate.max_adapt_rounds",
                    "Max adapt rounds",
                    "Maximum number of adaptive tuning rounds after the initial test.",
                    kind="integer",
                    default=4,
                ),
                self._config_hint(
                    "calibrate.oa_error_gain",
                    "OA error gain",
                    "Microliters of calibration parameter change per microliter of volume error.",
                    kind="number",
                    default=0.67,
                ),
                self._config_hint(
                    "calibrate.oa_min_step",
                    "OA minimum step",
                    "Minimum absolute change applied to the calibration parameter per adapt round.",
                    kind="number",
                    default=0.5,
                ),
                self._config_hint(
                    "calibrate.tolerance_pct",
                    "Volume tolerance (%)",
                    "Acceptable absolute volume error as a percent of target when calibrate.tolerance_abs_ul is unset.",
                    kind="number",
                    default=1.0,
                ),
                self._config_hint(
                    "calibrate.tolerance_abs_ul",
                    "Volume tolerance (uL)",
                    "Fixed absolute volume tolerance; overrides tolerance_pct when set.",
                    kind="number",
                ),
                self._config_hint(
                    "calibrate.allow_extrapolation",
                    "Allow extrapolation",
                    "When true, linearly extrapolate anchors for volumes outside the seed range.",
                    kind="boolean",
                    default=True,
                ),
                self._config_hint(
                    "execution.protocol",
                    "Execution protocol",
                    "Trough execution mode: trough_to_scale (1ch aspirate from trough, dispense to scale) "
                    "or trough_column (4ch trough to dest column on B2).",
                    kind="string",
                    default="trough_to_scale",
                ),
                self._config_hint(
                    "execution.source_deck_location",
                    "Trough source deck",
                    "Deck position of the 8-trough reservoir (default B1).",
                    kind="string",
                    default="B1",
                ),
                self._config_hint(
                    "execution.dest_deck_location",
                    "Trough dest deck",
                    "Deck position of the 96-well destination plate (default B2).",
                    kind="string",
                    default="B2",
                ),
                self._config_hint(
                    "execution.tip_deck_location",
                    "Tip rack deck",
                    "Deck position of the tip rack (default D2).",
                    kind="string",
                    default="D2",
                ),
            ]
        )
        return hints

    def _override_config_defaults(self) -> Dict[str, Any]:
        defaults = super()._override_config_defaults()
        defaults.update(
            {
                "calibrate.parameter_name": "overaspirate_vol",
                "transfer.volume_dependent_params": ["overaspirate_vol"],
                "calibrate.max_adapt_rounds": 4,
                "calibrate.oa_error_gain": 0.67,
                "calibrate.oa_min_step": 0.5,
                "calibrate.tolerance_pct": 1.0,
                "calibrate.tolerance_abs_floor": 1.0,
                "calibrate.allow_extrapolation": True,
                "execution.protocol": "trough_to_scale",
                "execution.source_deck_location": "B1",
                "execution.dest_deck_location": "B2",
                "execution.tip_deck_location": "D2",
                "initial_test.replicates": 1,
                "adapt.replicates": 1,
                "verify.replicates": 1,
            }
        )
        return defaults

    def _volume_calibrate_state(self, state_json: Dict[str, Any]) -> Dict[str, Any]:
        return dict(state_json.get("volume_calibrate") or {})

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

    def _resolve_working_params(
        self,
        *,
        objective_config: Dict[str, Any],
        parameter_schema: Dict[str, Any],
        override_config: Dict[str, Any],
        state_json: Dict[str, Any],
    ) -> Dict[str, Any]:
        volume_state = self._volume_calibrate_state(state_json)
        if volume_state.get("working_params"):
            return dict(volume_state["working_params"])
        tuned = {
            float(volume): dict(params)
            for volume, params in (volume_state.get("tuned_params_by_volume") or {}).items()
        }
        return resolve_params_for_volume(
            state_json["current_target_volume_ul"],
            objective_config=objective_config,
            parameter_schema=parameter_schema,
            override_config=override_config,
            tuned_params_by_volume=tuned,
        )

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
        params = self._resolve_working_params(
            objective_config=objective_config,
            parameter_schema=parameter_schema,
            override_config=override_config,
            state_json=state,
        )
        suggestor_type = {
            "initial_test": "volume_calibrate_initial",
            "adapt": "volume_calibrate_adapt",
            "verify": "volume_calibrate_verify",
        }.get(stage_name, stage_name)
        return [
            self._suggestion_item(
                params=params,
                state_json=state,
                override_config=override_config,
                stage_name=stage_name,
                suggestor_type=suggestor_type,
            )
        ]

    def _round_summary(
        self,
        suggestion_details: List[Dict[str, Any]],
        target_ul: float,
        override_config: Dict[str, Any],
    ) -> Dict[str, Any]:
        if not suggestion_details:
            raise ValueError("Expected at least one suggestion detail for round completion")
        volume_weight = float(override_config.get("objective.volume_weight", 0.9))
        time_weight = float(override_config.get("objective.time_weight", 0.1))
        return summarize_suggestion(
            suggestion_details[0],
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
        params = dict(summary["params"])
        calibration_param = self._calibration_param(override_config)
        measured = float(summary["mean_volume_ul"])
        current_value = float(params[calibration_param])
        params[calibration_param] = propose_calibration_adjustment(
            current_value,
            measured_volume_ul=measured,
            target_volume_ul=target_ul,
            parameter_schema=parameter_schema,
            override_config=override_config,
            calibration_param=calibration_param,
        )
        volume_state = self._volume_calibrate_state(state)
        volume_state["working_params"] = params
        volume_state["last_mean_volume_ul"] = measured
        volume_state["adapt_round"] = int(volume_state.get("adapt_round") or 0) + 1
        state["volume_calibrate"] = volume_state
        logger.info(
            "volume_calibrate_adapt target_ul=%s measured_ul=%s old_%s=%s new_%s=%s adapt_round=%s",
            target_ul,
            measured,
            calibration_param,
            current_value,
            calibration_param,
            params[calibration_param],
            volume_state["adapt_round"],
        )
        return params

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
        summary = self._round_summary(suggestion_details, target_ul, override)
        history = list(state.get("history", []))
        volume_state = self._volume_calibrate_state(state)
        calibration_param = self._calibration_param(override)
        max_adapt_rounds = int(override.get("calibrate.max_adapt_rounds", 4))

        if stage_name == "initial_test":
            volume_state["working_params"] = dict(summary["params"])
            volume_state["last_mean_volume_ul"] = summary.get("mean_volume_ul")
            volume_state["adapt_round"] = 0
            state["volume_calibrate"] = volume_state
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
            if self._within_tolerance(summary, target_ul, override):
                return StageTransition(action="advance_stage", stage_name="verify", stage_round=1, state_json=state)
            self._apply_adaptation(
                summary=summary,
                target_ul=target_ul,
                parameter_schema=self._calibration_parameter_schema(override),
                override_config=override,
                state=state,
            )
            return StageTransition(action="advance_stage", stage_name="adapt", stage_round=1, state_json=state)

        if stage_name == "adapt":
            volume_state["working_params"] = dict(summary["params"])
            volume_state["last_mean_volume_ul"] = summary.get("mean_volume_ul")
            state["volume_calibrate"] = volume_state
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
                parameter_schema=self._calibration_parameter_schema(override),
                override_config=override,
                state=state,
            )
            return StageTransition(action="next_round", stage_name="adapt", stage_round=stage_round + 1, state_json=state)

        if stage_name == "verify":
            tuned = dict(volume_state.get("tuned_params_by_volume") or {})
            tuned[str(target_ul)] = dict(summary["params"])
            volume_state["tuned_params_by_volume"] = tuned
            volume_state["working_params"] = None
            volume_state["adapt_round"] = 0
            volume_state["last_mean_volume_ul"] = summary.get("mean_volume_ul")
            state["volume_calibrate"] = volume_state
            state["best_candidate"] = summary
            history.append(
                {
                    "target_index": target_idx,
                    "stage_name": stage_name,
                    "stage_round": stage_round,
                    "summary": summary,
                    "verified": True,
                }
            )
            state["history"] = history
            logger.info(
                "volume_calibrate_verify_complete target_ul=%s %s=%s mean_volume_ul=%s error_abs_ul=%s",
                target_ul,
                calibration_param,
                summary["params"].get(calibration_param),
                summary.get("mean_volume_ul"),
                summary.get("error_abs_ul"),
            )
            return self.finalize_target_or_campaign(campaign, state, next_target_stage="initial_test")

        return StageTransition(action="complete", state_json=state)
