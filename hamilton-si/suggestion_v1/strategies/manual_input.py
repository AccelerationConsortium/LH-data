from __future__ import annotations

from typing import Any, Dict, List

from .base import StageTransition, StrategyBase, best_summary, summarize_suggestion, target_volume_ul


class ManualInputStrategy(StrategyBase):
    """Strategy where suggestions are provided manually via an external API call.

    The strategy never auto-generates suggestions. Instead, an operator pushes
    parameter sets to the system through the manual-suggestions endpoint, the
    liquid handler submits raw results as usual, and the operator controls
    transitions between rounds, targets, and completion through the
    manual-progression endpoint.
    """

    name = "manual_input"
    label = "Manual Input"
    description = (
        "Operator provides suggestions manually for each round; the system waits "
        "until manual suggestions are posted before exposing them, and waits for "
        "operator input again to advance rounds, targets, or complete the campaign."
    )
    initial_stage_name = "manual"
    supported_stage_names = ("manual",)
    optimizer_stage_names = ()
    default_optimizer_key = None
    supports_multi_target = True

    DEFAULT_PROGRESSION = "next_round"
    SUPPORTED_PROGRESSIONS = ("next_round", "advance_target", "complete", "stop")

    def initial_state(self, objective_config: Dict[str, Any] | None = None) -> Dict[str, Any]:
        state = super().initial_state(objective_config)
        state["strategy_state"] = {
            "manual": {"completed_rounds": 0},
        }
        state["manual"] = {
            "next_progression": self.DEFAULT_PROGRESSION,
            "awaiting_suggestions": True,
        }
        return state

    def ensure_state(self, objective_config: Dict[str, Any], state_json: Dict[str, Any] | None) -> Dict[str, Any]:
        state = super().ensure_state(objective_config, state_json)
        manual_state = dict(state.get("manual") or {})
        manual_state.setdefault("next_progression", self.DEFAULT_PROGRESSION)
        manual_state.setdefault("awaiting_suggestions", True)
        state["manual"] = manual_state
        strategy_state = dict(state.get("strategy_state") or {})
        strategy_state.setdefault("manual", {"completed_rounds": 0})
        state["strategy_state"] = strategy_state
        return state

    def next_target_initial_stage(self, next_target_index: int) -> str:
        return "manual"

    def _objective_config_defaults(self) -> Dict[str, Any]:
        return super()._objective_config_defaults()

    def _override_config_hints(self) -> List[Dict[str, Any]]:
        hints = super()._override_config_hints()
        hints.append(
            self._config_hint(
                "manual.default_suggestor_type",
                "Manual suggestor label",
                "Suggestor type label attached to manually posted suggestions when one is not provided per-item.",
                kind="string",
                default="manual",
            )
        )
        return hints

    def _override_config_defaults(self) -> Dict[str, Any]:
        defaults = super()._override_config_defaults()
        defaults["manual.default_suggestor_type"] = "manual"
        return defaults

    def is_awaiting_manual_input(self, current_round_items: List[Dict[str, Any]] | None) -> bool:
        """True when the campaign has no suggestions queued for the current round."""

        return not current_round_items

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
        # The manual strategy never auto-generates suggestions. The operator
        # populates the round by calling the manual-suggestions endpoint which
        # inserts rows directly. Returning an empty list keeps the round empty
        # until input arrives.
        return []

    def _best_safe(self, *, campaign: Dict[str, Any], state: Dict[str, Any], suggestion_details: List[Dict[str, Any]]) -> Dict[str, Any] | None:
        target_ul = target_volume_ul(campaign["objective_config"], state)
        override = dict(campaign.get("override_config") or {})
        volume_weight = float(override.get("objective.volume_weight", 0.9))
        time_weight = float(override.get("objective.time_weight", 0.1))
        try:
            return best_summary(suggestion_details, target_ul, volume_weight=volume_weight, time_weight=time_weight)
        except ValueError:
            # No complete-with-volume suggestions; fall back to summarizing the
            # first complete item without volume so we still record history.
            for detail in suggestion_details:
                if detail.get("completion", {}).get("is_complete"):
                    return summarize_suggestion(detail, target_ul, volume_weight=volume_weight, time_weight=time_weight)
            return None

    def on_round_complete(
        self,
        *,
        campaign: Dict[str, Any],
        stage_name: str,
        stage_round: int,
        suggestion_details: List[Dict[str, Any]],
    ) -> StageTransition:
        state = self.ensure_state(campaign["objective_config"], campaign.get("state_json"))
        manual_state = dict(state.get("manual") or {})
        next_progression = str(manual_state.get("next_progression") or self.DEFAULT_PROGRESSION)
        stop_reason_override = manual_state.get("stop_reason")
        # Consume the queued action so the operator can set a new one for the next round.
        manual_state["next_progression"] = self.DEFAULT_PROGRESSION
        manual_state["awaiting_suggestions"] = True
        manual_state["last_completed_round"] = stage_round
        state["manual"] = manual_state

        strategy_state = dict(state.get("strategy_state") or {})
        stage_state = dict(strategy_state.get("manual") or {})
        stage_state["completed_rounds"] = stage_round
        strategy_state["manual"] = stage_state
        state["strategy_state"] = strategy_state

        best = self._best_safe(campaign=campaign, state=state, suggestion_details=suggestion_details)
        if best is not None:
            state["best_candidate"] = best
            history = list(state.get("history") or [])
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

        if next_progression == "complete":
            state["stop_reason"] = "manual_complete"
            return StageTransition(action="complete", state_json=state)
        if next_progression == "stop":
            state["stop_reason"] = str(stop_reason_override or "manual_stop")
            return StageTransition(action="stop", state_json=state)
        if next_progression == "advance_target":
            state["stop_reason"] = "manual_advance_target"
            return self.finalize_target_or_campaign(campaign, state, next_target_stage="manual")
        # default: next_round on the same manual stage
        return StageTransition(
            action="next_round",
            stage_name="manual",
            stage_round=stage_round + 1,
            state_json=state,
        )
