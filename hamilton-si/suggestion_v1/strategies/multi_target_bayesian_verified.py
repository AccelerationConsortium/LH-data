from __future__ import annotations

import logging
import math
from typing import Any, Dict, List

from .base import StageTransition, StrategyBase, summarize_suggestion

logger = logging.getLogger(__name__)


class MultiTargetBayesianVerifiedStrategy(StrategyBase):
    name = "multi_target_bayesian_verified"
    label = "Multi Target Bayesian Verified"
    description = "Bootstraps and verifies across targets, allowing transfer and fallback policies."
    initial_stage_name = "bootstrap"
    supported_stage_names = ("bootstrap", "bayesian_explore", "verification")
    optimizer_stage_names = ("bootstrap", "bayesian_explore")
    default_optimizer_key = "ax"
    default_target_volumes_ul = (150.0, 100.0, 70.0)

    def initial_state(self, objective_config: Dict[str, Any] | None = None) -> Dict[str, Any]:
        state = super().initial_state(objective_config)
        state.update(
            {
                "accepted_candidates_by_target": {},
                "verification_candidate": None,
                "verification_context": None,
                "freeze_plan": {},
                "last_target_optimal_params": None,
                "first_target_optimal_params": None,
                "sobol_generated_count": 0,
                "checkpoint_verify_count_by_target": {},
                "post_checkpoint_baseline_error": None,
                "post_checkpoint_resume_bayesian_round": None,
            }
        )
        return state

    def _objective_config_defaults(self) -> Dict[str, Any]:
        defaults = super()._objective_config_defaults()
        defaults["target_volumes_ul"] = list(self.default_target_volumes_ul)
        return defaults

    def _override_config_hints(self) -> List[Dict[str, Any]]:
        hints = super()._override_config_hints()
        hints.extend(
            [
                self._config_hint(
                    "ax.sobol_trials",
                    "Bootstrap Sobol trials",
                    "Total bootstrap suggestions allocated to the first target before Bayesian refinement.",
                    kind="integer",
                    default=24,
                ),
                self._config_hint(
                    "bootstrap.round_size",
                    "Bootstrap round size",
                    "Suggestions per bootstrap round for the first target.",
                    kind="integer",
                    default=4,
                ),
                self._config_hint(
                    "bootstrap.later_targets_enabled",
                    "Bootstrap later targets",
                    "Keep this disabled so later targets inherit the prior optimum and only re-optimize allowed volume-dependent parameters.",
                    kind="boolean",
                    default=False,
                ),
                self._config_hint(
                    "transfer.volume_dependent_params",
                    "Later-target free params",
                    "Device parameters that may change after the first target. Set this to ['overaspirate_vol'] so all other parameters stay frozen.",
                    kind="array",
                    default=["overaspirate_vol"],
                ),
                self._config_hint(
                    "bayesian.min_rounds_before_verify",
                    "Later-target min Bayesian rounds",
                    "Minimum number of Bayesian rounds for later targets before verification is allowed.",
                    kind="integer",
                    default=6,
                ),
                self._config_hint(
                    "target.0.bayesian.round_size",
                    "First-target Bayesian round size",
                    "Suggestions per Bayesian round for target index 0.",
                    kind="integer",
                    default=3,
                ),
                self._config_hint(
                    "target.0.bayesian.max_rounds",
                    "First-target Bayesian max rounds",
                    "Maximum Bayesian rounds for target index 0 before verification.",
                    kind="integer",
                    default=15,
                ),
                self._config_hint(
                    "target.0.bayesian.min_rounds_before_verify",
                    "First-target min Bayesian rounds",
                    "Minimum Bayesian rounds for target index 0 before verification is allowed.",
                    kind="integer",
                    default=15,
                ),
                self._config_hint(
                    "verification.replicates",
                    "Verification replicates",
                    "Replicate count used for the single verification suggestion at each target.",
                    kind="integer",
                    default=3,
                ),
                self._config_hint(
                    "verification.max_error_pct",
                    "Verification max error (%)",
                    "Maximum allowed percent error during verification. Override per target with target.<index>.verification.max_error_pct.",
                    kind="number",
                    default=5.0,
                ),
                self._config_hint(
                    "verification.checkpoint_enabled",
                    "Interleaved checkpoint verification",
                    "When true, jump to verification as soon as the best Bayesian arm is better than verification.checkpoint_max_error_abs_ul (after min rounds), then optionally resume Bayesian search.",
                    kind="boolean",
                    default=False,
                ),
                self._config_hint(
                    "verification.checkpoint_max_error_abs_ul",
                    "Checkpoint error threshold (µL)",
                    "Trigger checkpoint verification when best error_abs_ul is at or below this value.",
                    kind="number",
                    default=1.5,
                ),
                self._config_hint(
                    "verification.checkpoint_max_per_target",
                    "Checkpoint verifications per target",
                    "Maximum number of checkpoint (interleaved) verification rounds per target.",
                    kind="integer",
                    default=2,
                ),
                self._config_hint(
                    "verification.resume_bayesian_after_checkpoint_pass",
                    "Resume search after checkpoint pass",
                    "If true, a passed checkpoint verification returns to bayesian_explore instead of advancing to the next target.",
                    kind="boolean",
                    default=False,
                ),
                self._config_hint(
                    "verification.early_advance_on_plateau",
                    "Advance target after post-checkpoint plateau",
                    "After resuming from a passed checkpoint, advance to the next target if there is no meaningful improvement for plateau_rounds_after_checkpoint Bayesian rounds.",
                    kind="boolean",
                    default=False,
                ),
                self._config_hint(
                    "verification.plateau_rounds_after_checkpoint",
                    "Plateau rounds after checkpoint",
                    "Bayesian rounds allowed after a checkpoint resume before early_advance_on_plateau may fire.",
                    kind="integer",
                    default=2,
                ),
                self._config_hint(
                    "verification.plateau_min_improvement_abs_ul",
                    "Plateau improvement (µL)",
                    "Minimum absolute error improvement vs the post-checkpoint baseline to reset the plateau clock.",
                    kind="number",
                    default=0.25,
                ),
            ]
        )
        return hints

    def _override_config_defaults(self) -> Dict[str, Any]:
        defaults = super()._override_config_defaults()
        defaults.update(
            {
                "ax.sobol_trials": 24,
                "bootstrap.round_size": 4,
                "bootstrap.later_targets_enabled": False,
                "bayesian.round_size": 2,
                "bayesian.max_rounds": 6,
                "bayesian.min_rounds_before_verify": 6,
                "target.0.bayesian.round_size": 3,
                "target.0.bayesian.max_rounds": 15,
                "target.0.bayesian.min_rounds_before_verify": 15,
                "transfer.volume_dependent_params": ["overaspirate_vol"],
                "verification.replicates": 3,
                "verification.max_error_pct": 5.0,
                "verification.checkpoint_enabled": False,
                "verification.checkpoint_max_error_abs_ul": 1.5,
                "verification.checkpoint_max_per_target": 2,
                "verification.resume_bayesian_after_checkpoint_pass": False,
                "verification.early_advance_on_plateau": False,
                "verification.plateau_rounds_after_checkpoint": 2,
                "verification.plateau_min_improvement_abs_ul": 0.25,
            }
        )
        return defaults

    def stage_result_requirements(self, stage_name: str, override_config: Dict[str, Any]) -> Dict[str, Any]:
        if stage_name == "verification":
            replicates = int(override_config.get("verification.replicates", 3))
            metrics = override_config.get("verification.required_metrics", ["volume_ul", "elapsed_s"])
        elif stage_name == "bootstrap":
            replicates = int(override_config.get("bootstrap.replicates", 1))
            metrics = override_config.get("bootstrap.required_metrics", ["volume_ul", "elapsed_s"])
        else:
            replicates = int(override_config.get("bayesian.replicates", 1))
            metrics = override_config.get("bayesian.required_metrics", ["volume_ul", "elapsed_s"])
        return {
            "replicates": replicates,
            "required_metrics": metrics,
            "completion_policy": "all_required_metrics_present",
        }

    def next_target_initial_stage(self, next_target_index: int) -> str:
        return "bayesian_explore"

    def _target_index(self, state_json: Dict[str, Any]) -> int:
        return int(state_json.get("current_target_index", 0))

    def _target_volume_ul(self, state_json: Dict[str, Any]) -> float:
        return float(state_json["current_target_volume_ul"])

    def _objective_mode(self, target_index: int) -> str:
        return "multi" if target_index == 0 else "single"

    def _optimizer_state_slot(self, optimizer_key: str, target_index: int) -> str:
        return f"{optimizer_key}:{self._objective_mode(target_index)}"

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
        if stage_name not in {"bootstrap", "bayesian_explore"}:
            return None
        target_index = self._target_index(state_json)
        objective_mode = self._objective_mode(target_index)
        specific_key = override_config.get(f"{stage_name}.{objective_mode}.optimizer_key")
        if specific_key:
            return str(specific_key)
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
        target_index = self._target_index(state_json)
        return self._optimizer_state_slot(optimizer_key, target_index)

    def _modeled_context_schema(self, state_json: Dict[str, Any]) -> Dict[str, Any]:
        volumes = [float(item["target_volume_ul"]) for item in state_json.get("targets", [])]
        minimum = min(volumes) if volumes else 0.0
        maximum = max(volumes) if volumes else minimum
        if minimum == maximum:
            maximum = minimum + 1.0
        return {
            "target_volume_ul": {
                "type": "float",
                "min": minimum,
                "max": maximum,
            }
        }

    def _volume_dependent_params(self, parameter_schema: Dict[str, Any], override_config: Dict[str, Any]) -> List[str]:
        configured = override_config.get("transfer.volume_dependent_params")
        if configured:
            return [name for name in configured if name in parameter_schema]
        return list(parameter_schema.keys())

    def _frozen_param_names(self, parameter_schema: Dict[str, Any], override_config: Dict[str, Any]) -> List[str]:
        configured = override_config.get("transfer.frozen_params_after_first_target")
        if configured:
            return [name for name in configured if name in parameter_schema]
        volume_dependent = set(self._volume_dependent_params(parameter_schema, override_config))
        return [name for name in parameter_schema.keys() if name not in volume_dependent]

    def _baseline_params(self, state_json: Dict[str, Any]) -> Dict[str, Any]:
        accepted = state_json.get("accepted_candidates_by_target") or {}
        current_target_index = self._target_index(state_json)
        previous_key = str(current_target_index - 1)
        if previous_key in accepted:
            return dict((accepted[previous_key] or {}).get("params") or {})
        if state_json.get("last_target_optimal_params"):
            return dict(state_json["last_target_optimal_params"])
        if state_json.get("first_target_optimal_params"):
            return dict(state_json["first_target_optimal_params"])
        return {}

    def _fixed_generation_params(
        self,
        *,
        state_json: Dict[str, Any],
        parameter_schema: Dict[str, Any],
        override_config: Dict[str, Any],
    ) -> Dict[str, Any]:
        fixed = {
            "target_volume_ul": self._target_volume_ul(state_json),
        }
        current_target_index = self._target_index(state_json)
        if current_target_index == 0:
            state_json["freeze_plan"] = {}
            return fixed
        baseline = self._baseline_params(state_json)
        freeze_names = self._frozen_param_names(parameter_schema, override_config)
        freeze_plan = {name: baseline[name] for name in freeze_names if name in baseline}
        fixed.update(freeze_plan)
        state_json["freeze_plan"] = freeze_plan
        return fixed

    def _candidate_eval(
        self,
        suggestion_detail: Dict[str, Any],
        target_ul: float,
        target_index: int,
    ) -> Dict[str, Any]:
        time_weight = 0.1 if target_index == 0 else 0.02
        summary = summarize_suggestion(suggestion_detail, target_ul, volume_weight=0.9, time_weight=time_weight)
        volume_values = [
            float(item["value"])
            for item in suggestion_detail.get("analyzed_results", [])
            if item.get("metric") == "volume_ul" and item.get("accepted", True) and item.get("value") is not None
        ]
        replicate_count = len(volume_values)
        mean_volume = summary.get("mean_volume_ul")
        cv_pct = None
        if replicate_count >= 2 and mean_volume not in (None, 0):
            variance = sum((value - mean_volume) ** 2 for value in volume_values) / max(replicate_count - 1, 1)
            cv_pct = (math.sqrt(variance) / mean_volume) * 100 if mean_volume else None
        summary.update(
            {
                "replicate_count": replicate_count,
                "cv_volume_pct": cv_pct,
                "verification_status": suggestion_detail.get("verification_status"),
            }
        )
        return summary

    def _best_candidate(
        self,
        suggestion_details: List[Dict[str, Any]],
        target_ul: float,
        target_index: int,
        *,
        min_reps: int,
    ) -> Dict[str, Any]:
        candidates = [
            self._candidate_eval(detail, target_ul, target_index)
            for detail in suggestion_details
            if detail.get("completion", {}).get("is_complete")
        ]
        eligible = [item for item in candidates if item["mean_volume_ul"] is not None and item["replicate_count"] >= min_reps]
        if not eligible:
            raise ValueError("No eligible candidate found")
        return sorted(eligible, key=self._candidate_sort_key)[0]

    def _candidate_sort_key(self, item: Dict[str, Any]) -> tuple[Any, ...]:
        return (
            item.get("verification_status") != "passed",
            item["error_abs_ul"],
            item["cv_volume_pct"] if item["cv_volume_pct"] is not None else float("inf"),
            item["mean_elapsed_s"] if item["mean_elapsed_s"] is not None else float("inf"),
            int(item.get("stage_round") or 0),
            int(item.get("suggestion_id") or 0),
        )

    def _best_historical_candidate(
        self,
        *,
        state_json: Dict[str, Any],
        target_index: int,
        min_reps: int,
    ) -> Dict[str, Any]:
        eligible: List[Dict[str, Any]] = []
        for item in state_json.get("history", []):
            if item.get("target_index") != target_index:
                continue
            if item.get("stage_name") not in {"bootstrap", "bayesian_explore"}:
                continue
            best = dict(item.get("best") or {})
            if best.get("mean_volume_ul") is None:
                continue
            if int(best.get("replicate_count") or 0) < min_reps:
                continue
            eligible.append(best)
        if not eligible:
            raise ValueError("No eligible historical candidate found")
        return sorted(eligible, key=self._candidate_sort_key)[0]

    def _history_errors(self, state_json: Dict[str, Any], target_index: int) -> List[float]:
        errors: List[float] = []
        for item in state_json.get("history", []):
            if item.get("target_index") != target_index or item.get("stage_name") != "bayesian_explore":
                continue
            best = item.get("best") or {}
            if best.get("error_abs_ul") is not None:
                errors.append(float(best["error_abs_ul"]))
        return errors

    def _target_override(
        self,
        override_config: Dict[str, Any],
        target_index: int,
        key: str,
        default: Any,
    ) -> Any:
        return override_config.get(f"target.{target_index}.{key}", override_config.get(key, default))

    def _checkpoint_verify_count(self, state_json: Dict[str, Any], target_index: int) -> int:
        raw = state_json.get("checkpoint_verify_count_by_target") or {}
        return int(raw.get(str(target_index), 0))

    def _verification_trigger_kind(
        self,
        *,
        best: Dict[str, Any],
        stage_round: int,
        state_json: Dict[str, Any],
        override_config: Dict[str, Any],
        target_index: int,
    ) -> str | None:
        """Return ``terminal`` (end-of-phase verify), ``checkpoint`` (interleaved good-arm verify), or None."""
        max_rounds = int(self._target_override(override_config, target_index, "bayesian.max_rounds", 5 if target_index == 0 else 3))
        min_rounds = int(
            self._target_override(
                override_config,
                target_index,
                "bayesian.min_rounds_before_verify",
                2 if target_index == 0 else 1,
            )
        )
        eligibility_error = float(
            self._target_override(
                override_config,
                target_index,
                "bayesian.eligibility_error_abs_ul",
                2.0 if target_index == 0 else 1.0,
            )
        )
        required_reps = int(self.stage_result_requirements("bayesian_explore", override_config)["replicates"])
        if best["replicate_count"] < required_reps:
            return None
        if stage_round >= max_rounds:
            return "terminal"
        if stage_round < min_rounds:
            return None
        if bool(override_config.get("verification.checkpoint_enabled", False)):
            cap = int(override_config.get("verification.checkpoint_max_per_target", 2))
            if self._checkpoint_verify_count(state_json, target_index) < cap:
                ck_thr = float(override_config.get("verification.checkpoint_max_error_abs_ul", 1.5))
                if best.get("error_abs_ul") is not None and float(best["error_abs_ul"]) <= ck_thr:
                    return "checkpoint"
        if best["error_abs_ul"] > eligibility_error:
            return None
        stagnation_rounds = int(self._target_override(override_config, target_index, "bayesian.stagnation_rounds", 2))
        min_improvement = float(self._target_override(override_config, target_index, "bayesian.min_improvement_abs_ul", 0.25))
        errors = self._history_errors(state_json, target_index)
        if len(errors) < stagnation_rounds:
            return None
        recent = errors[-stagnation_rounds:]
        improvement = recent[0] - recent[-1]
        if improvement <= min_improvement:
            return "terminal"
        return None

    def _should_attempt_verification(
        self,
        *,
        best: Dict[str, Any],
        stage_round: int,
        state_json: Dict[str, Any],
        override_config: Dict[str, Any],
        target_index: int,
    ) -> bool:
        return (
            self._verification_trigger_kind(
                best=best,
                stage_round=stage_round,
                state_json=state_json,
                override_config=override_config,
                target_index=target_index,
            )
            is not None
        )

    def _maybe_clear_post_checkpoint_tracking(
        self,
        *,
        state: Dict[str, Any],
        best: Dict[str, Any],
        override_config: Dict[str, Any],
    ) -> None:
        baseline = state.get("post_checkpoint_baseline_error")
        if baseline is None:
            return
        min_improve = float(override_config.get("verification.plateau_min_improvement_abs_ul", 0.25))
        if best.get("error_abs_ul") is None:
            return
        if float(best["error_abs_ul"]) <= float(baseline) - min_improve:
            state.pop("post_checkpoint_baseline_error", None)
            state.pop("post_checkpoint_resume_bayesian_round", None)

    def _should_plateau_early_finalize(
        self,
        *,
        state: Dict[str, Any],
        override_config: Dict[str, Any],
        target_index: int,
        stage_round: int,
        best: Dict[str, Any],
    ) -> bool:
        if not bool(override_config.get("verification.early_advance_on_plateau", False)):
            return False
        baseline = state.get("post_checkpoint_baseline_error")
        resume_at = state.get("post_checkpoint_resume_bayesian_round")
        if baseline is None or resume_at is None:
            return False
        plateau_n = int(override_config.get("verification.plateau_rounds_after_checkpoint", 2))
        min_improve = float(override_config.get("verification.plateau_min_improvement_abs_ul", 0.25))
        if stage_round < int(resume_at) + plateau_n:
            return False
        if best.get("error_abs_ul") is None:
            return False
        return float(best["error_abs_ul"]) > float(baseline) - min_improve

    def _finalize_target_after_pass(
        self,
        *,
        campaign: Dict[str, Any],
        state: Dict[str, Any],
        target_index: int,
        verification_best: Dict[str, Any],
        override: Dict[str, Any],
    ) -> StageTransition:
        accepted = dict(state.get("accepted_candidates_by_target") or {})
        accepted[str(target_index)] = verification_best
        state["accepted_candidates_by_target"] = accepted
        state["best_candidate"] = verification_best
        state["last_target_optimal_params"] = verification_best["params"]
        if state.get("first_target_optimal_params") is None:
            state["first_target_optimal_params"] = verification_best["params"]
        state["verification_candidate"] = None
        state["verification_context"] = None
        state["post_checkpoint_baseline_error"] = None
        state["post_checkpoint_resume_bayesian_round"] = None
        state["stop_reason"] = None
        logger.info(
            "strategy_verification_result strategy=%s target_index=%s status=passed params=%s",
            self.name,
            target_index,
            verification_best["params"],
        )
        return self.finalize_target_or_campaign(
            campaign,
            state,
            next_target_stage=self._next_target_stage(
                next_target_index=target_index + 1,
                state_json=state,
                override_config=override,
            ),
        )

    def _verification_passed(
        self,
        candidate: Dict[str, Any],
        override_config: Dict[str, Any],
        *,
        target_index: int,
        target_ul: float,
    ) -> bool:
        max_error_pct = self._target_override(
            override_config,
            target_index,
            "verification.max_error_pct",
            override_config.get("verification.max_error_pct", 5.0),
        )
        max_error_abs = override_config.get("verification.max_error_abs_ul")
        max_cv = float(override_config.get("verification.max_cv_pct", 5.0))
        max_elapsed = override_config.get("verification.max_elapsed_s")
        if candidate["mean_volume_ul"] is None or candidate["error_abs_ul"] is None:
            return False
        if max_error_abs is not None:
            if candidate["error_abs_ul"] > float(max_error_abs):
                return False
        else:
            if target_ul <= 0:
                return False
            error_pct = (float(candidate["error_abs_ul"]) / float(target_ul)) * 100.0
            if error_pct > float(max_error_pct):
                return False
        if candidate["cv_volume_pct"] is None or candidate["cv_volume_pct"] > max_cv:
            return False
        if max_elapsed is not None and candidate["mean_elapsed_s"] is not None and candidate["mean_elapsed_s"] > float(max_elapsed):
            return False
        return True

    def _should_bootstrap_target(self, *, target_index: int, state_json: Dict[str, Any], override_config: Dict[str, Any]) -> bool:
        if int(state_json.get("sobol_generated_count", 0)) >= int(override_config.get("ax.sobol_trials", 5)):
            return False
        if target_index == 0:
            return True
        return bool(override_config.get("bootstrap.later_targets_enabled", False))

    def _next_target_stage(self, *, next_target_index: int, state_json: Dict[str, Any], override_config: Dict[str, Any]) -> str:
        if next_target_index >= len(state_json.get("targets", [])):
            return "bayesian_explore"
        if self._should_bootstrap_target(target_index=next_target_index, state_json=state_json, override_config=override_config):
            return "bootstrap"
        return "bayesian_explore"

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
        target_index = self._target_index(state)
        target_ul = self._target_volume_ul(state)
        fixed_context = self.build_fixed_context(state)

        if stage_name == "verification":
            candidate = state.get("verification_candidate") or state.get("best_candidate") or {}
            params = dict(candidate.get("params") or self._baseline_params(state))
            logger.info(
                "strategy_verification_generate strategy=%s target_index=%s target_ul=%s params=%s",
                self.name,
                target_index,
                target_ul,
                params,
            )
            return [
                {
                    "params": params,
                    "fixed_context": fixed_context,
                    "suggestor_type": "verification_best_candidate",
                    "result_requirements": self.stage_result_requirements("verification", override_config),
                }
            ]

        if stage_name not in {"bootstrap", "bayesian_explore"}:
            raise ValueError(f"Unsupported stage: {stage_name}")

        sobol_limit = int(override_config.get("ax.sobol_trials", 5))
        remaining_sobol = max(sobol_limit - int(state.get("sobol_generated_count", 0)), 0)
        if stage_name == "bootstrap":
            round_size = min(
                int(self._target_override(override_config, target_index, "bootstrap.round_size", 2)),
                max(remaining_sobol, 1),
            )
        else:
            round_size = int(
                self._target_override(
                    override_config,
                    target_index,
                    "bayesian.round_size",
                    2 if target_index == 0 else 1,
                )
            )
        fixed_generation_params = self._fixed_generation_params(
            state_json=state,
            parameter_schema=parameter_schema,
            override_config=override_config,
        )
        objective_mode = self._objective_mode(target_index)
        logger.info(
            "strategy_generate strategy=%s stage=%s round=%s target_index=%s target_ul=%s objective_mode=%s round_size=%s fixed_generation_params=%s sobol_generated=%s sobol_limit=%s history_items=%s",
            self.name,
            stage_name,
            stage_round,
            target_index,
            target_ul,
            objective_mode,
            round_size,
            fixed_generation_params,
            state.get("sobol_generated_count", 0),
            sobol_limit,
            len(history),
        )
        generated = self.generate_optimizer_suggestions(
            stage_name=stage_name,
            stage_round=stage_round,
            parameter_schema=parameter_schema,
            objective_config=objective_config,
            override_config=override_config,
            state_json=state,
            history=history,
            fixed_context=fixed_context,
            result_requirements=self.stage_result_requirements(stage_name, override_config),
            batch_size=round_size,
            optimizer_config={
                "target_volume_ul": target_ul,
                "objective_mode": objective_mode,
                "modeled_context_schema": self._modeled_context_schema(state),
                "fixed_generation_params": fixed_generation_params,
                "hidden_param_names": ["target_volume_ul"],
            },
        )
        if stage_name == "bootstrap":
            state["sobol_generated_count"] = int(state.get("sobol_generated_count", 0)) + len(generated)
        return generated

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
        target_index = self._target_index(state)
        target_ul = self._target_volume_ul(state)
        history = list(state.get("history", []))

        if stage_name in {"bootstrap", "bayesian_explore"}:
            best = self._best_candidate(
                suggestion_details,
                target_ul,
                target_index,
                min_reps=int(self.stage_result_requirements(stage_name, override)["replicates"]),
            )
            state["best_candidate"] = best
            history.append(
                {
                    "target_index": target_index,
                    "target_volume_ul": target_ul,
                    "stage_name": stage_name,
                    "stage_round": stage_round,
                    "best": best,
                }
            )
            state["history"] = history

            if stage_name == "bootstrap":
                if self._should_bootstrap_target(target_index=target_index, state_json=state, override_config=override):
                    logger.info(
                        "strategy_bootstrap_transition strategy=%s action=next_round target_index=%s stage_round=%s sobol_generated=%s",
                        self.name,
                        target_index,
                        stage_round + 1,
                        state.get("sobol_generated_count", 0),
                    )
                    return StageTransition(action="next_round", stage_name="bootstrap", stage_round=stage_round + 1, state_json=state)
                logger.info(
                    "strategy_bootstrap_transition strategy=%s action=advance_stage target_index=%s next_stage=bayesian_explore",
                    self.name,
                    target_index,
                )
                return StageTransition(action="advance_stage", stage_name="bayesian_explore", stage_round=1, state_json=state)

            self._maybe_clear_post_checkpoint_tracking(state=state, best=best, override_config=override)
            if self._should_plateau_early_finalize(
                state=state,
                override_config=override,
                target_index=target_index,
                stage_round=stage_round,
                best=best,
            ):
                plateau_best = dict(best)
                plateau_best["verification_status"] = "passed"
                history = list(state.get("history", []))
                history.append(
                    {
                        "target_index": target_index,
                        "target_volume_ul": target_ul,
                        "stage_name": "bayesian_explore",
                        "stage_round": stage_round,
                        "best": plateau_best,
                        "verification_status": "passed_plateau",
                    }
                )
                state["history"] = history
                logger.info(
                    "strategy_plateau_early_advance strategy=%s target_index=%s stage_round=%s error_abs_ul=%s",
                    self.name,
                    target_index,
                    stage_round,
                    best.get("error_abs_ul"),
                )
                return self._finalize_target_after_pass(
                    campaign=campaign,
                    state=state,
                    target_index=target_index,
                    verification_best=plateau_best,
                    override=override,
                )

            trigger_kind = self._verification_trigger_kind(
                best=best,
                stage_round=stage_round,
                state_json=state,
                override_config=override,
                target_index=target_index,
            )
            should_verify = self._should_attempt_verification(
                best=best,
                stage_round=stage_round,
                state_json=state,
                override_config=override,
                target_index=target_index,
            )
            if should_verify and trigger_kind is None:
                trigger_kind = "terminal"
            if trigger_kind:
                verification_candidate = self._best_historical_candidate(
                    state_json=state,
                    target_index=target_index,
                    min_reps=int(self.stage_result_requirements(stage_name, override)["replicates"]),
                )
                state["verification_candidate"] = verification_candidate
                state["verification_context"] = {
                    "source_stage_round": stage_round,
                    "trigger_stage_round": stage_round,
                    "candidate_stage_round": verification_candidate.get("stage_round"),
                    "candidate_suggestion_id": verification_candidate.get("suggestion_id"),
                    "kind": trigger_kind,
                }
                if trigger_kind == "checkpoint":
                    counts = dict(state.get("checkpoint_verify_count_by_target") or {})
                    counts[str(target_index)] = int(counts.get(str(target_index), 0)) + 1
                    state["checkpoint_verify_count_by_target"] = counts
                logger.info(
                    "strategy_verification_transition strategy=%s action=advance_stage target_index=%s trigger_round=%s candidate_round=%s candidate_suggestion_id=%s candidate_error_abs_ul=%s kind=%s",
                    self.name,
                    target_index,
                    stage_round,
                    verification_candidate.get("stage_round"),
                    verification_candidate.get("suggestion_id"),
                    verification_candidate["error_abs_ul"],
                    trigger_kind,
                )
                return StageTransition(action="advance_stage", stage_name="verification", stage_round=1, state_json=state)

            logger.info(
                "strategy_bayesian_transition strategy=%s action=next_round target_index=%s next_round=%s best_error_abs_ul=%s",
                self.name,
                target_index,
                stage_round + 1,
                best["error_abs_ul"],
            )
            return StageTransition(action="next_round", stage_name="bayesian_explore", stage_round=stage_round + 1, state_json=state)

        if stage_name != "verification":
            raise ValueError(f"Unsupported stage: {stage_name}")

        verification_best = self._best_candidate(
            suggestion_details,
            target_ul,
            target_index,
            min_reps=int(self.stage_result_requirements("verification", override)["replicates"]),
        )
        verification_best["verification_status"] = (
            "passed"
            if self._verification_passed(
                verification_best,
                override,
                target_index=target_index,
                target_ul=target_ul,
            )
            else "failed"
        )
        history.append(
            {
                "target_index": target_index,
                "target_volume_ul": target_ul,
                "stage_name": stage_name,
                "stage_round": stage_round,
                "best": verification_best,
                "verification_status": verification_best["verification_status"],
            }
        )
        state["history"] = history

        if verification_best["verification_status"] == "passed":
            vctx = state.get("verification_context") or {}
            kind = str(vctx.get("kind", "terminal"))
            resume = bool(override.get("verification.resume_bayesian_after_checkpoint_pass", False))
            if kind == "checkpoint" and resume:
                trigger = int(vctx.get("trigger_stage_round", stage_round))
                state["verification_candidate"] = None
                state["verification_context"] = None
                state["post_checkpoint_baseline_error"] = float(verification_best["error_abs_ul"])
                state["post_checkpoint_resume_bayesian_round"] = trigger + 1
                state["stop_reason"] = None
                logger.info(
                    "strategy_verification_checkpoint_pass_resume strategy=%s target_index=%s resume_round=%s error_abs_ul=%s",
                    self.name,
                    target_index,
                    trigger + 1,
                    verification_best.get("error_abs_ul"),
                )
                return StageTransition(
                    action="advance_stage",
                    stage_name="bayesian_explore",
                    stage_round=trigger + 1,
                    state_json=state,
                )
            return self._finalize_target_after_pass(
                campaign=campaign,
                state=state,
                target_index=target_index,
                verification_best=verification_best,
                override=override,
            )

        verification_context = state.get("verification_context") or {}
        source_stage_round = int(
            verification_context.get(
                "trigger_stage_round",
                verification_context.get("source_stage_round", 1),
            )
        )
        max_rounds = int(self._target_override(override, target_index, "bayesian.max_rounds", 5 if target_index == 0 else 3))
        allow_best_effort = bool(override.get("failure_policy.allow_best_effort_completion", False))
        logger.info(
            "strategy_verification_result strategy=%s target_index=%s status=failed source_round=%s max_rounds=%s allow_best_effort=%s error_abs_ul=%s cv_volume_pct=%s",
            self.name,
            target_index,
            source_stage_round,
            max_rounds,
            allow_best_effort,
            verification_best["error_abs_ul"],
            verification_best["cv_volume_pct"],
        )
        if source_stage_round < max_rounds:
            state["verification_candidate"] = None
            state["verification_context"] = None
            return StageTransition(action="advance_stage", stage_name="bayesian_explore", stage_round=source_stage_round + 1, state_json=state)

        if allow_best_effort:
            accepted = dict(state.get("accepted_candidates_by_target") or {})
            fallback = state.get("verification_candidate") or state.get("best_candidate") or verification_best
            accepted[str(target_index)] = fallback
            state["accepted_candidates_by_target"] = accepted
            state["best_candidate"] = fallback
            state["last_target_optimal_params"] = fallback["params"]
            if state.get("first_target_optimal_params") is None:
                state["first_target_optimal_params"] = fallback["params"]
            state["verification_candidate"] = None
            state["verification_context"] = None
            state["stop_reason"] = "verification_failed_best_effort"
            return self.finalize_target_or_campaign(
                campaign,
                state,
                next_target_stage=self._next_target_stage(
                    next_target_index=target_index + 1,
                    state_json=state,
                    override_config=override,
                ),
            )

        state["stop_reason"] = "verification_failed"
        return StageTransition(action="stop", state_json=state)
