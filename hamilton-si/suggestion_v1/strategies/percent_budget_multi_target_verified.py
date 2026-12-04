from __future__ import annotations

import logging
from typing import Any, Dict, List

from .base import StageTransition
from .multi_target_bayesian_verified import MultiTargetBayesianVerifiedStrategy

logger = logging.getLogger(__name__)


class PercentBudgetMultiTargetVerifiedStrategy(MultiTargetBayesianVerifiedStrategy):
    """
    Multi-target Ax flow with a hard trial budget and percentage-driven phase sizes.

    Target 0 uses a multi-objective Ax client under an ``explore_cap`` trial budget (bootstrap +
    Bayesian). ``ax.sobol_trials`` is derived from ``budget.pct_sobol_within_explore`` times that
    cap. Later targets reuse frozen parameters except ``transfer.volume_dependent_params`` and
    run single-objective adaptive phases with per-target caps computed from the remaining budget.

    Verification follows the parent stagnation / eligibility rules, and also triggers when a
    phase's trial budget is exhausted (including the in-flight round via a pending delta).
    """

    name = "percent_budget_multi_target_verified"
    label = "Percent Budget Multi-Target Verified"
    description = (
        "Ax multi-target optimization with a total trial cap (default 96). "
        "Phase sizes are percentages of the cap (global explore on target 0, verification reserve, "
        "adaptive pool split across later targets). Sobol depth is a fraction of the explore cap."
    )

    def initial_state(self, objective_config: Dict[str, Any] | None = None) -> Dict[str, Any]:
        state = super().initial_state(objective_config)
        state["budget_plan"] = None
        state["budget"] = {
            "trials_total": 0,
            "explore_used": 0,
            "adapt_used": {},
            "verify_used": 0,
        }
        return state

    def _override_config_hints(self) -> List[Dict[str, Any]]:
        hints = super()._override_config_hints()
        hints.extend(
            [
                self._config_hint(
                    "budget.total_trials",
                    "Total trial budget",
                    "Hard cap on completed suggestions (each closed suggestion in a round counts once).",
                    kind="integer",
                    default=96,
                ),
                self._config_hint(
                    "budget.pct_global_explore",
                    "Global explore share",
                    "Fraction of total_trials for target 0 bootstrap + Bayesian exploration.",
                    kind="number",
                    default=0.42,
                ),
                self._config_hint(
                    "budget.pct_verify_total",
                    "Verification reserve share",
                    "Fraction of total_trials reserved for verification rounds (approximate lower bound).",
                    kind="number",
                    default=0.12,
                ),
                self._config_hint(
                    "budget.pct_sobol_within_explore",
                    "Sobol share within explore",
                    "Fraction of the explore trial cap used to set Ax Sobol trials (capped by explore_cap).",
                    kind="number",
                    default=0.38,
                ),
            ]
        )
        return hints

    def _override_config_defaults(self) -> Dict[str, Any]:
        defaults = super()._override_config_defaults()
        defaults.update(
            {
                "budget.total_trials": 96,
                "budget.pct_global_explore": 0.42,
                "budget.pct_verify_total": 0.12,
                "budget.pct_sobol_within_explore": 0.38,
            }
        )
        return defaults

    @staticmethod
    def _clamp_pct(value: float) -> float:
        return max(0.0, min(1.0, float(value)))

    def _ensure_budget_plan(
        self,
        state: Dict[str, Any],
        objective_config: Dict[str, Any],
        override_config: Dict[str, Any],
    ) -> Dict[str, Any]:
        if state.get("budget_plan"):
            return state["budget_plan"]
        total = max(int(override_config.get("budget.total_trials", 96)), 1)
        p_explore = self._clamp_pct(float(override_config.get("budget.pct_global_explore", 0.42)))
        p_verify = self._clamp_pct(float(override_config.get("budget.pct_verify_total", 0.12)))
        p_sobol_w = self._clamp_pct(float(override_config.get("budget.pct_sobol_within_explore", 0.38)))
        if p_explore + p_verify > 1.0:
            raise ValueError("budget.pct_global_explore + budget.pct_verify_total must be <= 1.0")
        targets = state.get("targets") or []
        n_targets = len(targets)
        if n_targets < 1:
            n_targets = 1
        verify_cap = max(1, int(total * p_verify))
        if n_targets == 1:
            explore_cap = max(1, total - verify_cap)
            adapt_pool = 0
            adapt_cap_by_target = {"0": 0}
        else:
            explore_cap = max(1, int(total * p_explore))
            adapt_pool = max(0, total - explore_cap - verify_cap)
            adapt_cap_by_target = {"0": 0}
            base = adapt_pool // max(n_targets - 1, 1)
            remainder = adapt_pool - base * (n_targets - 1)
            for idx in range(1, n_targets):
                adapt_cap_by_target[str(idx)] = base + (1 if (idx - 1) < remainder else 0)
        sobol_cap = max(1, min(int(explore_cap * p_sobol_w), explore_cap))
        plan = {
            "total": total,
            "explore_cap": explore_cap,
            "verify_cap": verify_cap,
            "adapt_pool": adapt_pool,
            "sobol_cap": sobol_cap,
            "adapt_cap_by_target": adapt_cap_by_target,
        }
        state["budget_plan"] = plan
        logger.info(
            "strategy_budget_plan strategy=%s total=%s explore_cap=%s verify_cap=%s adapt_pool=%s sobol_cap=%s adapt_cap_by_target=%s",
            self.name,
            total,
            explore_cap,
            verify_cap,
            adapt_pool,
            sobol_cap,
            adapt_cap_by_target,
        )
        return plan

    def _merge_budget_into_override(self, override_config: Dict[str, Any], state: Dict[str, Any]) -> Dict[str, Any]:
        plan = state.get("budget_plan") or {}
        merged = dict(override_config)
        if plan.get("sobol_cap") is not None:
            merged["ax.sobol_trials"] = int(plan["sobol_cap"])
        return merged

    def _increment_budget_counters(
        self,
        *,
        state: Dict[str, Any],
        stage_name: str,
        target_index: int,
        delta: int,
    ) -> None:
        budget = state.setdefault("budget", {})
        budget["trials_total"] = int(budget.get("trials_total", 0)) + delta
        if stage_name == "verification":
            budget["verify_used"] = int(budget.get("verify_used", 0)) + delta
            return
        if stage_name in {"bootstrap", "bayesian_explore"}:
            if target_index == 0:
                budget["explore_used"] = int(budget.get("explore_used", 0)) + delta
            adapt_used = dict(budget.get("adapt_used") or {})
            key = str(target_index)
            adapt_used[key] = int(adapt_used.get(key, 0)) + delta
            budget["adapt_used"] = adapt_used

    def _pending_round_delta(self, state_json: Dict[str, Any]) -> int:
        return int(state_json.get("_pending_round_delta") or 0)

    def _budget_should_force_verify(
        self,
        *,
        state_json: Dict[str, Any],
        override_config: Dict[str, Any],
        target_index: int,
        stage_round: int,
    ) -> bool:
        plan = state_json.get("budget_plan") or {}
        if not plan:
            return False
        min_rounds = int(
            self._target_override(
                override_config,
                target_index,
                "bayesian.min_rounds_before_verify",
                2 if target_index == 0 else 1,
            )
        )
        if stage_round < min_rounds:
            return False
        pending = self._pending_round_delta(state_json)
        budget = state_json.get("budget") or {}
        if target_index == 0:
            used = int(budget.get("explore_used", 0)) + pending
            return used >= int(plan.get("explore_cap", 10**9))
        cap = (plan.get("adapt_cap_by_target") or {}).get(str(target_index))
        if cap is None:
            return False
        used = int((budget.get("adapt_used") or {}).get(str(target_index), 0)) + pending
        return used >= int(cap)

    def _should_attempt_verification(
        self,
        *,
        best: Dict[str, Any],
        stage_round: int,
        state_json: Dict[str, Any],
        override_config: Dict[str, Any],
        target_index: int,
    ) -> bool:
        if super()._should_attempt_verification(
            best=best,
            stage_round=stage_round,
            state_json=state_json,
            override_config=override_config,
            target_index=target_index,
        ):
            return True
        return self._budget_should_force_verify(
            state_json=state_json,
            override_config=override_config,
            target_index=target_index,
            stage_round=stage_round,
        )

    def _should_bootstrap_target(self, *, target_index: int, state_json: Dict[str, Any], override_config: Dict[str, Any]) -> bool:
        if not super()._should_bootstrap_target(
            target_index=target_index, state_json=state_json, override_config=override_config
        ):
            return False
        if target_index != 0:
            return True
        plan = state_json.get("budget_plan") or {}
        if not plan:
            return True
        budget = state_json.get("budget") or {}
        pending = self._pending_round_delta(state_json)
        if int(budget.get("explore_used", 0)) + pending >= int(plan.get("explore_cap", 10**9)):
            return False
        return True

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
        self._ensure_budget_plan(state, objective_config, override_config)
        merged_override = self._merge_budget_into_override(override_config, state)
        plan = state["budget_plan"]
        trials_total = int(state.get("budget", {}).get("trials_total", 0))
        if trials_total >= int(plan["total"]):
            logger.warning(
                "strategy_budget_exhausted_generate strategy=%s trials_total=%s cap=%s",
                self.name,
                trials_total,
                plan["total"],
            )
            return []
        return super().generate_round(
            stage_name=stage_name,
            stage_round=stage_round,
            parameter_schema=parameter_schema,
            objective_config=objective_config,
            override_config=merged_override,
            state_json=state,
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
        state = self.ensure_state(campaign["objective_config"], campaign.get("state_json"))
        override = dict(campaign["override_config"])
        self._ensure_budget_plan(state, campaign["objective_config"], override)
        merged_override = self._merge_budget_into_override(override, state)
        target_index = self._target_index(state)
        state["_pending_round_delta"] = len(suggestion_details)

        campaign_merged = {**campaign, "state_json": state, "override_config": merged_override}
        transition = super().on_round_complete(
            campaign=campaign_merged,
            stage_name=stage_name,
            stage_round=stage_round,
            suggestion_details=suggestion_details,
        )
        out_state = transition.state_json or state
        out_state.pop("_pending_round_delta", None)
        self._increment_budget_counters(
            state=out_state,
            stage_name=stage_name,
            target_index=target_index,
            delta=len(suggestion_details),
        )
        cap = int((out_state.get("budget_plan") or {}).get("total", 10**9))
        if transition.action != "complete" and int(out_state.get("budget", {}).get("trials_total", 0)) >= cap:
            out_state["stop_reason"] = "budget_total_trials_exhausted"
            return StageTransition(action="stop", state_json=out_state)
        return StageTransition(
            action=transition.action,
            stage_name=transition.stage_name,
            stage_round=transition.stage_round,
            state_json=out_state,
        )
