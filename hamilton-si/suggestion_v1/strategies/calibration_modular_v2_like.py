from __future__ import annotations

import logging
import math
from typing import Any, Dict, List

from ..history import ensure_campaign_history
from .base import StageTransition, StrategyBase, summarize_suggestion, target_volume_ul
from .helpers import evenly_spaced_suggestions, local_refinement_suggestions, random_suggestions

logger = logging.getLogger(__name__)


class CalibrationModularV2LikeStrategy(StrategyBase):
    name = "calibration_modular_v2_like"
    label = "Calibration Modular V2 Like"
    description = "Uses screening, calibration, inherited checks, and optimizer refinement across targets."
    initial_stage_name = "screening"
    supported_stage_names = ("screening", "calibration", "inherited_check", "bayesian", "first_target_finalize")
    optimizer_stage_names = ("bayesian",)
    default_optimizer_key = "ax"

    def initial_state(self, objective_config: Dict[str, Any] | None = None) -> Dict[str, Any]:
        state = super().initial_state(objective_config)
        state.update(
            {
                "first_target_optimal_params": None,
                "last_target_optimal_params": None,
                "screening_best_candidate": None,
                "constraint_update": None,
                "inherited_trial_candidate": None,
                "optimizer_mode": "multi_objective",
            }
        )
        if self._has_anchor_seed(objective_config):
            state["first_target_optimal_params"] = self._anchor_seed_params(objective_config)
            state["optimizer_mode"] = "single_objective"
        return state

    def _has_anchor_seed(self, objective_config: Dict[str, Any] | None) -> bool:
        return bool((objective_config or {}).get("anchor_first_target_optimal_params"))

    def _anchor_seed_params(self, objective_config: Dict[str, Any] | None) -> Dict[str, Any]:
        return dict((objective_config or {}).get("anchor_first_target_optimal_params") or {})

    def get_initial_stage_name(self, objective_config: Dict[str, Any] | None = None) -> str:
        if self._has_anchor_seed(objective_config):
            return "calibration"
        return self.initial_stage_name

    def next_target_initial_stage(self, next_target_index: int) -> str:
        return "calibration"

    def resolve_optimizer_key(
        self,
        *,
        stage_name: str,
        stage_round: int,
        objective_config: Dict[str, Any],
        override_config: Dict[str, Any],
        state_json: Dict[str, Any],
        history,
    ) -> str | None:
        if stage_name != "bayesian":
            return None
        target_idx = self._current_target_index(state_json)
        if target_idx == 0 and override_config.get("bayesian.multi.optimizer_key"):
            return str(override_config["bayesian.multi.optimizer_key"])
        if target_idx > 0 and override_config.get("bayesian.single.optimizer_key"):
            return str(override_config["bayesian.single.optimizer_key"])
        return super().resolve_optimizer_key(
            stage_name=stage_name,
            stage_round=stage_round,
            objective_config=objective_config,
            override_config=override_config,
            state_json=state_json,
            history=history,
        )

    def resolve_optimizer_state_slot(
        self,
        *,
        optimizer_key: str,
        stage_name: str,
        stage_round: int,
        objective_config: Dict[str, Any],
        override_config: Dict[str, Any],
        state_json: Dict[str, Any],
        history,
    ) -> str:
        target_idx = self._current_target_index(state_json)
        objective_mode = "multi" if target_idx == 0 else "single"
        return f"{optimizer_key}:{stage_name}:{objective_mode}"

    def stage_result_requirements(self, stage_name: str, override_config: Dict[str, Any]) -> Dict[str, Any]:
        if stage_name in {"screening", "calibration"}:
            replicates = int(override_config.get(f"{stage_name}.replicates", 1))
        else:
            replicates = int(override_config.get(f"{stage_name}.replicates", 2))
        metrics = override_config.get(f"{stage_name}.required_metrics", ["volume_ul", "elapsed_s"])
        return {
            "replicates": replicates,
            "required_metrics": metrics,
            "completion_policy": "all_required_metrics_present",
        }

    def _current_target_index(self, state_json: Dict[str, Any]) -> int:
        return int(state_json.get("current_target_index", 0))

    def _volume_dependent_params(self, override_config: Dict[str, Any]) -> List[str]:
        return list(override_config.get("transfer.volume_dependent_params", ["overaspirate_vol", "blowout_vol"]))

    def _target_override(self, override_config: Dict[str, Any], target_idx: int, key: str, default: Any) -> Any:
        scoped = override_config.get(f"target.{target_idx}.{key}")
        if scoped is not None:
            return scoped
        return override_config.get(key, default)

    def _max_error_abs_ul_to_advance(self, override_config: Dict[str, Any], target_idx: int) -> float | None:
        value = self._target_override(
            override_config,
            target_idx,
            "success.max_error_abs_ul_to_advance",
            override_config.get("success.max_error_abs_ul_to_advance"),
        )
        if value is None:
            return None
        return float(value)

    def _meets_error_gate(self, candidate: Dict[str, Any], override_config: Dict[str, Any], target_idx: int) -> bool:
        max_error = self._max_error_abs_ul_to_advance(override_config, target_idx)
        if max_error is None:
            return True
        error_abs = candidate.get("error_abs_ul")
        if error_abs is None:
            return False
        return float(error_abs) <= max_error

    def _min_good_trials(self, override_config: Dict[str, Any], target_idx: int) -> int:
        if target_idx == 0:
            return int(override_config.get("success.min_good_trials_first_target", 5))
        return int(override_config.get("success.min_good_trials_later_targets", 2))

    def _min_bayesian_rounds_before_advance(self, override_config: Dict[str, Any], target_idx: int) -> int:
        default = 3 if target_idx == 0 else 2
        return int(
            self._target_override(
                override_config,
                target_idx,
                "bayesian.min_rounds_before_advance",
                override_config.get("bayesian.min_rounds_before_advance", default),
            )
        )

    def _bayesian_max_rounds(self, override_config: Dict[str, Any], target_idx: int) -> int:
        default = 8 if target_idx == 0 else 4
        return int(
            self._target_override(
                override_config,
                target_idx,
                "bayesian.max_rounds",
                override_config.get("bayesian.max_rounds", default),
            )
        )

    def _bayesian_can_complete_target(
        self,
        *,
        override_config: Dict[str, Any],
        target_idx: int,
        stage_round: int,
        successful_count: int,
        best: Dict[str, Any],
    ) -> bool:
        if stage_round < self._min_bayesian_rounds_before_advance(override_config, target_idx):
            return False
        if successful_count < self._min_good_trials(override_config, target_idx):
            return False
        return self._meets_error_gate(best, override_config, target_idx)

    def _baseline_params_for_calibration(
        self,
        *,
        target_idx: int,
        target_ul: float,
        state: Dict[str, Any],
        objective_config: Dict[str, Any],
        baseline: Dict[str, Any],
        calibration_param: str,
    ) -> Dict[str, Any]:
        merged = dict(baseline)
        curve = state.get("oa_curve") or (objective_config or {}).get("oa_curve")
        if not isinstance(curve, dict):
            return merged
        slope = curve.get("slope")
        intercept = curve.get("intercept")
        if slope is None or intercept is None:
            return merged
        predicted = float(slope) * float(target_ul) + float(intercept)
        break_ul = float(curve.get("low_volume_break_ul", 80.0))
        floor_oa = curve.get("low_volume_oa_ul")
        if target_ul < break_ul and floor_oa is not None:
            predicted = max(predicted, float(floor_oa))
        merged[calibration_param] = predicted
        logger.info(
            "strategy_oa_curve_baseline target_index=%s target_ul=%s %s=%.3f",
            target_idx,
            target_ul,
            calibration_param,
            predicted,
        )
        return merged

    def _tolerance_pct(self, target_ul: float, override_config: Dict[str, Any]) -> float:
        ranges = override_config.get(
            "success.volume_tolerance_ranges",
            [
                {"max_ul": 10, "tolerance_pct": 5.0},
                {"max_ul": 25, "tolerance_pct": 3.0},
                {"max_ul": 1000000, "tolerance_pct": 2.0},
            ],
        )
        for item in ranges:
            if target_ul <= float(item["max_ul"]):
                return float(item["tolerance_pct"])
        return float(ranges[-1]["tolerance_pct"])

    def _precision_tolerance_pct(self, override_config: Dict[str, Any]) -> float:
        return float(override_config.get("success.precision_tolerance_pct", 5.0))

    def _candidate_eval(self, detail: Dict[str, Any], target_ul: float, override_config: Dict[str, Any]) -> Dict[str, Any]:
        summary = summarize_suggestion(detail, target_ul, volume_weight=0.9, time_weight=0.1)
        volume_values = [float(item["value"]) for item in detail.get("analyzed_results", []) if item.get("metric") == "volume_ul" and item.get("accepted", True) and item.get("value") is not None]
        reps = len(volume_values)
        mean_volume = summary.get("mean_volume_ul")
        cv_pct = None
        if reps >= 2 and mean_volume not in (None, 0):
            mean = sum(volume_values) / reps
            variance = sum((value - mean) ** 2 for value in volume_values) / (reps - 1)
            cv_pct = (math.sqrt(variance) / mean) * 100 if mean else None
        absolute_deviation_pct = abs((mean_volume - target_ul) / target_ul) * 100 if mean_volume is not None and target_ul else None
        if absolute_deviation_pct is not None and absolute_deviation_pct > float(override_config.get("adaptive.deviation_threshold_pct", 10.0)):
            cv_pct = float(override_config.get("adaptive.penalty_variability_pct", 100.0))
        tolerance_pct = self._tolerance_pct(target_ul, override_config)
        precision_tolerance_pct = self._precision_tolerance_pct(override_config)
        successful = bool(
            reps >= int(override_config.get("success.min_replicates", 2))
            and absolute_deviation_pct is not None
            and absolute_deviation_pct <= tolerance_pct
            and cv_pct is not None
            and cv_pct <= precision_tolerance_pct
        )
        summary.update(
            {
                "replicate_count": reps,
                "cv_volume_pct": cv_pct,
                "absolute_deviation_pct": absolute_deviation_pct,
                "successful": successful,
                "tolerance_pct": tolerance_pct,
                "precision_tolerance_pct": precision_tolerance_pct,
            }
        )
        return summary

    def _min_replicate_count(self, override_config: Dict[str, Any]) -> int:
        return max(1, int(override_config.get("success.min_replicates", 2)))

    def _best_candidate(self, details: List[Dict[str, Any]], target_ul: float, override_config: Dict[str, Any], *, min_reps: int = 1) -> Dict[str, Any]:
        candidates = [self._candidate_eval(detail, target_ul, override_config) for detail in details]
        eligible = [item for item in candidates if item["mean_volume_ul"] is not None and item["replicate_count"] >= min_reps]
        if not eligible:
            raise ValueError("No eligible candidate found")
        return sorted(eligible, key=lambda item: (item["successful"] is False, item["composite_score"], item["error_abs_ul"]))[0]

    def _successful_candidates(self, details: List[Dict[str, Any]], target_ul: float, override_config: Dict[str, Any]) -> List[Dict[str, Any]]:
        return [item for item in (self._candidate_eval(detail, target_ul, override_config) for detail in details) if item["successful"]]

    def _merge_fixed_params(self, generated: List[Dict[str, Any]], fixed_params: Dict[str, Any]) -> List[Dict[str, Any]]:
        merged = []
        for item in generated:
            params = dict(fixed_params)
            params.update(item["params"])
            merged.append({**item, "params": params})
        return merged

    def _bayesian_round_size(
        self,
        target_idx: int,
        override_config: Dict[str, Any],
        *,
        uses_subsequent_flow: bool,
    ) -> int:
        default = 2 if uses_subsequent_flow else 3
        return int(
            self._target_override(
                override_config,
                target_idx,
                "bayesian.round_size",
                override_config.get("bayesian.round_size", default),
            )
        )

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
        state = self.ensure_state(objective_config, state_json)
        target_idx = self._current_target_index(state)
        fixed_context = self.build_fixed_context(state)
        if stage_name == "screening":
            round_size = int(override_config.get("screening.round_size", 4))
            result_requirements = self.stage_result_requirements(stage_name, override_config)
            seed_params = dict(objective_config.get("seed_params") or {})
            if bool(override_config.get("screening.lock_seed_params", False)):
                return evenly_spaced_suggestions(
                    parameter_schema=parameter_schema,
                    round_size=round_size,
                    fixed_params=seed_params,
                    fixed_context=fixed_context,
                    suggestor_type="screening_sobol",
                    result_requirements=result_requirements,
                )
            screening_fixed = dict(override_config.get("screening.fixed_params") or {})
            if seed_params and override_config.get("screening.mode", "local_refine") == "local_refine":
                search_fraction = float(override_config.get("screening.search_fraction", 0.3))
                logger.info(
                    "strategy_screening_generate mode=local_refine round_size=%s search_fraction=%s center_keys=%s",
                    round_size,
                    search_fraction,
                    list(seed_params.keys()),
                )
                return local_refinement_suggestions(
                    parameter_schema=parameter_schema,
                    center_params=seed_params,
                    round_size=round_size,
                    search_fraction=search_fraction,
                    fixed_context=fixed_context,
                    result_requirements=result_requirements,
                    suggestor_type="screening_sobol",
                )
            if seed_params and override_config.get("screening.mode") == "random":
                return random_suggestions(
                    parameter_schema=parameter_schema,
                    round_size=round_size,
                    fixed_params=screening_fixed,
                    fixed_context=fixed_context,
                    result_requirements=result_requirements,
                    suggestor_type="screening_sobol",
                )
            return evenly_spaced_suggestions(
                parameter_schema=parameter_schema,
                round_size=round_size,
                fixed_params=screening_fixed,
                fixed_context=fixed_context,
                suggestor_type="screening_sobol",
                result_requirements=result_requirements,
            )
        if stage_name == "calibration":
            if target_idx == 0 and not self._has_anchor_seed(objective_config):
                baseline = (state.get("screening_best_candidate") or {}).get("params") or objective_config.get("seed_params", {})
            else:
                baseline = state.get("first_target_optimal_params") or state.get("last_target_optimal_params") or objective_config.get("seed_params", {})
            calibration_param = override_config.get("calibration.parameter_name", "overaspirate_vol")
            target_ul = float(state.get("current_target_volume_ul", 0.0))
            baseline = self._baseline_params_for_calibration(
                target_idx=target_idx,
                target_ul=target_ul,
                state=state,
                objective_config=objective_config,
                baseline=dict(baseline or {}),
                calibration_param=calibration_param,
            )
            spec = parameter_schema.get(calibration_param)
            if not spec:
                raise ValueError(f"Calibration parameter not found in device schema: {calibration_param}")
            minimum = float(spec.get("min", 0))
            maximum = float(spec.get("max", minimum))
            center_value = float(baseline.get(calibration_param, (minimum + maximum) / 2))
            delta = float(override_config.get("calibration.delta_fraction", 0.1)) * max(maximum - minimum, 0.1)
            first = dict(baseline)
            second = dict(baseline)
            first[calibration_param] = max(minimum, center_value - delta)
            second[calibration_param] = min(maximum, center_value + delta)
            return [
                {"params": first, "fixed_context": fixed_context, "suggestor_type": "two_point_baseline", "result_requirements": self.stage_result_requirements(stage_name, override_config)},
                {"params": second, "fixed_context": fixed_context, "suggestor_type": "two_point_perturb", "result_requirements": self.stage_result_requirements(stage_name, override_config)},
            ]
        if stage_name == "inherited_check":
            inherited = state.get("inherited_trial_candidate") or {}
            return [
                {
                    "params": dict(inherited),
                    "fixed_context": fixed_context,
                    "suggestor_type": "inherited",
                    "result_requirements": self.stage_result_requirements(stage_name, override_config),
                }
            ]
        if stage_name == "bayesian":
            target_ul = state["current_target_volume_ul"]
            uses_subsequent_flow = target_idx > 0 or self._has_anchor_seed(objective_config)
            round_size = self._bayesian_round_size(
                target_idx,
                override_config,
                uses_subsequent_flow=uses_subsequent_flow,
            )
            objective_mode = "single" if uses_subsequent_flow else "multi"
            fixed_params = {}
            search_schema = parameter_schema
            if uses_subsequent_flow:
                if target_idx > 0:
                    last_optimal = state.get("last_target_optimal_params") or {}
                else:
                    last_optimal = state.get("first_target_optimal_params") or {}
                volume_dependent = set(self._volume_dependent_params(override_config))
                fixed_params = {key: value for key, value in last_optimal.items() if key not in volume_dependent}
                search_schema = {key: spec for key, spec in parameter_schema.items() if key in volume_dependent}
            optimizer_history = ensure_campaign_history(history)
            if uses_subsequent_flow:
                optimizer_history = optimizer_history.for_target(target_idx).for_stage("bayesian")
            logger.info(
                "strategy_bayesian_generate strategy=%s stage=%s round=%s target_index=%s target_ul=%s objective_mode=%s history_items=%s optimizer_history_items=%s search_params=%s fixed_params=%s",
                self.name,
                stage_name,
                stage_round,
                target_idx,
                target_ul,
                objective_mode,
                len(history),
                len(optimizer_history),
                list(search_schema.keys()),
                fixed_params,
            )
            generated = self.generate_optimizer_suggestions(
                stage_name=stage_name,
                stage_round=stage_round,
                parameter_schema=search_schema,
                objective_config=objective_config,
                override_config=override_config,
                state_json=state,
                history=optimizer_history,
                fixed_context=fixed_context,
                result_requirements=self.stage_result_requirements(stage_name, override_config),
                batch_size=round_size,
                optimizer_config={
                    "target_volume_ul": target_ul,
                    "objective_mode": objective_mode,
                },
            )
            if fixed_params:
                return self._merge_fixed_params(generated, fixed_params)
            return generated
        if stage_name == "first_target_finalize":
            best = state.get("best_candidate") or {}
            params = dict(best.get("params") or state.get("last_target_optimal_params") or objective_config.get("seed_params", {}))
            if state.get("constraint_update"):
                params[override_config.get("calibration.parameter_name", "overaspirate_vol")] = state["constraint_update"]["optimal_param_value"]
            return [
                {
                    "params": params,
                    "fixed_context": fixed_context,
                    "suggestor_type": "first_target_finalize_inherited",
                    "result_requirements": self.stage_result_requirements(stage_name, override_config),
                }
            ]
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
        target_idx = self._current_target_index(state)
        target_ul = target_volume_ul(campaign["objective_config"], state)
        override = campaign["override_config"]
        history = list(state.get("history", []))

        if stage_name == "screening":
            best = self._best_candidate(suggestion_details, target_ul, override, min_reps=1)
            state["screening_best_candidate"] = best
            state["best_candidate"] = best
            history.append({"target_index": target_idx, "stage_name": stage_name, "stage_round": stage_round, "best": best})
            state["history"] = history
            return StageTransition(action="advance_stage", stage_name="calibration", stage_round=1, state_json=state)

        if stage_name == "calibration":
            best = self._best_candidate(suggestion_details, target_ul, override, min_reps=1)
            calibration_param = override.get("calibration.parameter_name", "overaspirate_vol")
            state["constraint_update"] = {"optimal_param_value": best["params"].get(calibration_param), "source_stage": stage_name}
            state["best_candidate"] = best
            history.append({"target_index": target_idx, "stage_name": stage_name, "stage_round": stage_round, "best": best})
            state["history"] = history
            if target_idx == 0 and not self._has_anchor_seed(campaign["objective_config"]):
                state["optimizer_mode"] = "multi_objective"
                return StageTransition(action="advance_stage", stage_name="bayesian", stage_round=1, state_json=state)
            inherited = dict(state.get("last_target_optimal_params") or state.get("first_target_optimal_params") or best["params"])
            inherited[calibration_param] = state["constraint_update"]["optimal_param_value"]
            state["inherited_trial_candidate"] = inherited
            return StageTransition(action="advance_stage", stage_name="inherited_check", stage_round=1, state_json=state)

        if stage_name == "inherited_check":
            inherited_best = self._best_candidate(
                suggestion_details, target_ul, override, min_reps=self._min_replicate_count(override)
            )
            state["best_candidate"] = inherited_best
            history.append({"target_index": target_idx, "stage_name": stage_name, "stage_round": stage_round, "best": inherited_best})
            state["history"] = history
            advance_on_success = bool(override.get("inherited_check.advance_on_success", False))
            can_finalize_from_inherited = (
                advance_on_success
                and inherited_best["successful"]
                and self._meets_error_gate(inherited_best, override, target_idx)
            )
            if inherited_best["successful"]:
                state["last_target_optimal_params"] = inherited_best["params"]
                if state.get("first_target_optimal_params") is None:
                    state["first_target_optimal_params"] = inherited_best["params"]
            if can_finalize_from_inherited:
                logger.info(
                    "strategy_inherited_transition strategy=%s action=complete_target target_index=%s error_abs_ul=%s",
                    self.name,
                    target_idx,
                    inherited_best.get("error_abs_ul"),
                )
                return self.finalize_target_or_campaign(campaign, state, next_target_stage="calibration")
            logger.info(
                "strategy_inherited_transition strategy=%s action=refine_bayesian target_index=%s successful=%s advance_on_success=%s error_abs_ul=%s",
                self.name,
                target_idx,
                inherited_best["successful"],
                advance_on_success,
                inherited_best.get("error_abs_ul"),
            )
            state["optimizer_mode"] = "single_objective"
            return StageTransition(action="advance_stage", stage_name="bayesian", stage_round=1, state_json=state)

        if stage_name == "bayesian":
            min_reps = self._min_replicate_count(override)
            best = self._best_candidate(suggestion_details, target_ul, override, min_reps=min_reps)
            successful = self._successful_candidates(suggestion_details, target_ul, override)
            state["best_candidate"] = best
            history.append({"target_index": target_idx, "stage_name": stage_name, "stage_round": stage_round, "best": best, "successful_count": len(successful)})
            state["history"] = history
            min_good = self._min_good_trials(override, target_idx)
            max_rounds = self._bayesian_max_rounds(override, target_idx)
            min_rounds = self._min_bayesian_rounds_before_advance(override, target_idx)
            meets_criteria = self._bayesian_can_complete_target(
                override_config=override,
                target_idx=target_idx,
                stage_round=stage_round,
                successful_count=len(successful),
                best=best,
            )
            logger.info(
                "strategy_bayesian_result strategy=%s stage_round=%s target_index=%s best_params=%s successful=%s successful_count=%s min_good=%s min_rounds=%s max_rounds=%s meets_criteria=%s error_abs_ul=%s mean_elapsed_s=%s",
                self.name,
                stage_round,
                target_idx,
                best["params"],
                best["successful"],
                len(successful),
                min_good,
                min_rounds,
                max_rounds,
                meets_criteria,
                best["error_abs_ul"],
                best["mean_elapsed_s"],
            )
            if meets_criteria or stage_round >= max_rounds:
                if stage_round >= max_rounds and not meets_criteria:
                    logger.warning(
                        "strategy_bayesian_transition strategy=%s action=complete_target_budget target_index=%s error_abs_ul=%s",
                        self.name,
                        target_idx,
                        best.get("error_abs_ul"),
                    )
                state["last_target_optimal_params"] = best["params"]
                if target_idx == 0 and state.get("first_target_optimal_params") is None:
                    state["first_target_optimal_params"] = best["params"]
                    skip_if_good = bool(override.get("first_target_finalize.skip_if_good_trial", False))
                    if not (skip_if_good and best["successful"] and self._meets_error_gate(best, override, target_idx)):
                        return StageTransition(action="advance_stage", stage_name="first_target_finalize", stage_round=1, state_json=state)
                logger.info(
                    "strategy_bayesian_transition strategy=%s action=complete_target next_target_index=%s",
                    self.name,
                    target_idx + 1,
                )
                return self.finalize_target_or_campaign(campaign, state, next_target_stage="calibration")
            logger.info(
                "strategy_bayesian_transition strategy=%s action=next_round next_round=%s",
                self.name,
                stage_round + 1,
            )
            return StageTransition(action="next_round", stage_name="bayesian", stage_round=stage_round + 1, state_json=state)

        if stage_name == "first_target_finalize":
            final_best = self._best_candidate(
                suggestion_details, target_ul, override, min_reps=self._min_replicate_count(override)
            )
            original_best = state.get("best_candidate") or final_best
            chosen = final_best if final_best["successful"] and final_best["error_abs_ul"] < original_best.get("error_abs_ul", float("inf")) else original_best
            state["best_candidate"] = chosen
            state["first_target_optimal_params"] = chosen["params"]
            state["last_target_optimal_params"] = chosen["params"]
            history.append({"target_index": target_idx, "stage_name": stage_name, "stage_round": stage_round, "best": chosen})
            state["history"] = history
            return self.finalize_target_or_campaign(campaign, state, next_target_stage="calibration")

        return StageTransition(action="complete", state_json=state)
