from __future__ import annotations

import logging
from typing import Any, Dict, List

from ..history import ensure_campaign_history, history_from_suggestion_details
from .base import StageTransition
from .calibration_modular_v2_like import CalibrationModularV2LikeStrategy

logger = logging.getLogger(__name__)

CONFIRM_SUGGESTOR_TYPE = "bayesian_confirm"


class CalibrationConditionalVerifyStrategy(CalibrationModularV2LikeStrategy):
    """Screening + two-point calibration + Bayesian with conditional verification.

    Behaves like ``calibration_modular_v2_like`` for screening and calibration,
    but during the Bayesian stage each trial is measured exactly once. A second
    (confirmation) measurement of the same parameters is taken only when the
    first reading is within ``conditional.confirm_tolerance_pct`` of the target
    volume. Trials whose first reading misses stay at a single measurement, so
    the fixed measurement budget (``budget.total_measurements``) is spent
    exploring rather than re-measuring poor candidates.

    There is no separate finalize stage: verification happens inline in the
    Bayesian stage via the conditional confirmation.
    """

    name = "calibration_conditional_verify"
    label = "Calibration Conditional Verify"
    description = (
        "Screening + two-point calibration, then Bayesian where a second measurement "
        "is taken only when the first reading is within tolerance of the target."
    )
    initial_stage_name = "screening"
    supported_stage_names = ("screening", "calibration", "bayesian")
    optimizer_stage_names = ("bayesian",)
    default_optimizer_key = "ax"
    supports_multi_target = False

    DEFAULT_TOTAL_MEASUREMENTS = 60
    DEFAULT_CONFIRM_TOLERANCE_PCT = 3.0

    def initial_state(self, objective_config: Dict[str, Any] | None = None) -> Dict[str, Any]:
        state = super().initial_state(objective_config)
        state.update(
            {
                "bayesian_measurements_used": 0,
                "bayesian_counted_suggestion_ids": [],
            }
        )
        return state

    def stage_result_requirements(self, stage_name: str, override_config: Dict[str, Any]) -> Dict[str, Any]:
        # Every stage in this strategy measures each suggestion once; the
        # conditional confirmation is a separate appended suggestion rather
        # than a second replicate of the same one.
        metrics = override_config.get(f"{stage_name}.required_metrics", ["volume_ul", "elapsed_s"])
        return {
            "replicates": 1,
            "required_metrics": metrics,
            "completion_policy": "all_required_metrics_present",
        }

    def _confirm_tolerance_pct(self, override_config: Dict[str, Any]) -> float:
        return float(override_config.get("conditional.confirm_tolerance_pct", self.DEFAULT_CONFIRM_TOLERANCE_PCT))

    def _total_measurement_budget(self, override_config: Dict[str, Any]) -> int:
        return int(override_config.get("budget.total_measurements", self.DEFAULT_TOTAL_MEASUREMENTS))

    def _bayesian_measurement_budget(self, override_config: Dict[str, Any]) -> int:
        total = self._total_measurement_budget(override_config)
        screening = int(override_config.get("screening.round_size", 4))
        calibration = 2  # two-point calibration probe pair
        return max(1, total - screening - calibration)

    @staticmethod
    def _is_confirmation(detail: Dict[str, Any]) -> bool:
        fixed_context = detail.get("fixed_context") or {}
        return detail.get("suggestor_type") == CONFIRM_SUGGESTOR_TYPE or bool(fixed_context.get("is_confirmation"))

    def _merge_round_details(self, suggestion_details: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Merge confirmation measurements into their primary suggestion.

        Returns one synthetic detail per primary trial, with analyzed_results
        concatenated across the primary and any confirmation suggestions so the
        candidate evaluation sees them as a single multi-replicate trial.
        """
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

    def _collapse_confirmations(self, history) -> "Any":
        """Fold confirmation observations into their primaries for the optimizer.

        Without this the optimizer would see two trials with identical
        parameters (primary + confirmation); collapsing yields a single trial
        whose volume is the mean across both measurements.
        """
        details = ensure_campaign_history(history).to_detail_dicts()
        index: Dict[Any, Dict[str, Any]] = {}
        ordered: List[Dict[str, Any]] = []
        for detail in details:
            if self._is_confirmation(detail):
                primary_id = (detail.get("fixed_context") or {}).get("primary_suggestion_id")
                primary = index.get(primary_id)
                if primary is not None:
                    primary["analyzed_results"] = list(primary.get("analyzed_results") or []) + list(
                        detail.get("analyzed_results") or []
                    )
                continue
            cloned = dict(detail)
            cloned["analyzed_results"] = list(detail.get("analyzed_results") or [])
            index[detail["suggestion_id"]] = cloned
            ordered.append(cloned)
        return history_from_suggestion_details(ordered)

    def _account_measurements(self, state: Dict[str, Any], suggestion_details: List[Dict[str, Any]]) -> None:
        counted = set(state.get("bayesian_counted_suggestion_ids") or [])
        used = int(state.get("bayesian_measurements_used", 0))
        for detail in suggestion_details:
            sid = detail.get("suggestion_id")
            if sid is None or sid in counted:
                continue
            counted.add(sid)
            used += 1
        state["bayesian_counted_suggestion_ids"] = list(counted)
        state["bayesian_measurements_used"] = used

    def _make_confirmation_spec(
        self,
        primary: Dict[str, Any],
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
            "result_requirements": self.stage_result_requirements("bayesian", override_config),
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
        history: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        if stage_name == "bayesian":
            history = self._collapse_confirmations(history)
        return super().generate_round(
            stage_name=stage_name,
            stage_round=stage_round,
            parameter_schema=parameter_schema,
            objective_config=objective_config,
            override_config=override_config,
            state_json=state_json,
            history=history,
        )

    def on_round_complete(
        self,
        *,
        campaign: Dict[str, Any],
        stage_name: str,
        stage_round: int,
        suggestion_details: List[Dict[str, Any]],
    ) -> StageTransition:
        if stage_name != "bayesian":
            return super().on_round_complete(
                campaign=campaign,
                stage_name=stage_name,
                stage_round=stage_round,
                suggestion_details=suggestion_details,
            )

        state = self.ensure_state(campaign["objective_config"], campaign.get("state_json"))
        target_idx = self._current_target_index(state)
        target_ul = float(state["current_target_volume_ul"])
        override = campaign["override_config"]
        history = list(state.get("history", []))

        self._account_measurements(state, suggestion_details)
        used = int(state.get("bayesian_measurements_used", 0))
        budget = self._bayesian_measurement_budget(override)

        merged = self._merge_round_details(suggestion_details)
        best = self._best_candidate(merged, target_ul, override, min_reps=1)
        has_confirmation = any(self._is_confirmation(detail) for detail in suggestion_details)

        # Conditional verification: if the primary reading is within tolerance
        # and budget remains, append a single confirmation measurement and keep
        # the round open instead of advancing.
        if not has_confirmation:
            confirm_tolerance = self._confirm_tolerance_pct(override)
            first_deviation_pct = best.get("absolute_deviation_pct")
            within_tolerance = first_deviation_pct is not None and first_deviation_pct <= confirm_tolerance
            budget_allows_confirmation = (used + 1) <= budget
            if within_tolerance and budget_allows_confirmation:
                primary = next(detail for detail in suggestion_details if not self._is_confirmation(detail))
                confirmation = self._make_confirmation_spec(primary, override)
                logger.info(
                    "strategy_conditional_confirm strategy=%s stage_round=%s deviation_pct=%.3f tolerance_pct=%.3f used=%s budget=%s",
                    self.name,
                    stage_round,
                    first_deviation_pct,
                    confirm_tolerance,
                    used,
                    budget,
                )
                return StageTransition(
                    action="extend_round",
                    stage_name="bayesian",
                    stage_round=stage_round,
                    state_json=state,
                    suggestions=[confirmation],
                )

        successful = self._successful_candidates(merged, target_ul, override)
        state["best_candidate"] = best
        history.append(
            {
                "target_index": target_idx,
                "stage_name": stage_name,
                "stage_round": stage_round,
                "best": best,
                "successful_count": len(successful),
                "confirmed": has_confirmation,
            }
        )
        state["history"] = history

        max_rounds = self._bayesian_max_rounds(override, target_idx)
        meets_criteria = self._bayesian_can_complete_target(
            override_config=override,
            target_idx=target_idx,
            stage_round=stage_round,
            successful_count=len(successful),
            best=best,
        )
        budget_exhausted = used >= budget
        logger.info(
            "strategy_conditional_result strategy=%s stage_round=%s confirmed=%s successful_count=%s used=%s budget=%s "
            "meets_criteria=%s budget_exhausted=%s error_abs_ul=%s",
            self.name,
            stage_round,
            has_confirmation,
            len(successful),
            used,
            budget,
            meets_criteria,
            budget_exhausted,
            best.get("error_abs_ul"),
        )
        if meets_criteria or budget_exhausted or stage_round >= max_rounds:
            state["last_target_optimal_params"] = best["params"]
            if target_idx == 0 and state.get("first_target_optimal_params") is None:
                state["first_target_optimal_params"] = best["params"]
            return self.finalize_target_or_campaign(campaign, state, next_target_stage="calibration")
        return StageTransition(action="next_round", stage_name="bayesian", stage_round=stage_round + 1, state_json=state)
