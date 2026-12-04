from __future__ import annotations

import json
from typing import Any, Dict, List

from ..history import ensure_campaign_history
from .base import StageTransition, StrategyBase, summarize_suggestion, target_volume_ul


class BudgetedSobolBayesianVerificationStrategy(StrategyBase):
    name = "budgeted_sobol_bayesian_verification"
    label = "Budgeted Sobol Bayesian Verification"
    description = "Runs one Sobol batch, a fixed number of optimizer batches, then verifies the top four candidates twice each."
    initial_stage_name = "sobol"
    supported_stage_names = ("sobol", "bayesian", "verification")
    optimizer_stage_names = ("sobol", "bayesian")
    default_optimizer_key = "ax"
    supports_multi_target = False
    _ODD_ROWS = tuple("ACEGIKMO")
    _EVEN_ROWS = tuple("BDFHJLNP")

    def initial_state(self, objective_config: Dict[str, Any] | None = None) -> Dict[str, Any]:
        state = super().initial_state(objective_config)
        state["strategy_state"] = {
            "sobol": {"completed_rounds": 0},
            "bayesian": {"completed_rounds": 0},
            "verification": {"completed_rounds": 0},
        }
        state["verification_plan"] = []
        return state

    def next_target_initial_stage(self, next_target_index: int) -> str:
        return "sobol"

    def _budget_settings(self, override_config: Dict[str, Any]) -> Dict[str, int]:
        batch_size = int(override_config.get("budget.batch_size", 8))
        total_suggestions = int(override_config.get("budget.total_suggestions", 96))
        top_k = int(override_config.get("verification.top_k", 4))
        duplicates = int(override_config.get("verification.duplicates_per_candidate", 2))
        if batch_size <= 0:
            raise ValueError("budget.batch_size must be positive")
        if total_suggestions <= 0 or total_suggestions % batch_size != 0:
            raise ValueError("budget.total_suggestions must be a positive multiple of budget.batch_size")
        if top_k <= 0 or duplicates <= 0:
            raise ValueError("verification.top_k and verification.duplicates_per_candidate must be positive")
        if top_k * duplicates != batch_size:
            raise ValueError("verification.top_k * verification.duplicates_per_candidate must equal budget.batch_size")
        total_rounds = total_suggestions // batch_size
        if total_rounds < 2:
            raise ValueError("Strategy requires at least two rounds")
        return {
            "batch_size": batch_size,
            "total_suggestions": total_suggestions,
            "total_rounds": total_rounds,
            "bayesian_rounds": max(total_rounds - 2, 0),
            "verification_top_k": top_k,
            "verification_duplicates": duplicates,
        }

    def _optimizer_override_config(self, override_config: Dict[str, Any], *, batch_size: int) -> Dict[str, Any]:
        # Keep the Ax Sobol budget aligned with the first batch so only round one is Sobol.
        return {**override_config, "ax.sobol_trials": batch_size}

    def _quadrant_number(self, override_config: Dict[str, Any]) -> int:
        raw_value = override_config.get("budget.quadrant")
        if raw_value is None:
            raise ValueError("budget.quadrant is required for budgeted_sobol_bayesian_verification")
        if isinstance(raw_value, int):
            quadrant = raw_value
        else:
            normalized = str(raw_value).strip().lower().replace("_", "").replace(" ", "")
            if normalized.startswith("quadrant"):
                normalized = normalized[len("quadrant"):]
            if normalized.startswith("q"):
                normalized = normalized[1:]
            try:
                quadrant = int(normalized)
            except ValueError as exc:
                raise ValueError("budget.quadrant must be one of 1, 2, 3, 4, Q1, Q2, Q3, or Q4") from exc
        if quadrant not in {1, 2, 3, 4}:
            raise ValueError("budget.quadrant must be in the range 1-4")
        return quadrant

    def _plate_id(self, override_config: Dict[str, Any]) -> Any:
        if "budget.plate_id" not in override_config:
            raise ValueError("budget.plate_id is required for budgeted_sobol_bayesian_verification")
        return override_config["budget.plate_id"]

    def _quadrant_wells(self, quadrant: int) -> List[str]:
        rows = self._ODD_ROWS if quadrant in {1, 3} else self._EVEN_ROWS
        columns = range(1, 13) if quadrant in {1, 2} else range(13, 25)
        return [f"{row}{column}" for column in columns for row in rows]

    def _round_start_index(self, *, stage_name: str, stage_round: int, settings: Dict[str, int]) -> int:
        batch_size = settings["batch_size"]
        if stage_name == "sobol":
            return 0
        if stage_name == "bayesian":
            return batch_size + ((stage_round - 1) * batch_size)
        if stage_name == "verification":
            return batch_size * (1 + settings["bayesian_rounds"])
        raise ValueError(f"Unsupported stage: {stage_name}")

    def _attach_handling_metadata(
        self,
        *,
        suggestions: List[Dict[str, Any]],
        stage_name: str,
        stage_round: int,
        override_config: Dict[str, Any],
        settings: Dict[str, int],
    ) -> List[Dict[str, Any]]:
        quadrant = self._quadrant_number(override_config)
        plate_id = self._plate_id(override_config)
        wells = self._quadrant_wells(quadrant)
        start_index = self._round_start_index(stage_name=stage_name, stage_round=stage_round, settings=settings)
        end_index = start_index + len(suggestions)
        if end_index > len(wells):
            raise ValueError(f"Quadrant {quadrant} only has {len(wells)} available positions")
        enriched: List[Dict[str, Any]] = []
        for offset, suggestion in enumerate(suggestions):
            metadata_json = dict(suggestion.get("metadata_json") or {})
            metadata_json.update(
                {
                    "quadrant": quadrant,
                    "plate_id": plate_id,
                    "well": wells[start_index + offset],
                }
            )
            enriched.append({**suggestion, "metadata_json": metadata_json})
        return enriched

    def _weights(self, override_config: Dict[str, Any]) -> tuple[float, float]:
        volume_weight = float(override_config.get("objective.volume_weight", 0.9))
        time_weight = float(override_config.get("objective.time_weight", 0.1))
        return volume_weight, time_weight

    def _sort_key(self, summary: Dict[str, Any]) -> tuple[float, float, float, int]:
        return (
            float(summary.get("composite_score", float("inf"))),
            float(summary.get("error_abs_ul", float("inf"))),
            float(summary.get("mean_elapsed_s") if summary.get("mean_elapsed_s") is not None else float("inf")),
            int(summary.get("suggestion_id", 0)),
        )

    def _best_for_round(
        self,
        *,
        objective_config: Dict[str, Any],
        override_config: Dict[str, Any],
        state_json: Dict[str, Any],
        suggestion_details: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        current_target_ul = target_volume_ul(objective_config, state_json)
        volume_weight, time_weight = self._weights(override_config)
        complete = []
        for detail in suggestion_details:
            summary = summarize_suggestion(detail, current_target_ul, volume_weight=volume_weight, time_weight=time_weight)
            if summary["is_complete"] and summary["mean_volume_ul"] is not None:
                complete.append(summary)
        if not complete:
            raise ValueError("No completed suggestions available for ranking")
        return sorted(complete, key=self._sort_key)[0]

    def _params_key(self, params: Dict[str, Any]) -> str:
        return json.dumps(params, sort_keys=True)

    def _metric_values(self, suggestion_detail: Dict[str, Any], metric: str) -> List[float]:
        values: List[float] = []
        for item in suggestion_detail.get("analyzed_results", []):
            if item.get("metric") != metric or not item.get("accepted", True):
                continue
            if item.get("value") is None:
                continue
            values.append(float(item["value"]))
        return values

    def _select_verification_candidates(
        self,
        *,
        objective_config: Dict[str, Any],
        override_config: Dict[str, Any],
        state_json: Dict[str, Any],
        history,
        top_k: int,
    ) -> List[Dict[str, Any]]:
        current_target_index = int(state_json.get("current_target_index", 0))
        current_target_ul = target_volume_ul(objective_config, state_json)
        volume_weight, time_weight = self._weights(override_config)
        best_by_params: Dict[str, Dict[str, Any]] = {}
        for observation in ensure_campaign_history(history).completed().for_target(current_target_index):
            if observation.stage_name == "verification":
                continue
            summary = summarize_suggestion(
                observation.to_detail_dict(),
                current_target_ul,
                volume_weight=volume_weight,
                time_weight=time_weight,
            )
            if summary["mean_volume_ul"] is None:
                continue
            candidate = {
                **summary,
                "source_suggestion_id": observation.suggestion_id,
            }
            key = self._params_key(candidate["params"])
            current = best_by_params.get(key)
            if current is None or self._sort_key(candidate) < self._sort_key(current):
                best_by_params[key] = candidate
        ranked = sorted(best_by_params.values(), key=self._sort_key)
        if len(ranked) < top_k:
            raise ValueError(f"Verification requires at least {top_k} completed unique candidates")
        return ranked[:top_k]

    def _verification_best(
        self,
        *,
        objective_config: Dict[str, Any],
        override_config: Dict[str, Any],
        state_json: Dict[str, Any],
        suggestion_details: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        current_target_ul = target_volume_ul(objective_config, state_json)
        volume_weight, time_weight = self._weights(override_config)
        groups: Dict[str, Dict[str, Any]] = {}
        for detail in suggestion_details:
            fixed_context = dict(detail.get("fixed_context", {}))
            key = str(fixed_context.get("source_suggestion_id") or self._params_key(detail.get("params", {})))
            group = groups.setdefault(
                key,
                {
                    "params": dict(detail.get("params", {})),
                    "fixed_context": fixed_context,
                    "target_index": detail.get("target_index"),
                    "target_volume_ul": detail.get("target_volume_ul"),
                    "suggestion_ids": [],
                    "volume_values": [],
                    "elapsed_values": [],
                },
            )
            group["suggestion_ids"].append(detail["suggestion_id"])
            group["volume_values"].extend(self._metric_values(detail, "volume_ul"))
            group["elapsed_values"].extend(self._metric_values(detail, "elapsed_s"))
        summaries: List[Dict[str, Any]] = []
        for group in groups.values():
            if not group["volume_values"]:
                continue
            mean_volume = sum(group["volume_values"]) / len(group["volume_values"])
            mean_elapsed = (
                sum(group["elapsed_values"]) / len(group["elapsed_values"]) if group["elapsed_values"] else None
            )
            error_abs = abs(mean_volume - current_target_ul)
            composite_score = (volume_weight * error_abs) + (time_weight * (mean_elapsed or 0.0))
            summaries.append(
                {
                    "suggestion_id": group["suggestion_ids"][0],
                    "verification_suggestion_ids": list(group["suggestion_ids"]),
                    "source_suggestion_id": group["fixed_context"].get("source_suggestion_id"),
                    "params": group["params"],
                    "fixed_context": group["fixed_context"],
                    "target_volume_ul": group["target_volume_ul"],
                    "target_index": group["target_index"],
                    "mean_volume_ul": mean_volume,
                    "mean_elapsed_s": mean_elapsed,
                    "error_abs_ul": error_abs,
                    "composite_score": composite_score,
                    "is_complete": True,
                    "stage_name": "verification",
                    "stage_round": 1,
                }
            )
        if not summaries:
            raise ValueError("No completed verification suggestions available for ranking")
        return sorted(summaries, key=self._sort_key)[0]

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
        state_json = self.ensure_state(objective_config, state_json)
        settings = self._budget_settings(override_config)
        fixed_context = self.build_fixed_context(state_json)
        requirements = self.stage_result_requirements(stage_name, override_config)

        if stage_name in {"sobol", "bayesian"}:
            suggestions = self.generate_optimizer_suggestions(
                stage_name=stage_name,
                stage_round=stage_round,
                parameter_schema=parameter_schema,
                objective_config=objective_config,
                override_config=self._optimizer_override_config(override_config, batch_size=settings["batch_size"]),
                state_json=state_json,
                history=history,
                fixed_context=fixed_context,
                result_requirements=requirements,
                batch_size=settings["batch_size"],
                optimizer_config={
                    "target_volume_ul": state_json["current_target_volume_ul"],
                    "objective_mode": "multi",
                },
            )
            return self._attach_handling_metadata(
                suggestions=suggestions,
                stage_name=stage_name,
                stage_round=stage_round,
                override_config=override_config,
                settings=settings,
            )

        if stage_name == "verification":
            plan = self._select_verification_candidates(
                objective_config=objective_config,
                override_config=override_config,
                state_json=state_json,
                history=history,
                top_k=settings["verification_top_k"],
            )
            state_json["verification_plan"] = plan
            suggestions: List[Dict[str, Any]] = []
            for rank, candidate in enumerate(plan, start=1):
                for repeat_index in range(1, settings["verification_duplicates"] + 1):
                    suggestions.append(
                        {
                            "params": dict(candidate["params"]),
                            "fixed_context": self.build_fixed_context(
                                state_json,
                                {
                                    "source_suggestion_id": candidate["source_suggestion_id"],
                                    "verification_rank": rank,
                                    "verification_repeat": repeat_index,
                                },
                            ),
                            "suggestor_type": "top_candidate_duplicate",
                            "result_requirements": requirements,
                        }
                    )
            return self._attach_handling_metadata(
                suggestions=suggestions,
                stage_name=stage_name,
                stage_round=stage_round,
                override_config=override_config,
                settings=settings,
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
        settings = self._budget_settings(campaign["override_config"])
        strategy_state = dict(state.get("strategy_state", {}))
        history = list(state.get("history", []))

        if stage_name == "verification":
            best = self._verification_best(
                objective_config=campaign["objective_config"],
                override_config=campaign["override_config"],
                state_json=state,
                suggestion_details=suggestion_details,
            )
        else:
            best = self._best_for_round(
                objective_config=campaign["objective_config"],
                override_config=campaign["override_config"],
                state_json=state,
                suggestion_details=suggestion_details,
            )

        state["best_candidate"] = best
        history.append(
            {
                "target_index": state["current_target_index"],
                "target_volume_ul": state["current_target_volume_ul"],
                "stage_name": stage_name,
                "stage_round": stage_round,
                "best": best,
            }
        )
        state["history"] = history

        stage_state = dict(strategy_state.get(stage_name, {}))
        stage_state["completed_rounds"] = stage_round
        strategy_state[stage_name] = stage_state
        state["strategy_state"] = strategy_state

        if stage_name == "sobol":
            if settings["bayesian_rounds"] <= 0:
                return StageTransition(action="advance_stage", stage_name="verification", stage_round=1, state_json=state)
            return StageTransition(action="advance_stage", stage_name="bayesian", stage_round=1, state_json=state)

        if stage_name == "bayesian":
            if stage_round >= settings["bayesian_rounds"]:
                return StageTransition(action="advance_stage", stage_name="verification", stage_round=1, state_json=state)
            return StageTransition(action="next_round", stage_name="bayesian", stage_round=stage_round + 1, state_json=state)

        state["stop_reason"] = "verification_complete"
        return self.finalize_target_or_campaign(campaign, state, next_target_stage=self.next_target_initial_stage(state["current_target_index"] + 1))
