from __future__ import annotations

import logging
import math
from typing import Any, Dict, List, Tuple

from .analysis import run_analysis
from .analysis import list_analysis_method_descriptors
from .completion import is_suggestion_complete, round_completion
from .history import CampaignHistory, history_from_suggestion_details
from .models import RawResultCreate
from .registries import DEFAULT_OPTIMIZER_REGISTRY, DEFAULT_STRATEGY_REGISTRY
from .repository import SuggestionRepository
from .strategies.base import normalize_targets, summarize_suggestion
from .trough.protocol import (
    build_trough_execution_context,
    export_liquid_trough_rows,
    export_trough_recipe_rows,
    render_trough_csv,
    trough_execution_enabled,
)
from .validation import validate_params

logger = logging.getLogger(__name__)


class SuggestionService:
    def __init__(
        self,
        repository: SuggestionRepository | None = None,
        *,
        strategy_registry=None,
        optimizer_registry=None,
    ):
        self.repository = repository or SuggestionRepository()
        self.optimizer_registry = optimizer_registry or DEFAULT_OPTIMIZER_REGISTRY
        self.strategy_registry = strategy_registry or DEFAULT_STRATEGY_REGISTRY

    def _get_strategy(self, strategy_name: str):
        return self.strategy_registry.get(strategy_name)

    def _campaign_history(self, campaign_id: int) -> CampaignHistory:
        history_rows = self.repository.list_campaign_suggestions(campaign_id, status=None, stage_name=None, stage_round=None)
        details = [self.get_suggestion_detail(item["suggestion_id"]) for item in history_rows]
        return history_from_suggestion_details(details)

    def _stage_sort_order(self, strategy, stage_name: str | None) -> int:
        supported = tuple(getattr(strategy, "supported_stage_names", ()) or ())
        try:
            return supported.index(stage_name)
        except ValueError:
            return len(supported)

    def _manual_input_campaign(self, campaign: Dict[str, Any]) -> bool:
        return campaign.get("strategy_name") == "manual_input"

    def _sync_state_target_from_suggestion(
        self,
        state: Dict[str, Any],
        suggestion: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Align campaign pointer with the suggestion the operator queued."""

        state = dict(state)
        fixed_context = dict(suggestion.get("fixed_context") or {})
        target_index = suggestion.get("target_index")
        if target_index is None:
            target_index = fixed_context.get("target_index")
        target_volume_ul = suggestion.get("target_volume_ul")
        if target_volume_ul is None:
            target_volume_ul = fixed_context.get("target_volume_ul")
        if target_index is not None:
            state["current_target_index"] = int(target_index)
        if target_volume_ul is not None:
            state["current_target_volume_ul"] = float(target_volume_ul)
        return state

    def _persist_state_target_from_suggestions(
        self,
        campaign: Dict[str, Any],
        state: Dict[str, Any],
        suggestions: List[Dict[str, Any]],
    ) -> tuple[Dict[str, Any], Dict[str, Any]]:
        if not suggestions or not self._manual_input_campaign(campaign):
            return campaign, state
        updated_state = self._sync_state_target_from_suggestion(state, suggestions[0])
        if updated_state == state:
            return campaign, state
        self.repository.update_campaign_progress(
            campaign["campaign_id"],
            state_json=updated_state,
        )
        return self.repository.get_campaign(campaign["campaign_id"]), updated_state

    def _latest_available_round(
        self,
        campaign: Dict[str, Any],
        state: Dict[str, Any],
    ) -> tuple[str, int, List[Dict[str, Any]]] | None:
        strategy = self._get_strategy(campaign["strategy_name"])
        current_target_index = state.get("current_target_index")
        rows = self.repository.list_campaign_suggestions(
            campaign["campaign_id"],
            status="available",
            target_index=None if self._manual_input_campaign(campaign) else current_target_index,
        )
        if not rows:
            return None
        ranked = sorted(
            rows,
            key=lambda item: (
                self._stage_sort_order(strategy, item.get("stage_name")),
                int(item.get("stage_round") or 0),
                int(item.get("suggestion_id") or 0),
            ),
        )
        latest = ranked[-1]
        latest_stage = str(latest["stage_name"])
        latest_round = int(latest["stage_round"])
        bucket = [
            item for item in ranked
            if item.get("stage_name") == latest_stage and int(item.get("stage_round") or 0) == latest_round
        ]
        return latest_stage, latest_round, bucket

    def _heal_campaign_pointer_to_available_round(
        self,
        campaign: Dict[str, Any],
        state: Dict[str, Any],
    ) -> tuple[Dict[str, Any], List[Dict[str, Any]]]:
        target_filter = None if self._manual_input_campaign(campaign) else state["current_target_index"]
        current_items = self.repository.get_round_suggestions(
            campaign["campaign_id"],
            campaign["current_stage_name"],
            campaign["current_stage_round"],
            target_index=target_filter,
        )
        available = [item for item in current_items if item["status"] == "available"]
        if available:
            campaign, _state = self._persist_state_target_from_suggestions(campaign, state, available)
            return campaign, available

        latest_available = self._latest_available_round(campaign, state)
        if not latest_available:
            return campaign, []

        stage_name, stage_round, bucket = latest_available
        if stage_name == campaign["current_stage_name"] and stage_round == campaign["current_stage_round"]:
            campaign, _state = self._persist_state_target_from_suggestions(campaign, state, bucket)
            return campaign, bucket

        logger.warning(
            "service_heal_campaign_pointer campaign_id=%s from_stage=%s from_round=%s to_stage=%s to_round=%s available_count=%s",
            campaign["campaign_id"],
            campaign.get("current_stage_name"),
            campaign.get("current_stage_round"),
            stage_name,
            stage_round,
            len(bucket),
        )
        synced_state = state
        if bucket:
            synced_state = self._sync_state_target_from_suggestion(state, bucket[0])
        self.repository.update_campaign_progress(
            campaign["campaign_id"],
            current_stage_name=stage_name,
            current_stage_round=stage_round,
            state_json=synced_state,
        )
        healed = self.repository.get_campaign(campaign["campaign_id"])
        return healed, bucket

    def _campaign_targets(self, campaign: Dict[str, Any], state: Dict[str, Any]) -> List[Dict[str, Any]]:
        return list(state.get("targets") or normalize_targets(campaign["objective_config"]))

    def _current_round_items(self, campaign: Dict[str, Any], state: Dict[str, Any]) -> List[Dict[str, Any]]:
        if not campaign.get("current_stage_name"):
            return []
        return self.repository.list_campaign_suggestions(
            campaign["campaign_id"],
            stage_name=campaign.get("current_stage_name"),
            stage_round=campaign.get("current_stage_round"),
            status=None,
            target_index=state.get("current_target_index"),
        )

    def _next_action(self, campaign: Dict[str, Any], items: List[Dict[str, Any]]) -> str:
        complete_count = sum(1 for item in items if item["status"] == "closed")
        if campaign["status"] == "paused":
            return "paused"
        if campaign["status"] == "active" and items and complete_count < len(items):
            return "wait_for_results"
        if campaign["status"] == "active":
            if campaign.get("strategy_name") == "manual_input" and not items:
                return "wait_for_manual_input"
            return "generate_or_return_suggestions"
        if campaign["status"] == "completed":
            return "campaign_complete"
        return campaign["status"]

    def _optimizer_snapshot(self, campaign: Dict[str, Any], state: Dict[str, Any], history: CampaignHistory) -> Tuple[str | None, Dict[str, Any] | None]:
        strategy = self._get_strategy(campaign["strategy_name"])
        current_optimizer_key = None
        current_optimizer_status = None
        if campaign.get("current_stage_name"):
            current_optimizer_key = strategy.resolve_optimizer_key(
                stage_name=campaign["current_stage_name"],
                stage_round=campaign["current_stage_round"],
                objective_config=campaign["objective_config"],
                override_config=campaign["override_config"],
                state_json=state,
                history=history,
            )
            if current_optimizer_key:
                slot_key = strategy.resolve_optimizer_state_slot(
                    optimizer_key=current_optimizer_key,
                    stage_name=campaign["current_stage_name"],
                    stage_round=campaign["current_stage_round"],
                    objective_config=campaign["objective_config"],
                    override_config=campaign["override_config"],
                    state_json=state,
                    history=history,
                )
                slot = ((state.get("optimizers") or {}).get(slot_key) or {})
                current_optimizer_status = slot.get("progress")
        return current_optimizer_key, current_optimizer_status

    def _campaign_state_payload(self, campaign: Dict[str, Any]) -> Dict[str, Any]:
        strategy = self._get_strategy(campaign["strategy_name"])
        state = strategy.ensure_state(campaign["objective_config"], campaign.get("state_json"))
        items = self._current_round_items(campaign, state)
        complete_count = sum(1 for item in items if item["status"] == "closed")
        history = self._campaign_history(campaign["campaign_id"])
        current_optimizer_key, current_optimizer_status = self._optimizer_snapshot(campaign, state, history)
        return {
            "campaign_id": campaign["campaign_id"],
            "status": campaign["status"],
            "strategy_name": campaign["strategy_name"],
            "current_stage_name": campaign["current_stage_name"],
            "current_stage_round": campaign["current_stage_round"],
            "current_target_index": state.get("current_target_index"),
            "current_target_volume_ul": state.get("current_target_volume_ul"),
            "strategy_status": state.get("strategy_state"),
            "optimizer_key": current_optimizer_key,
            "optimizer_status": current_optimizer_status,
            "freeze_plan": state.get("freeze_plan"),
            "verification_candidate": state.get("verification_candidate"),
            "stop_reason": state.get("stop_reason"),
            "round_completion": round_completion(suggestions_total=len(items), suggestions_complete=complete_count),
            "next_action": self._next_action(campaign, items),
            "targets": self._campaign_targets(campaign, state),
            "best_candidate": state.get("best_candidate"),
            "best_candidates_by_target": state.get("best_candidates_by_target"),
            "accepted_candidates_by_target": state.get("accepted_candidates_by_target"),
            "optimizers": state.get("optimizers"),
            "bo_mcp": ((campaign.get("metadata_json") or {}).get("bo_mcp")),
            "updated_at": campaign.get("updated_at"),
        }

    def _target_volume_for_suggestion(self, suggestion_detail: Dict[str, Any], campaign: Dict[str, Any], state: Dict[str, Any]) -> float:
        if suggestion_detail.get("target_volume_ul") is not None:
            return float(suggestion_detail["target_volume_ul"])
        fixed_context = dict(suggestion_detail.get("fixed_context") or {})
        if fixed_context.get("target_volume_ul") is not None:
            return float(fixed_context["target_volume_ul"])
        target_index = suggestion_detail.get("target_index")
        targets = self._campaign_targets(campaign, state)
        if target_index is not None and 0 <= int(target_index) < len(targets):
            return float(targets[int(target_index)]["target_volume_ul"])
        return float(state.get("current_target_volume_ul") or targets[0]["target_volume_ul"])

    def _suggestion_metrics_summary(self, suggestion_detail: Dict[str, Any], *, target_ul: float) -> Dict[str, Any]:
        summary = dict(summarize_suggestion(suggestion_detail, target_ul))
        if summary.get("mean_volume_ul") is None or not math.isfinite(float(summary["error_abs_ul"])):
            summary["error_abs_ul"] = None
        if summary.get("composite_score") is not None and not math.isfinite(float(summary["composite_score"])):
            summary["composite_score"] = None
        replicate_indexes = {
            int(item["replicate_index"])
            for item in suggestion_detail.get("analyzed_results", [])
            if item.get("accepted", True) and item.get("replicate_index") is not None
        }
        verification_status = (
            suggestion_detail.get("verification_status")
            or (suggestion_detail.get("metadata_json") or {}).get("verification_status")
            or (suggestion_detail.get("fixed_context") or {}).get("verification_status")
        )
        return {
            "campaign_id": suggestion_detail["campaign_id"],
            "suggestion_id": suggestion_detail["suggestion_id"],
            "stage_name": suggestion_detail["stage_name"],
            "stage_round": suggestion_detail["stage_round"],
            "target_index": suggestion_detail.get("target_index"),
            "target_volume_ul": suggestion_detail.get("target_volume_ul"),
            "status": suggestion_detail["status"],
            "params": suggestion_detail["params"],
            "fixed_context": suggestion_detail.get("fixed_context", {}),
            "metadata_json": suggestion_detail.get("metadata_json", {}),
            "suggestor_type": suggestion_detail["suggestor_type"],
            "result_requirements": suggestion_detail["result_requirements"],
            "created_at": suggestion_detail["created_at"],
            "closed_at": suggestion_detail.get("closed_at"),
            "is_complete": suggestion_detail["completion"]["is_complete"],
            "raw_result_count": len(suggestion_detail.get("raw_results", [])),
            "replicate_count": len(replicate_indexes),
            "mean_volume_ul": summary.get("mean_volume_ul"),
            "mean_elapsed_s": summary.get("mean_elapsed_s"),
            "error_abs_ul": summary.get("error_abs_ul"),
            "composite_score": summary.get("composite_score"),
            "verification_status": verification_status,
        }

    def _campaign_suggestion_details(self, campaign_id: int) -> List[Dict[str, Any]]:
        rows = self.repository.list_campaign_suggestions(campaign_id, stage_name=None, stage_round=None, status=None)
        return [self.get_suggestion_detail(item["suggestion_id"]) for item in rows]

    def _best_results_item(self, items: List[Dict[str, Any]]) -> Dict[str, Any] | None:
        eligible = [item for item in items if item["is_complete"] and item.get("mean_volume_ul") is not None]
        if not eligible:
            return None
        return sorted(
            eligible,
            key=lambda item: (
                item.get("verification_status") != "passed",
                item["error_abs_ul"] if item["error_abs_ul"] is not None else float("inf"),
                item["composite_score"] if item["composite_score"] is not None else float("inf"),
                item["mean_elapsed_s"] if item["mean_elapsed_s"] is not None else float("inf"),
                item["suggestion_id"],
            ),
        )[0]

    def _campaign_suggestion_summary(self, campaign: Dict[str, Any], state: Dict[str, Any], row: Dict[str, Any]) -> Dict[str, Any]:
        raw_results = list(row.get("raw_results") or [])
        analyzed_results = list(row.get("analyzed_results") or [])
        completion = is_suggestion_complete(
            requirements=row["result_requirements"],
            analyzed_results=analyzed_results,
        )
        detail = {
            **row,
            "raw_results": raw_results,
            "analyzed_results": analyzed_results,
            "completion": {
                "is_complete": completion,
                "required_metrics_satisfied": completion,
                "raw_result_count": len(raw_results),
            },
        }
        target_ul = self._target_volume_for_suggestion(detail, campaign, state)
        summary = self._suggestion_metrics_summary(detail, target_ul=target_ul)
        return {
            **summary,
            "completion": detail["completion"],
        }

    def _device_deck_status(self, serial_number: str | None) -> Dict[str, Any] | None:
        loader = getattr(self.repository, "get_device_deck_status", None)
        if loader is None:
            return None
        return loader(serial_number)

    def list_devices(
        self,
        *,
        device_type: str | None = None,
        include_active_campaign_summary: bool = False,
        include_deck_status: bool = False,
    ) -> Dict[str, Any]:
        items = self.repository.list_devices(device_type=device_type)
        if not include_active_campaign_summary and not include_deck_status:
            return {"items": items}
        active_by_device = {}
        if include_active_campaign_summary:
            active_by_device = {
                item["device_id"]: item
                for item in self.repository.list_campaigns(status="active")
            }
        enriched = []
        for item in items:
            active = active_by_device.get(item["device_id"])
            active_summary = None
            if active:
                state = self._get_strategy(active["strategy_name"]).ensure_state(active["objective_config"], active.get("state_json"))
                active_summary = {
                    "campaign_id": active["campaign_id"],
                    "name": active["name"],
                    "strategy_name": active["strategy_name"],
                    "status": active["status"],
                    "current_stage_name": active["current_stage_name"],
                    "current_stage_round": active["current_stage_round"],
                    "current_target_index": state.get("current_target_index"),
                    "current_target_volume_ul": state.get("current_target_volume_ul"),
                    "started_at": active.get("started_at"),
                    "updated_at": active["updated_at"],
                }
            deck_status = self._device_deck_status(item.get("serial_number")) if include_deck_status else None
            enriched.append({**item, "active_campaign": active_summary, "deck_status": deck_status})
        return {"items": enriched}

    def get_device(
        self,
        device_id: int,
        *,
        include_active_campaign_summary: bool = False,
        include_deck_status: bool = False,
    ) -> Dict[str, Any]:
        item = self.repository.get_device(device_id)
        if not include_active_campaign_summary and not include_deck_status:
            return item
        active = self.repository.get_active_campaign_for_device(device_id) if include_active_campaign_summary else None
        active_summary = None
        if active:
            state = self._get_strategy(active["strategy_name"]).ensure_state(active["objective_config"], active.get("state_json"))
            active_summary = {
                "campaign_id": active["campaign_id"],
                "name": active["name"],
                "strategy_name": active["strategy_name"],
                "status": active["status"],
                "current_stage_name": active["current_stage_name"],
                "current_stage_round": active["current_stage_round"],
                "current_target_index": state.get("current_target_index"),
                "current_target_volume_ul": state.get("current_target_volume_ul"),
                "started_at": active.get("started_at"),
                "updated_at": active["updated_at"],
            }
        deck_status = self._device_deck_status(item.get("serial_number")) if include_deck_status else None
        return {**item, "active_campaign": active_summary, "deck_status": deck_status}

    def create_device(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self.repository.create_device(payload)

    def update_device(self, device_id: int, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self.repository.update_device(device_id, payload)

    def list_device_logs(self, device_id: int, *, log_level: str | None = None, limit: int = 200) -> Dict[str, Any]:
        self.repository.get_device(device_id)
        return {"items": self.repository.list_device_logs(device_id=device_id, log_level=log_level, limit=limit)}

    def create_device_log(self, device_id: int, payload: Dict[str, Any]) -> Dict[str, Any]:
        self.repository.get_device(device_id)
        return self.repository.create_device_log({**payload, "device_id": device_id})

    def list_liquids(self) -> Dict[str, Any]:
        return {"items": self.repository.list_liquids()}

    def get_liquid(self, liquid_id: int) -> Dict[str, Any]:
        return self.repository.get_liquid(liquid_id)

    def create_liquid(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self.repository.create_liquid(payload)

    def update_liquid(self, liquid_id: int, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self.repository.update_liquid(liquid_id, payload)

    def list_analysis_profiles(
        self,
        *,
        device_id: int | None = None,
        liquid_id: int | None = None,
        input_metric: str | None = None,
        output_metric: str | None = None,
        method_name: str | None = None,
        is_active: bool | None = None,
    ) -> Dict[str, Any]:
        return {
            "items": self.repository.list_analysis_profiles(
                device_id=device_id,
                liquid_id=liquid_id,
                input_metric=input_metric,
                output_metric=output_metric,
                method_name=method_name,
                is_active=is_active,
            )
        }

    def get_analysis_profile(self, analysis_profile_id: int) -> Dict[str, Any]:
        return self.repository.get_analysis_profile(analysis_profile_id)

    def create_analysis_profile(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        if payload.get("device_id") is not None:
            self.repository.get_device(payload["device_id"])
        if payload.get("liquid_id") is not None:
            self.repository.get_liquid(payload["liquid_id"])
        return self.repository.create_analysis_profile(payload)

    def update_analysis_profile(self, analysis_profile_id: int, payload: Dict[str, Any]) -> Dict[str, Any]:
        if payload.get("device_id") is not None:
            self.repository.get_device(payload["device_id"])
        if payload.get("liquid_id") is not None:
            self.repository.get_liquid(payload["liquid_id"])
        return self.repository.update_analysis_profile(analysis_profile_id, payload)

    def list_campaigns(
        self,
        *,
        status: str | None = None,
        device_id: int | None = None,
        liquid_id: int | None = None,
        strategy_name: str | None = None,
        search: str | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> Dict[str, Any]:
        normalized_offset = max(offset, 0) if offset is not None else 0
        campaigns = self.repository.list_campaigns(
            status=status,
            device_id=device_id,
            liquid_id=liquid_id,
            strategy_name=strategy_name,
            search=search,
            limit=limit,
            offset=normalized_offset,
        )
        total = self.repository.count_campaigns(
            status=status,
            device_id=device_id,
            liquid_id=liquid_id,
            strategy_name=strategy_name,
            search=search,
        )
        active_by_device = {
            item["device_id"]: item["campaign_id"]
            for item in self.repository.list_campaigns(status="active")
        }
        visible_campaigns = campaigns[:limit] if limit is not None else campaigns
        items = []
        for campaign in visible_campaigns:
            state_payload = self._campaign_state_payload(campaign)
            active_campaign_id = active_by_device.get(campaign["device_id"])
            items.append(
                {
                    "campaign_id": campaign["campaign_id"],
                    "name": campaign["name"],
                    "device_id": campaign["device_id"],
                    "device_name": campaign.get("device_name"),
                    "liquid_id": campaign["liquid_id"],
                    "liquid_name": campaign.get("liquid_name"),
                    "strategy_name": campaign["strategy_name"],
                    "optimizer_key": state_payload.get("optimizer_key"),
                    "status": campaign["status"],
                    "current_stage_name": campaign.get("current_stage_name"),
                    "current_stage_round": campaign.get("current_stage_round"),
                    "current_target_index": state_payload.get("current_target_index"),
                    "current_target_volume_ul": state_payload.get("current_target_volume_ul"),
                    "round_completion": state_payload["round_completion"],
                    "next_action": state_payload["next_action"],
                    "stop_reason": state_payload.get("stop_reason"),
                    "device_has_active_campaign": active_campaign_id is not None,
                    "device_active_campaign_id": active_campaign_id,
                    "created_at": campaign["created_at"],
                    "started_at": campaign.get("started_at"),
                    "completed_at": campaign.get("completed_at"),
                    "stopped_at": campaign.get("stopped_at"),
                    "updated_at": campaign["updated_at"],
                }
            )
        return {
            "items": items,
            "total": total,
            "limit": limit,
            "offset": normalized_offset,
        }

    def list_analysis_methods(self) -> Dict[str, Any]:
        return {"items": list_analysis_method_descriptors()}

    def create_campaign(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        strategy = self._get_strategy(payload["strategy_name"])
        payload = dict(payload)
        override_config = dict(payload.get("override_config", {}))
        if payload.get("optimizer_key") and not override_config.get("optimizer.key"):
            override_config["optimizer.key"] = payload["optimizer_key"]
        payload["override_config"] = override_config
        payload["state_json"] = strategy.initial_state(payload.get("objective_config", {}))
        return self.repository.create_campaign(payload)

    def get_campaign(self, campaign_id: int) -> Dict[str, Any]:
        campaign = self.repository.get_campaign(campaign_id)
        strategy = self._get_strategy(campaign["strategy_name"])
        campaign["state_json"] = strategy.ensure_state(campaign["objective_config"], campaign.get("state_json"))
        campaign["optimizer_key"] = (campaign.get("override_config") or {}).get("optimizer.key")
        return campaign

    def start_campaign(self, campaign_id: int) -> Dict[str, Any]:
        campaign = self.repository.get_campaign(campaign_id)
        strategy = self._get_strategy(campaign["strategy_name"])
        state = strategy.ensure_state(campaign["objective_config"], campaign.get("state_json") or strategy.initial_state(campaign["objective_config"]))
        initial_stage = (
            strategy.get_initial_stage_name(campaign["objective_config"])
            if hasattr(strategy, "get_initial_stage_name")
            else strategy.initial_stage_name
        )
        started = self.repository.start_campaign(campaign_id, initial_stage, state)
        self._ensure_current_round_suggestions(campaign_id)
        return started

    def resume_campaign(self, campaign_id: int) -> Dict[str, Any]:
        resumed = self.repository.resume_campaign(campaign_id)
        self._ensure_current_round_suggestions(campaign_id)
        return resumed

    def pause_campaign(self, campaign_id: int) -> Dict[str, Any]:
        return self.repository.pause_campaign(campaign_id)

    def stop_campaign(self, campaign_id: int, reason: str) -> Dict[str, Any]:
        return self.repository.stop_campaign(campaign_id, reason)

    def _apply_round_transition(self, campaign: Dict[str, Any], transition) -> None:
        if transition.action == "complete":
            self.repository.complete_campaign(campaign["campaign_id"], transition.state_json or campaign["state_json"])
            return
        if transition.action == "stop":
            stop_reason = (transition.state_json or {}).get("stop_reason", "stopped_by_strategy")
            self.repository.stop_campaign(campaign["campaign_id"], stop_reason)
            return
        if transition.action == "extend_round":
            self._append_round_suggestions(campaign, transition)
            return
        if transition.action in {"advance_stage", "next_round"}:
            self.repository.update_campaign_progress(
                campaign["campaign_id"],
                status="active",
                current_stage_name=transition.stage_name,
                current_stage_round=transition.stage_round,
                state_json=transition.state_json or campaign["state_json"],
            )
            self._ensure_current_round_suggestions(campaign["campaign_id"])

    def _append_round_suggestions(self, campaign: Dict[str, Any], transition) -> None:
        """Append follow-up suggestions to the current round in place.

        Persists any strategy state changes but keeps the stage/round pointer
        unchanged so the round stays open until the appended suggestions close.
        """
        stage_name = transition.stage_name or campaign["current_stage_name"]
        stage_round = transition.stage_round if transition.stage_round is not None else campaign["current_stage_round"]
        state = transition.state_json or campaign["state_json"]
        self.repository.update_campaign_progress(
            campaign["campaign_id"],
            status="active",
            current_stage_name=stage_name,
            current_stage_round=stage_round,
            state_json=state,
        )
        specs = transition.suggestions or []
        if not specs:
            return
        device = self.repository.get_device(campaign["device_id"])
        strategy = self._get_strategy(campaign["strategy_name"])
        resolved_state = strategy.ensure_state(campaign["objective_config"], state)
        for spec in specs:
            spec["params"] = validate_params(spec["params"], device["parameter_schema"])
        logger.info(
            "service_extend_round campaign_id=%s stage=%s round=%s appended=%s suggestor_types=%s",
            campaign["campaign_id"],
            stage_name,
            stage_round,
            len(specs),
            [spec.get("suggestor_type") for spec in specs],
        )
        self.repository.append_round_suggestions(
            campaign["campaign_id"],
            stage_name,
            stage_round,
            specs,
            target_index=resolved_state.get("current_target_index"),
        )

    def _try_advance_closed_round(self, campaign_id: int) -> None:
        """If every suggestion in the current round is closed, run on_round_complete."""
        campaign = self.repository.get_campaign(campaign_id)
        if campaign["status"] != "active" or not campaign.get("current_stage_name"):
            return
        strategy = self._get_strategy(campaign["strategy_name"])
        state = strategy.ensure_state(campaign["objective_config"], campaign.get("state_json"))
        items = self.repository.get_round_suggestions(
            campaign_id,
            campaign["current_stage_name"],
            campaign["current_stage_round"],
            target_index=state["current_target_index"],
        )
        if not items or any(item["status"] != "closed" for item in items):
            return
        suggestion_details = [self.get_suggestion_detail(item["suggestion_id"]) for item in items]
        if not all(detail["completion"]["is_complete"] for detail in suggestion_details):
            # Pointer may be stale (e.g. a later round already has suggestions);
            # don't advance a round whose closed suggestions lack required metrics.
            return
        transition = strategy.on_round_complete(
            campaign=campaign,
            stage_name=campaign["current_stage_name"],
            stage_round=campaign["current_stage_round"],
            suggestion_details=suggestion_details,
        )
        logger.info(
            "service_advance_closed_round campaign_id=%s stage=%s round=%s action=%s next_stage=%s next_round=%s",
            campaign_id,
            campaign["current_stage_name"],
            campaign["current_stage_round"],
            transition.action,
            transition.stage_name,
            transition.stage_round,
        )
        self._apply_round_transition(campaign, transition)

    def _target_volume_for_device_suggestion(
        self,
        suggestion: Dict[str, Any],
        campaign: Dict[str, Any],
        state: Dict[str, Any],
    ) -> float:
        if suggestion.get("target_volume_ul") is not None:
            return float(suggestion["target_volume_ul"])
        fixed_context = dict(suggestion.get("fixed_context") or {})
        if fixed_context.get("target_volume_ul") is not None:
            return float(fixed_context["target_volume_ul"])
        return self._target_volume_for_suggestion(
            {
                **suggestion,
                "campaign_id": campaign["campaign_id"],
            },
            campaign,
            state,
        )

    def _enrich_device_suggestion(
        self,
        suggestion: Dict[str, Any],
        *,
        campaign: Dict[str, Any],
        state: Dict[str, Any],
    ) -> Dict[str, Any]:
        enriched = dict(suggestion)
        override_config = dict(campaign.get("override_config") or {})
        if not trough_execution_enabled(override_config):
            enriched.setdefault("execution", {})
            return enriched
        target_volume_ul = self._target_volume_for_device_suggestion(suggestion, campaign, state)
        execution = build_trough_execution_context(
            liquid_id=int(campaign["liquid_id"]),
            target_volume_ul=target_volume_ul,
            override_config=override_config,
        )
        fixed_context = dict(enriched.get("fixed_context") or {})
        fixed_context.setdefault("target_volume_ul", target_volume_ul)
        fixed_context["execution"] = execution
        enriched["fixed_context"] = fixed_context
        enriched["execution"] = execution
        return enriched

    def export_trough_recipe(
        self,
        campaign_id: int,
        *,
        output_format: str = "json",
        include_all_liquids: bool = False,
    ) -> Dict[str, Any]:
        campaign = self.repository.get_campaign(campaign_id)
        state = self._get_strategy(campaign["strategy_name"]).ensure_state(
            campaign["objective_config"],
            campaign.get("state_json"),
        )
        volume_state = dict((state.get("volume_calibrate") or {}))
        tuned_by_volume = dict(volume_state.get("tuned_params_by_volume") or {})
        metadata = dict(campaign.get("metadata_json") or {})
        volume_order = (
            campaign["objective_config"].get("target_volumes_ul")
            or [target["target_volume_ul"] for target in state.get("targets") or []]
        )

        if include_all_liquids:
            tuned_by_liquid = dict(metadata.get("trough_tuned_by_liquid") or {})
            tuned_by_liquid[int(campaign["liquid_id"])] = tuned_by_volume
            rows = export_trough_recipe_rows(tuned_by_liquid=tuned_by_liquid, volume_order=volume_order)
            liquid_id = None
        else:
            if not tuned_by_volume:
                best_by_target = dict(state.get("best_candidates_by_target") or {})
                for key, candidate in best_by_target.items():
                    if candidate and candidate.get("params"):
                        targets = state.get("targets") or []
                        target_index = int(key)
                        if 0 <= target_index < len(targets):
                            volume_ul = float(targets[target_index]["target_volume_ul"])
                            tuned_by_volume[str(volume_ul)] = dict(candidate["params"])
            rows = export_liquid_trough_rows(
                liquid_id=int(campaign["liquid_id"]),
                tuned_params_by_volume=tuned_by_volume,
                volume_order=volume_order,
            )
            liquid_id = int(campaign["liquid_id"])

        normalized_format = str(output_format or "json").lower()
        payload: Dict[str, Any] = {
            "campaign_id": campaign_id,
            "liquid_id": liquid_id,
            "format": normalized_format,
            "row_count": len(rows),
            "rows": rows,
        }
        if normalized_format == "csv":
            payload["csv"] = render_trough_csv(rows)
        return payload

    def request_suggestions(self, device_id: int) -> Dict[str, Any]:
        campaign = self.repository.get_active_campaign_for_device(device_id)
        if not campaign:
            return {"device_id": device_id, "suggestions": []}
        self._try_advance_closed_round(campaign["campaign_id"])
        self._ensure_current_round_suggestions(campaign["campaign_id"])
        campaign = self.repository.get_campaign(campaign["campaign_id"])
        strategy = self._get_strategy(campaign["strategy_name"])
        state = strategy.ensure_state(campaign["objective_config"], campaign.get("state_json"))
        campaign, available = self._heal_campaign_pointer_to_available_round(campaign, state)
        stage_name = campaign["current_stage_name"]
        stage_round = campaign["current_stage_round"]
        suggestions = [
            self._enrich_device_suggestion(item, campaign=campaign, state=state)
            for item in available
        ]
        return {
            "device_id": device_id,
            "campaign_id": campaign["campaign_id"],
            "stage_name": stage_name,
            "stage_round": stage_round,
            "suggestions": suggestions,
        }

    def submit_manual_suggestions(self, campaign_id: int, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Insert one or more manually-authored suggestions into the current
        round of a `manual_input` campaign.

        The payload accepts an optional `stage_name`, `stage_round`, and
        `target_index` to override the campaign's current pointer, but defaults
        to the active stage/round/target. Each item in `suggestions` must
        provide `params`, which are validated against the device parameter
        schema. Optional per-item fields: `fixed_context`, `metadata_json`,
        `suggestor_type`, and `result_requirements`.
        """

        campaign = self.repository.get_campaign(campaign_id)
        strategy = self._get_strategy(campaign["strategy_name"])
        if getattr(strategy, "name", None) != "manual_input":
            raise ValueError(
                f"Campaign {campaign_id} uses strategy '{campaign['strategy_name']}', "
                "manual-suggestions endpoint requires the 'manual_input' strategy"
            )
        if campaign["status"] != "active":
            raise ValueError(
                f"Campaign {campaign_id} is not active (status={campaign['status']}); "
                "start or resume the campaign before submitting manual suggestions"
            )
        raw_items = list(payload.get("suggestions") or [])
        if not raw_items:
            raise ValueError("manual-suggestions payload must include at least one suggestion")

        device = self.repository.get_device(campaign["device_id"])
        state = strategy.ensure_state(campaign["objective_config"], campaign.get("state_json"))

        stage_name = str(payload.get("stage_name") or campaign["current_stage_name"] or strategy.initial_stage_name)
        stage_round = int(payload.get("stage_round") or campaign["current_stage_round"] or 1)
        target_index_value = payload.get("target_index")
        if target_index_value is None:
            target_index_value = state.get("current_target_index")
        target_index = int(target_index_value) if target_index_value is not None else None

        targets = list(state.get("targets") or [])
        if target_index is not None and 0 <= target_index < len(targets):
            target_volume_ul = float(targets[target_index]["target_volume_ul"])
        else:
            target_volume_ul = float(state.get("current_target_volume_ul") or 0.0)

        override_config = dict(campaign.get("override_config") or {})
        default_requirements = strategy.stage_result_requirements(stage_name, override_config)
        default_suggestor = str(override_config.get("manual.default_suggestor_type", "manual"))

        payload_fixed_context_extra = dict(payload.get("fixed_context") or {})
        payload_metadata_extra = dict(payload.get("metadata_json") or {})

        generated: List[Dict[str, Any]] = []
        for item in raw_items:
            params = validate_params(dict(item.get("params") or {}), device["parameter_schema"])
            fixed_context = {
                "target_index": target_index,
                "target_volume_ul": target_volume_ul,
            }
            fixed_context.update(payload_fixed_context_extra)
            fixed_context.update(dict(item.get("fixed_context") or {}))
            if "target_index" not in fixed_context or fixed_context["target_index"] is None:
                fixed_context["target_index"] = target_index
            if fixed_context.get("target_volume_ul") is None:
                fixed_context["target_volume_ul"] = target_volume_ul
            metadata_json = {"source": "manual"}
            metadata_json.update(payload_metadata_extra)
            metadata_json.update(dict(item.get("metadata_json") or {}))
            metadata_json.setdefault("source", "manual")
            generated.append(
                {
                    "params": params,
                    "fixed_context": fixed_context,
                    "metadata_json": metadata_json,
                    "suggestor_type": str(item.get("suggestor_type") or default_suggestor),
                    "result_requirements": dict(item.get("result_requirements") or default_requirements),
                }
            )

        inserted = self.repository.generate_round_if_missing(
            campaign_id,
            stage_name,
            stage_round,
            generated,
            target_index=target_index,
        )

        manual_state = dict(state.get("manual") or {})
        manual_state["awaiting_suggestions"] = False
        manual_state["last_manual_submission"] = {
            "stage_name": stage_name,
            "stage_round": stage_round,
            "target_index": target_index,
            "count": len(inserted),
        }
        state["manual"] = manual_state
        self.repository.update_campaign_progress(campaign_id, state_json=state)

        logger.info(
            "service_manual_suggestions_submitted campaign_id=%s stage=%s round=%s target_index=%s requested=%s inserted=%s",
            campaign_id,
            stage_name,
            stage_round,
            target_index,
            len(generated),
            len(inserted),
        )
        return {
            "campaign_id": campaign_id,
            "stage_name": stage_name,
            "stage_round": stage_round,
            "target_index": target_index,
            "suggestions": inserted,
        }

    def set_manual_progression(self, campaign_id: int, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Queue the next stage transition for a `manual_input` campaign.

        The transition is applied the next time the current round completes (i.e.
        when all available suggestions are closed). Supported actions:
        `next_round` (default), `advance_target`, `complete`, `stop`.
        """

        campaign = self.repository.get_campaign(campaign_id)
        strategy = self._get_strategy(campaign["strategy_name"])
        if getattr(strategy, "name", None) != "manual_input":
            raise ValueError(
                f"Campaign {campaign_id} uses strategy '{campaign['strategy_name']}', "
                "manual-progression endpoint requires the 'manual_input' strategy"
            )
        action = str(payload.get("action") or strategy.DEFAULT_PROGRESSION)
        if action not in strategy.SUPPORTED_PROGRESSIONS:
            raise ValueError(
                f"Unsupported manual progression action '{action}'. Supported: "
                f"{', '.join(strategy.SUPPORTED_PROGRESSIONS)}"
            )

        state = strategy.ensure_state(campaign["objective_config"], campaign.get("state_json"))
        manual_state = dict(state.get("manual") or {})
        manual_state["next_progression"] = action
        if payload.get("reason"):
            manual_state["stop_reason"] = str(payload["reason"])
        else:
            manual_state.pop("stop_reason", None)
        state["manual"] = manual_state
        self.repository.update_campaign_progress(campaign_id, state_json=state)

        logger.info(
            "service_manual_progression_set campaign_id=%s action=%s",
            campaign_id,
            action,
        )
        return self.get_campaign_state(campaign_id)

    def submit_raw_result(self, payload: RawResultCreate) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
        logger.info(
            "service_submit_raw_result suggestion_id=%s metric=%s replicate_index=%s observed_at=%s",
            payload.suggestion_id,
            payload.metric,
            payload.replicate_index,
            payload.observed_at,
        )
        suggestion = self.repository.get_suggestion(payload.suggestion_id)
        campaign = self.repository.get_campaign(suggestion["campaign_id"])
        raw_result = self.repository.insert_raw_result(payload.model_dump())
        profile = self.repository.resolve_analysis_profile(
            device_id=campaign["device_id"],
            liquid_id=campaign["liquid_id"],
            input_metric=payload.metric,
        )
        config = dict(profile.get("config_json") or {})
        config.setdefault("input_metric", profile["input_metric"])
        config.setdefault("output_metric", profile["output_metric"])
        outputs = run_analysis(profile["method_name"], value=payload.value, unit=payload.unit, config=config)
        analyzed = self.repository.insert_analyzed_results(
            raw_result_id=raw_result["raw_result_id"],
            suggestion_id=payload.suggestion_id,
            observed_at=payload.observed_at,
            analysis_method=profile["method_name"],
            outputs=outputs,
            replicate_index=payload.replicate_index,
        )
        logger.info(
            "service_submit_raw_result_complete suggestion_id=%s raw_result_id=%s analyzed_metrics=%s",
            payload.suggestion_id,
            raw_result["raw_result_id"],
            [item["metric"] for item in analyzed],
        )
        self._refresh_suggestion_and_campaign(suggestion)
        return raw_result, analyzed

    def _campaign_uses_bo_mcp(self, campaign: Dict[str, Any]) -> bool:
        override = dict(campaign.get("override_config") or {})
        if override.get("optimizer.key") == "bo_mcp":
            return True
        strategy = self._get_strategy(campaign["strategy_name"])
        return getattr(strategy, "default_optimizer_key", None) == "bo_mcp"

    def _bo_mcp_objective_mode(self, *, stage_name: str, campaign: Dict[str, Any]) -> str:
        strategy = self._get_strategy(campaign["strategy_name"])
        requirements = strategy.stage_result_requirements(stage_name, dict(campaign.get("override_config") or {}))
        required_metrics = list(requirements.get("required_metrics") or [])
        return "multi" if "elapsed_s" in required_metrics else "single"

    def _bo_mcp_round_size(self, *, stage_name: str, campaign: Dict[str, Any]) -> int:
        override = dict(campaign.get("override_config") or {})
        strategy = self._get_strategy(campaign["strategy_name"])
        return int(strategy.bo_mcp_round_size(stage_name=stage_name, override_config=override))

    def _ensure_bo_mcp_campaign(self, campaign: Dict[str, Any]) -> Dict[str, Any]:
        if not self._campaign_uses_bo_mcp(campaign):
            return campaign
        metadata = dict(campaign.get("metadata_json") or {})
        if ((metadata.get("bo_mcp") or {}).get("remote_campaign_id")):
            return campaign

        from .optimizers.bo_mcp_adapter import build_bo_mcp_campaign_metadata

        strategy = self._get_strategy(campaign["strategy_name"])
        state = strategy.ensure_state(campaign["objective_config"], campaign.get("state_json"))
        stage_name = campaign.get("current_stage_name") or strategy.initial_stage_name
        device = self.repository.get_device(campaign["device_id"])
        metadata = build_bo_mcp_campaign_metadata(
            campaign=campaign,
            parameter_schema=device["parameter_schema"],
            objective_mode=self._bo_mcp_objective_mode(stage_name=stage_name, campaign=campaign),
            batch_size=self._bo_mcp_round_size(stage_name=stage_name, campaign=campaign),
            target_volume_ul=float(state["current_target_volume_ul"]),
        )
        self.repository.update_campaign_metadata(campaign["campaign_id"], metadata)
        return {
            **campaign,
            "metadata_json": metadata,
        }

    def _submit_bo_mcp_result(self, *, campaign: Dict[str, Any], suggestion_detail: Dict[str, Any]) -> None:
        if not self._campaign_uses_bo_mcp(campaign):
            return
        suggestor_type = str(suggestion_detail.get("suggestor_type") or "")
        if not suggestor_type.startswith("bo_mcp_"):
            logger.info(
                "service_skip_bo_mcp_submission suggestion_id=%s suggestor_type=%s",
                suggestion_detail.get("suggestion_id"),
                suggestor_type or None,
            )
            return
        if not ((campaign.get("metadata_json") or {}).get("bo_mcp") or {}).get("remote_campaign_id"):
            raise ValueError(
                f"Campaign {campaign['campaign_id']} uses BO-MCP but does not have a remote_campaign_id"
            )

        from .optimizers.bo_mcp_adapter import submit_bo_mcp_result

        suggestion_metadata, _response = submit_bo_mcp_result(
            campaign=campaign,
            suggestion_detail=suggestion_detail,
        )
        if suggestion_metadata != suggestion_detail.get("metadata_json"):
            self.repository.update_suggestion_metadata(
                suggestion_detail["suggestion_id"],
                suggestion_metadata,
            )

    def _ensure_current_round_suggestions(self, campaign_id: int) -> None:
        campaign = self.repository.get_campaign(campaign_id)
        if campaign["status"] != "active":
            return
        stage_name = campaign["current_stage_name"]
        stage_round = campaign["current_stage_round"]
        strategy = self._get_strategy(campaign["strategy_name"])
        state = strategy.ensure_state(campaign["objective_config"], campaign.get("state_json"))
        target_index = state["current_target_index"]
        existing = self.repository.get_round_suggestions(
            campaign_id,
            stage_name,
            stage_round,
            target_index=target_index,
        )
        if existing:
            return
        device = self.repository.get_device(campaign["device_id"])
        if self._campaign_uses_bo_mcp(campaign):
            campaign = self._ensure_bo_mcp_campaign(campaign)
        override_config = dict(campaign.get("override_config") or {})
        if self._campaign_uses_bo_mcp(campaign):
            bo_metadata = dict(((campaign.get("metadata_json") or {}).get("bo_mcp")) or {})
            override_config.update(
                {
                    "bo_mcp.remote_campaign_id": bo_metadata.get("remote_campaign_id"),
                    "bo_mcp.sse_url": bo_metadata.get("sse_url"),
                    "bo_mcp.owner_id": bo_metadata.get("owner_id"),
                }
            )
        history = self._campaign_history(campaign_id)
        logger.info(
            "service_generate_round campaign_id=%s strategy=%s stage=%s round=%s history_items=%s",
            campaign_id,
            campaign["strategy_name"],
            stage_name,
            stage_round,
            len(history),
        )
        generated = strategy.generate_round(
            stage_name=stage_name,
            stage_round=stage_round,
            parameter_schema=device["parameter_schema"],
            objective_config=campaign["objective_config"],
            override_config=override_config,
            state_json=state,
            history=history,
        )
        for item in generated:
            item["params"] = validate_params(item["params"], device["parameter_schema"])
        self.repository.update_campaign_progress(
            campaign_id,
            state_json=state,
        )
        logger.info(
            "service_generate_round_complete campaign_id=%s stage=%s round=%s generated_count=%s suggestor_types=%s",
            campaign_id,
            stage_name,
            stage_round,
            len(generated),
            [item["suggestor_type"] for item in generated],
        )
        self.repository.generate_round_if_missing(
            campaign_id,
            stage_name,
            stage_round,
            generated,
            target_index=target_index,
        )

    def _refresh_suggestion_and_campaign(self, suggestion: Dict[str, Any]) -> None:
        analyzed = self.repository.list_analyzed_results(suggestion["suggestion_id"])
        campaign = self.repository.get_campaign(suggestion["campaign_id"])
        if is_suggestion_complete(requirements=suggestion["result_requirements"], analyzed_results=analyzed):
            logger.info(
                "service_suggestion_complete suggestion_id=%s stage=%s round=%s analyzed_count=%s",
                suggestion["suggestion_id"],
                suggestion["stage_name"],
                suggestion["stage_round"],
                len(analyzed),
            )
            raw_results = self.repository.list_raw_results(suggestion["suggestion_id"])
            suggestion_detail = {
                **suggestion,
                "raw_results": raw_results,
                "analyzed_results": analyzed,
                "completion": {
                    "is_complete": True,
                    "required_metrics_satisfied": True,
                    "raw_result_count": len(raw_results),
                },
            }
            self._submit_bo_mcp_result(campaign=campaign, suggestion_detail=suggestion_detail)
            self.repository.close_suggestion(suggestion["suggestion_id"])

        items = self.repository.list_campaign_suggestions(
            campaign["campaign_id"],
            stage_name=suggestion["stage_name"],
            stage_round=suggestion["stage_round"],
            target_index=suggestion.get("target_index"),
        )
        completed = sum(1 for item in items if item["status"] == "closed")
        if not items or completed != len(items):
            return

        strategy = self._get_strategy(campaign["strategy_name"])
        suggestion_details = [self.get_suggestion_detail(item["suggestion_id"]) for item in items]
        transition = strategy.on_round_complete(
            campaign=campaign,
            stage_name=suggestion["stage_name"],
            stage_round=suggestion["stage_round"],
            suggestion_details=suggestion_details,
        )
        logger.info(
            "service_round_transition campaign_id=%s strategy=%s stage=%s round=%s action=%s next_stage=%s next_round=%s",
            campaign["campaign_id"],
            campaign["strategy_name"],
            suggestion["stage_name"],
            suggestion["stage_round"],
            transition.action,
            transition.stage_name,
            transition.stage_round,
        )
        self._apply_round_transition(campaign, transition)

    def get_suggestion_detail(self, suggestion_id: int) -> Dict[str, Any]:
        suggestion = self.repository.get_suggestion(suggestion_id)
        raw_results = self.repository.list_raw_results(suggestion_id)
        analyzed_results = self.repository.list_analyzed_results(suggestion_id)
        complete = is_suggestion_complete(requirements=suggestion["result_requirements"], analyzed_results=analyzed_results)
        return {
            **suggestion,
            "raw_results": raw_results,
            "analyzed_results": analyzed_results,
            "completion": {
                "is_complete": complete,
                "required_metrics_satisfied": complete,
                "raw_result_count": len(raw_results),
            },
        }

    def list_campaign_suggestions(self, campaign_id: int, *, stage_name: str | None, stage_round: int | None, status: str | None) -> Dict[str, Any]:
        campaign = self.repository.get_campaign(campaign_id)
        strategy = self._get_strategy(campaign["strategy_name"])
        state = strategy.ensure_state(campaign["objective_config"], campaign.get("state_json"))
        rows = self.repository.list_campaign_suggestions(campaign_id, stage_name=stage_name, stage_round=stage_round, status=status)
        return {
            "campaign_id": campaign_id,
            "items": [self._campaign_suggestion_summary(campaign, state, item) for item in rows],
        }

    def get_campaign_timeline(self, campaign_id: int) -> Dict[str, Any]:
        campaign = self.repository.get_campaign(campaign_id)
        strategy = self._get_strategy(campaign["strategy_name"])
        state = strategy.ensure_state(campaign["objective_config"], campaign.get("state_json"))
        details = self._campaign_suggestion_details(campaign_id)
        groups: Dict[Tuple[int | None, float | None, str, int], Dict[str, Any]] = {}
        for detail in details:
            target_ul = self._target_volume_for_suggestion(detail, campaign, state)
            summary = self._suggestion_metrics_summary(detail, target_ul=target_ul)
            key = (
                summary.get("target_index"),
                summary.get("target_volume_ul"),
                summary["stage_name"],
                summary["stage_round"],
            )
            group = groups.get(key)
            if group is None:
                group = {
                    "target_index": summary.get("target_index"),
                    "target_volume_ul": summary.get("target_volume_ul"),
                    "stage_name": summary["stage_name"],
                    "stage_round": summary["stage_round"],
                    "suggestions_total": 0,
                    "suggestions_complete": 0,
                    "items": [],
                }
                groups[key] = group
            group["suggestions_total"] += 1
            if summary["is_complete"]:
                group["suggestions_complete"] += 1
            group["items"].append(summary)
        return {"campaign_id": campaign_id, "items": list(groups.values())}

    def get_campaign_results_summary(self, campaign_id: int) -> Dict[str, Any]:
        campaign = self.repository.get_campaign(campaign_id)
        strategy = self._get_strategy(campaign["strategy_name"])
        state = strategy.ensure_state(campaign["objective_config"], campaign.get("state_json"))
        details = self._campaign_suggestion_details(campaign_id)
        items = [
            self._suggestion_metrics_summary(detail, target_ul=self._target_volume_for_suggestion(detail, campaign, state))
            for detail in details
        ]
        best_suggestion = self._best_results_item(items)
        targets: List[Dict[str, Any]] = []
        targets_by_key = {
            str(item["target_index"]): {
                "target_index": item["target_index"],
                "target_volume_ul": item["target_volume_ul"],
                "suggestions_total": 0,
                "suggestions_complete": 0,
                "errors": [],
                "best_candidates": [],
            }
            for item in self._campaign_targets(campaign, state)
        }
        for item in items:
            target_key = str(item.get("target_index"))
            if target_key not in targets_by_key:
                targets_by_key[target_key] = {
                    "target_index": item.get("target_index"),
                    "target_volume_ul": item.get("target_volume_ul"),
                    "suggestions_total": 0,
                    "suggestions_complete": 0,
                    "errors": [],
                    "best_candidates": [],
                }
            bucket = targets_by_key[target_key]
            bucket["suggestions_total"] += 1
            if item["is_complete"]:
                bucket["suggestions_complete"] += 1
            if item.get("error_abs_ul") is not None:
                bucket["errors"].append(float(item["error_abs_ul"]))
            if item["is_complete"] and item.get("mean_volume_ul") is not None:
                bucket["best_candidates"].append(item)
        for bucket in targets_by_key.values():
            best_target = self._best_results_item(bucket["best_candidates"])
            mean_error = None
            if bucket["errors"]:
                mean_error = sum(bucket["errors"]) / len(bucket["errors"])
            targets.append(
                {
                    "target_index": bucket["target_index"],
                    "target_volume_ul": bucket["target_volume_ul"],
                    "suggestions_total": bucket["suggestions_total"],
                    "suggestions_complete": bucket["suggestions_complete"],
                    "mean_error_abs_ul": mean_error,
                    "best_suggestion": best_target,
                }
            )
        targets.sort(key=lambda item: (-1 if item["target_index"] is None else int(item["target_index"])))
        return {
            "campaign_id": campaign_id,
            "suggestions_total": len(items),
            "suggestions_complete": sum(1 for item in items if item["is_complete"]),
            "best_suggestion": best_suggestion,
            "targets": targets,
            "items": items,
        }

    def get_campaign_state(self, campaign_id: int) -> Dict[str, Any]:
        campaign = self.repository.get_campaign(campaign_id)
        return self._campaign_state_payload(campaign)

    def list_strategies(self) -> Dict[str, Any]:
        return {"items": self.strategy_registry.list_descriptors()}

    def list_optimizers(self) -> Dict[str, Any]:
        return {"items": self.optimizer_registry.list_descriptors()}
