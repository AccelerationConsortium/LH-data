import unittest
from copy import deepcopy
from datetime import datetime, timezone

from suggestion_v1.api import create_app
from suggestion_v1.models import (
    CampaignListResponse,
    CampaignResultsSummaryResponse,
    CampaignSuggestionsResponse,
    CampaignStateResponse,
    CampaignTimelineResponse,
    AnalysisMethodListResponse,
    DeviceListResponse,
    DeviceLogCreate,
    DeviceLogListResponse,
    DeviceLogResponse,
)
from suggestion_v1.errors import NotFoundError
from suggestion_v1.optimizers.registry import OptimizerRegistry
from suggestion_v1.service import SuggestionService
from suggestion_v1.strategies.registry import StrategyRegistry
from suggestion_v1.strategies.screening_only import ScreeningOnlyStrategy


NOW = datetime(2026, 3, 26, 13, 0, tzinfo=timezone.utc)


class FakeUiRepository:
    def __init__(self):
        self._devices = {
            1: {
                "device_id": 1,
                "name": "demo-device",
                "vendor": "demo",
                "model": "v1",
                "serial_number": "demo-device-001",
                "device_type": "liquid_handler",
                "parameter_schema": {"flow_rate_aspirate": {"type": "float", "min": 1, "max": 500}},
                "metadata_json": {},
                "created_at": NOW,
                "updated_at": NOW,
            },
            2: {
                "device_id": 2,
                "name": "paused-device",
                "vendor": "demo",
                "model": "v1",
                "serial_number": "demo-device-002",
                "device_type": "liquid_handler",
                "parameter_schema": {"flow_rate_aspirate": {"type": "float", "min": 1, "max": 500}},
                "metadata_json": {},
                "created_at": NOW,
                "updated_at": NOW,
            },
        }
        self._liquids = {
            1: {
                "liquid_id": 1,
                "name": "water",
                "viscosity_cp": 1.0,
                "density_g_ml": 1.0,
                "metadata_json": {},
                "created_at": NOW,
            }
        }
        strategy = ScreeningOnlyStrategy()
        active_state = strategy.initial_state({"target_volume_ul": 100.0})
        active_state["best_candidate"] = {"suggestion_id": 11, "error_abs_ul": 1.0}
        active_state["accepted_candidates_by_target"] = {"0": {"suggestion_id": 11, "error_abs_ul": 1.0}}
        active_state["verification_candidate"] = {
            "suggestion_id": 15,
            "params": {"flow_rate_aspirate": 130.0},
            "error_abs_ul": 0.8,
            "mean_volume_ul": 100.8,
        }
        paused_state = strategy.initial_state({"target_volume_ul": 50.0})
        draft_state = strategy.initial_state({"target_volume_ul": 25.0})
        stopped_state = strategy.initial_state({"target_volume_ul": 75.0})
        failed_state = strategy.initial_state({"target_volume_ul": 125.0})
        self._campaigns = {
            1: {
                "campaign_id": 1,
                "name": "active-campaign",
                "device_id": 1,
                "liquid_id": 1,
                "strategy_name": "screening_only",
                "objective_config": {"target_volume_ul": 100.0},
                "override_config": {},
                "state_json": active_state,
                "metadata_json": {"bo_mcp": {"remote_campaign_id": "remote-123"}},
                "status": "active",
                "current_stage_name": "screening",
                "current_stage_round": 1,
                "created_at": NOW,
                "started_at": NOW,
                "completed_at": None,
                "stopped_at": None,
                "updated_at": NOW,
            },
            2: {
                "campaign_id": 2,
                "name": "paused-campaign",
                "device_id": 2,
                "liquid_id": 1,
                "strategy_name": "screening_only",
                "objective_config": {"target_volume_ul": 50.0},
                "override_config": {},
                "state_json": paused_state,
                "metadata_json": {},
                "status": "paused",
                "current_stage_name": "screening",
                "current_stage_round": 1,
                "created_at": NOW,
                "started_at": NOW,
                "completed_at": None,
                "stopped_at": None,
                "updated_at": NOW,
            },
            3: {
                "campaign_id": 3,
                "name": "draft-campaign",
                "device_id": 2,
                "liquid_id": 1,
                "strategy_name": "screening_only",
                "objective_config": {"target_volume_ul": 25.0},
                "override_config": {},
                "state_json": draft_state,
                "metadata_json": {},
                "status": "draft",
                "current_stage_name": None,
                "current_stage_round": 1,
                "created_at": NOW,
                "started_at": None,
                "completed_at": None,
                "stopped_at": None,
                "updated_at": NOW,
            },
            4: {
                "campaign_id": 4,
                "name": "stopped-campaign",
                "device_id": 2,
                "liquid_id": 1,
                "strategy_name": "screening_only",
                "objective_config": {"target_volume_ul": 75.0},
                "override_config": {},
                "state_json": stopped_state,
                "metadata_json": {},
                "status": "stopped",
                "current_stage_name": None,
                "current_stage_round": 1,
                "created_at": NOW,
                "started_at": NOW,
                "completed_at": None,
                "stopped_at": NOW,
                "updated_at": NOW,
            },
            5: {
                "campaign_id": 5,
                "name": "failed-campaign",
                "device_id": 2,
                "liquid_id": 1,
                "strategy_name": "screening_only",
                "objective_config": {"target_volume_ul": 125.0},
                "override_config": {},
                "state_json": failed_state,
                "metadata_json": {},
                "status": "failed",
                "current_stage_name": None,
                "current_stage_round": 1,
                "created_at": NOW,
                "started_at": NOW,
                "completed_at": None,
                "stopped_at": NOW,
                "updated_at": NOW,
            },
        }
        self._suggestions = {
            11: {
                "suggestion_id": 11,
                "campaign_id": 1,
                "stage_name": "screening",
                "stage_round": 1,
                "target_index": 0,
                "target_volume_ul": 100.0,
                "fixed_context": {"target_index": 0, "target_volume_ul": 100.0},
                "metadata_json": {"source": "seed"},
                "params": {"flow_rate_aspirate": 120.0},
                "suggestor_type": "manual",
                "result_requirements": {"required_metrics": ["volume_ul", "elapsed_s"], "replicates": 1},
                "status": "closed",
                "created_at": NOW,
                "closed_at": NOW,
            },
            12: {
                "suggestion_id": 12,
                "campaign_id": 1,
                "stage_name": "screening",
                "stage_round": 1,
                "target_index": 0,
                "target_volume_ul": 100.0,
                "fixed_context": {"target_index": 0, "target_volume_ul": 100.0},
                "metadata_json": {},
                "params": {"flow_rate_aspirate": 140.0},
                "suggestor_type": "manual",
                "result_requirements": {"required_metrics": ["volume_ul", "elapsed_s"], "replicates": 1},
                "status": "available",
                "created_at": NOW,
                "closed_at": None,
            },
            21: {
                "suggestion_id": 21,
                "campaign_id": 2,
                "stage_name": "screening",
                "stage_round": 1,
                "target_index": 0,
                "target_volume_ul": 50.0,
                "fixed_context": {"target_index": 0, "target_volume_ul": 50.0},
                "metadata_json": {},
                "params": {"flow_rate_aspirate": 90.0},
                "suggestor_type": "manual",
                "result_requirements": {"required_metrics": ["volume_ul"], "replicates": 1},
                "status": "available",
                "created_at": NOW,
                "closed_at": None,
            },
        }
        self._raw_results = {
            11: [
                {
                    "raw_result_id": 101,
                    "suggestion_id": 11,
                    "metric": "volume_ul",
                    "value": 101.0,
                    "unit": "ul",
                    "replicate_index": 1,
                    "payload_json": {},
                    "observed_at": NOW,
                    "created_at": NOW,
                }
            ]
        }
        self._analyzed_results = {
            11: [
                {
                    "analyzed_result_id": 201,
                    "raw_result_id": 101,
                    "suggestion_id": 11,
                    "metric": "volume_ul",
                    "value": 101.0,
                    "unit": "ul",
                    "replicate_index": 1,
                    "analysis_method": "identity",
                    "accepted": True,
                    "observed_at": NOW,
                    "created_at": NOW,
                },
                {
                    "analyzed_result_id": 202,
                    "raw_result_id": 101,
                    "suggestion_id": 11,
                    "metric": "elapsed_s",
                    "value": 2.5,
                    "unit": "s",
                    "replicate_index": 1,
                    "analysis_method": "identity",
                    "accepted": True,
                    "observed_at": NOW,
                    "created_at": NOW,
                },
            ]
        }
        self._device_logs = [
            {
                "log_id": 1,
                "device_id": 1,
                "log_level": "info",
                "message": "device online",
                "context_json": {"boot": True},
                "created_at": NOW,
            }
        ]
        self._next_log_id = 2
        self._deck_status_by_serial = {
            "demo-device-001": {
                "link_status": "linked",
                "legacy_device_id": 101,
                "locations_total": 3,
                "locations_occupied": 2,
                "plates_total": 1,
                "tip_racks_total": 1,
                "wells_total": 96,
                "wells_empty": 84,
                "stock_wells": 12,
                "total_volume_ul": 12000.0,
                "tips_total": 96,
                "tips_used": 8,
                "locations": [
                    {
                        "location_code": "A1",
                        "occupancy_type": "plate",
                        "plate_count": 1,
                        "plate_id": 501,
                        "barcode": "plate-001",
                        "well_count": 96,
                        "empty_well_count": 84,
                        "stock_well_count": 12,
                        "total_volume_ul": 12000.0,
                        "tip_rack_count": 0,
                        "tip_rack_id": None,
                        "rack_type": None,
                        "tip_count": 0,
                        "used_tip_count": 0,
                    },
                    {
                        "location_code": "B1",
                        "occupancy_type": "tip_rack",
                        "plate_count": 0,
                        "plate_id": None,
                        "barcode": None,
                        "well_count": 0,
                        "empty_well_count": 0,
                        "stock_well_count": 0,
                        "total_volume_ul": 0.0,
                        "tip_rack_count": 1,
                        "tip_rack_id": 601,
                        "rack_type": "96-tip",
                        "tip_count": 96,
                        "used_tip_count": 8,
                    },
                    {
                        "location_code": "C1",
                        "occupancy_type": "empty",
                        "plate_count": 0,
                        "plate_id": None,
                        "barcode": None,
                        "well_count": 0,
                        "empty_well_count": 0,
                        "stock_well_count": 0,
                        "total_volume_ul": 0.0,
                        "tip_rack_count": 0,
                        "tip_rack_id": None,
                        "rack_type": None,
                        "tip_count": 0,
                        "used_tip_count": 0,
                    },
                ],
            },
            "demo-device-002": {
                "link_status": "legacy_device_missing",
                "legacy_device_id": None,
                "locations_total": 0,
                "locations_occupied": 0,
                "plates_total": 0,
                "tip_racks_total": 0,
                "wells_total": 0,
                "wells_empty": 0,
                "stock_wells": 0,
                "total_volume_ul": 0.0,
                "tips_total": 0,
                "tips_used": 0,
                "locations": [],
            },
        }

    def list_devices(self, *, device_type=None):
        items = [deepcopy(item) for item in self._devices.values()]
        if device_type is not None:
            items = [item for item in items if item["device_type"] == device_type]
        return sorted(items, key=lambda item: item["device_id"])

    def get_device(self, device_id):
        item = self._devices.get(device_id)
        if not item:
            raise NotFoundError(f"Device {device_id} not found")
        return deepcopy(item)

    def get_device_deck_status(self, serial_number):
        if serial_number not in self._deck_status_by_serial:
            return {
                "link_status": "serial_missing",
                "legacy_device_id": None,
                "locations_total": 0,
                "locations_occupied": 0,
                "plates_total": 0,
                "tip_racks_total": 0,
                "wells_total": 0,
                "wells_empty": 0,
                "stock_wells": 0,
                "total_volume_ul": 0.0,
                "tips_total": 0,
                "tips_used": 0,
                "locations": [],
            }
        return deepcopy(self._deck_status_by_serial[serial_number])

    def get_liquid(self, liquid_id):
        item = self._liquids.get(liquid_id)
        if not item:
            raise NotFoundError(f"Liquid {liquid_id} not found")
        return deepcopy(item)

    def _filtered_campaigns(self, *, status=None, device_id=None, liquid_id=None, strategy_name=None, search=None):
        search_term = (search or "").strip().lower()
        items = []
        for item in self._campaigns.values():
            if status is not None and item["status"] != status:
                continue
            if device_id is not None and item["device_id"] != device_id:
                continue
            if liquid_id is not None and item["liquid_id"] != liquid_id:
                continue
            if strategy_name is not None and item["strategy_name"] != strategy_name:
                continue
            device_name = self._devices[item["device_id"]]["name"]
            liquid_name = self._liquids[item["liquid_id"]]["name"]
            if search_term:
                haystack = " ".join(
                    str(value)
                    for value in (
                        item.get("name"),
                        item.get("strategy_name"),
                        item.get("status"),
                        item.get("current_stage_name"),
                        device_name,
                        liquid_name,
                    )
                    if value is not None
                ).lower()
                if search_term not in haystack:
                    continue
            items.append({**deepcopy(item), "device_name": device_name, "liquid_name": liquid_name})
        return sorted(items, key=lambda item: item["campaign_id"], reverse=True)

    def list_campaigns(
        self, *, status=None, device_id=None, liquid_id=None, strategy_name=None, search=None, limit=None, offset=None
    ):
        ordered = self._filtered_campaigns(
            status=status, device_id=device_id, liquid_id=liquid_id, strategy_name=strategy_name, search=search
        )
        start = offset or 0
        if limit is None:
            return ordered[start:]
        return ordered[start : start + limit]

    def count_campaigns(self, *, status=None, device_id=None, liquid_id=None, strategy_name=None, search=None):
        return len(
            self._filtered_campaigns(
                status=status, device_id=device_id, liquid_id=liquid_id, strategy_name=strategy_name, search=search
            )
        )

    def get_campaign(self, campaign_id):
        item = self._campaigns.get(campaign_id)
        if not item:
            raise NotFoundError(f"Campaign {campaign_id} not found")
        return deepcopy(item)

    def resume_campaign(self, campaign_id):
        item = self._campaigns.get(campaign_id)
        if not item:
            raise NotFoundError(f"Campaign {campaign_id} not found")
        item["status"] = "active"
        self._campaigns[campaign_id] = item
        return {
            "campaign_id": item["campaign_id"],
            "status": item["status"],
            "current_stage_name": item["current_stage_name"],
            "current_stage_round": item["current_stage_round"],
        }

    def get_active_campaign_for_device(self, device_id):
        matches = [item for item in self._campaigns.values() if item["device_id"] == device_id and item["status"] == "active"]
        if not matches:
            return None
        return deepcopy(sorted(matches, key=lambda item: item["campaign_id"], reverse=True)[0])

    def list_campaign_suggestions(self, campaign_id, stage_name=None, stage_round=None, status=None, target_index=None):
        items = []
        for item in self._suggestions.values():
            if item["campaign_id"] != campaign_id:
                continue
            if stage_name is not None and item["stage_name"] != stage_name:
                continue
            if stage_round is not None and item["stage_round"] != stage_round:
                continue
            if status is not None and item["status"] != status:
                continue
            if target_index is not None and item["target_index"] != target_index:
                continue
            item_copy = deepcopy(item)
            item_copy["raw_results"] = deepcopy(self._raw_results.get(item["suggestion_id"], []))
            item_copy["analyzed_results"] = deepcopy(self._analyzed_results.get(item["suggestion_id"], []))
            items.append(item_copy)
        return sorted(items, key=lambda item: item["suggestion_id"])

    def get_round_suggestions(self, campaign_id, stage_name, stage_round, target_index=None):
        return self.list_campaign_suggestions(
            campaign_id,
            stage_name=stage_name,
            stage_round=stage_round,
            status=None,
            target_index=target_index,
        )

    def get_suggestion(self, suggestion_id):
        return deepcopy(self._suggestions[suggestion_id])

    def list_raw_results(self, suggestion_id):
        return deepcopy(self._raw_results.get(suggestion_id, []))

    def list_analyzed_results(self, suggestion_id):
        return deepcopy(self._analyzed_results.get(suggestion_id, []))

    def list_device_logs(self, *, device_id=None, log_level=None, limit=200):
        items = [deepcopy(item) for item in self._device_logs]
        if device_id is not None:
            items = [item for item in items if item["device_id"] == device_id]
        if log_level is not None:
            items = [item for item in items if item["log_level"] == log_level]
        return sorted(items, key=lambda item: item["log_id"], reverse=True)[:limit]

    def create_device_log(self, payload):
        item = {
            "log_id": self._next_log_id,
            "device_id": payload["device_id"],
            "log_level": payload.get("log_level"),
            "message": payload["message"],
            "context_json": deepcopy(payload.get("context_json", {})),
            "created_at": NOW,
        }
        self._next_log_id += 1
        self._device_logs.append(item)
        return deepcopy(item)


class ApiUiEndpointTests(unittest.TestCase):
    def make_app(self):
        strategy_registry = StrategyRegistry([ScreeningOnlyStrategy()])
        optimizer_registry = OptimizerRegistry([])
        for strategy in strategy_registry.items().values():
            strategy.bind_optimizer_registry(optimizer_registry)
        service = SuggestionService(
            repository=FakeUiRepository(),
            strategy_registry=strategy_registry,
            optimizer_registry=optimizer_registry,
        )
        return create_app(service=service)

    def get_endpoint(self, app, path, method):
        for route in app.routes:
            if getattr(route, "path", None) == path and method in getattr(route, "methods", set()):
                return route.endpoint
        raise AssertionError(f"Route {method} {path} not found")

    def test_campaign_list_and_state_are_ui_friendly(self):
        app = self.make_app()
        list_campaigns = self.get_endpoint(app, "/v1/campaigns", "GET")
        get_state = self.get_endpoint(app, "/v1/campaigns/{campaign_id}/state", "GET")

        list_response = CampaignListResponse.model_validate(
            list_campaigns(
                status="active", device_id=None, liquid_id=None, strategy_name=None, search=None, limit=None, offset=0
            )
        )
        self.assertEqual(len(list_response.items), 1)
        self.assertEqual(list_response.items[0].device_name, "demo-device")
        self.assertEqual(list_response.items[0].round_completion, {"suggestions_total": 2, "suggestions_complete": 1})
        self.assertEqual(list_response.items[0].next_action, "wait_for_results")

        state_response = CampaignStateResponse.model_validate(get_state(1))
        self.assertEqual(state_response.targets[0].target_volume_ul, 100.0)
        self.assertEqual(state_response.best_candidate["suggestion_id"], 11)
        self.assertEqual(state_response.accepted_candidates_by_target["0"]["suggestion_id"], 11)
        self.assertEqual(state_response.verification_candidate["suggestion_id"], 15)
        self.assertEqual(state_response.verification_candidate["error_abs_ul"], 0.8)
        self.assertEqual(state_response.bo_mcp["remote_campaign_id"], "remote-123")

    def test_campaign_list_honors_limit(self):
        app = self.make_app()
        list_campaigns = self.get_endpoint(app, "/v1/campaigns", "GET")

        response = CampaignListResponse.model_validate(
            list_campaigns(status=None, device_id=None, liquid_id=None, strategy_name=None, search=None, limit=1, offset=0)
        )
        self.assertEqual(len(response.items), 1)

    def test_campaign_list_paginates_with_offset(self):
        app = self.make_app()
        list_campaigns = self.get_endpoint(app, "/v1/campaigns", "GET")

        first_page = CampaignListResponse.model_validate(
            list_campaigns(status=None, device_id=None, liquid_id=None, strategy_name=None, search=None, limit=1, offset=0)
        )
        second_page = CampaignListResponse.model_validate(
            list_campaigns(status=None, device_id=None, liquid_id=None, strategy_name=None, search=None, limit=1, offset=1)
        )

        self.assertEqual(first_page.total, second_page.total)
        self.assertGreaterEqual(first_page.total, 2)
        self.assertEqual(first_page.offset, 0)
        self.assertEqual(second_page.offset, 1)
        self.assertEqual(len(first_page.items), 1)
        self.assertEqual(len(second_page.items), 1)
        self.assertNotEqual(first_page.items[0].campaign_id, second_page.items[0].campaign_id)

    def test_campaign_list_search_spans_all_campaigns_then_paginates(self):
        app = self.make_app()
        list_campaigns = self.get_endpoint(app, "/v1/campaigns", "GET")

        narrow = CampaignListResponse.model_validate(
            list_campaigns(
                status=None,
                device_id=None,
                liquid_id=None,
                strategy_name=None,
                search="paused-campaign",
                limit=10,
                offset=0,
            )
        )
        self.assertEqual(narrow.total, 1)
        self.assertEqual(len(narrow.items), 1)
        self.assertEqual(narrow.items[0].name, "paused-campaign")

        broad_first = CampaignListResponse.model_validate(
            list_campaigns(
                status=None, device_id=None, liquid_id=None, strategy_name=None, search="campaign", limit=2, offset=0
            )
        )
        broad_second = CampaignListResponse.model_validate(
            list_campaigns(
                status=None, device_id=None, liquid_id=None, strategy_name=None, search="campaign", limit=2, offset=2
            )
        )
        self.assertEqual(broad_first.total, broad_second.total)
        self.assertGreaterEqual(broad_first.total, 4)
        self.assertEqual(len(broad_first.items), 2)
        self.assertEqual(len(broad_second.items), 2)
        first_ids = {item.campaign_id for item in broad_first.items}
        second_ids = {item.campaign_id for item in broad_second.items}
        self.assertTrue(first_ids.isdisjoint(second_ids))

    def test_campaign_list_surfaces_non_active_next_actions(self):
        app = self.make_app()
        list_campaigns = self.get_endpoint(app, "/v1/campaigns", "GET")

        for status in ("draft", "stopped", "failed"):
            with self.subTest(status=status):
                response = CampaignListResponse.model_validate(
                    list_campaigns(
                        status=status,
                        device_id=None,
                        liquid_id=None,
                        strategy_name=None,
                        search=None,
                        limit=None,
                        offset=0,
                    )
                )
                self.assertEqual(len(response.items), 1)
                self.assertEqual(response.items[0].status, status)
                self.assertEqual(response.items[0].next_action, status)

    def test_timeline_and_results_summary_expose_computed_metrics(self):
        app = self.make_app()
        get_timeline = self.get_endpoint(app, "/v1/campaigns/{campaign_id}/timeline", "GET")
        get_results = self.get_endpoint(app, "/v1/campaigns/{campaign_id}/results-summary", "GET")

        timeline_response = CampaignTimelineResponse.model_validate(get_timeline(1))
        self.assertEqual(len(timeline_response.items), 1)
        self.assertEqual(timeline_response.items[0].suggestions_total, 2)
        self.assertEqual(timeline_response.items[0].suggestions_complete, 1)
        self.assertEqual(timeline_response.items[0].items[0].mean_volume_ul, 101.0)
        self.assertEqual(timeline_response.items[0].items[0].replicate_count, 1)

        results_response = CampaignResultsSummaryResponse.model_validate(get_results(1))
        self.assertEqual(results_response.suggestions_total, 2)
        self.assertEqual(results_response.suggestions_complete, 1)
        self.assertEqual(results_response.best_suggestion["suggestion_id"], 11)
        self.assertAlmostEqual(results_response.targets[0].mean_error_abs_ul, 1.0)

    def test_analysis_methods_and_campaign_suggestions_are_ui_ready(self):
        app = self.make_app()
        list_methods = self.get_endpoint(app, "/v1/analysis-methods", "GET")
        list_suggestions = self.get_endpoint(app, "/v1/campaigns/{campaign_id}/suggestions", "GET")

        methods_response = AnalysisMethodListResponse.model_validate(list_methods())
        self.assertGreaterEqual(len(methods_response.items), 3)
        self.assertEqual(methods_response.items[0].key, "identity")
        self.assertTrue(methods_response.items[1].config_defaults)

        suggestions_response = CampaignSuggestionsResponse.model_validate(
            list_suggestions(campaign_id=1, stage_name=None, stage_round=None, status=None)
        )
        self.assertEqual(len(suggestions_response.items), 2)
        first_item = suggestions_response.items[0]
        self.assertEqual(first_item.params["flow_rate_aspirate"], 120.0)
        self.assertEqual(first_item.completion.raw_result_count, 1)
        self.assertTrue(first_item.completion.is_complete)
        self.assertEqual(first_item.mean_volume_ul, 101.0)
        self.assertEqual(first_item.replicate_count, 1)

    def test_resume_and_device_extensions_support_ui_controls(self):
        app = self.make_app()
        resume_campaign = self.get_endpoint(app, "/v1/campaigns/{campaign_id}/resume", "POST")
        list_devices = self.get_endpoint(app, "/v1/devices", "GET")

        resume_response = resume_campaign(2)
        self.assertEqual(resume_response["status"], "active")
        self.assertEqual(resume_response["current_stage_round"], 1)

        devices_response = DeviceListResponse.model_validate(
            list_devices(device_type=None, include_active_campaign_summary=True)
        )
        self.assertIsNotNone(devices_response.items[0].active_campaign)
        self.assertEqual(devices_response.items[0].active_campaign.campaign_id, 1)

        devices_with_deck = DeviceListResponse.model_validate(
            list_devices(device_type=None, include_active_campaign_summary=True, include_deck_status=True)
        )
        self.assertEqual(devices_with_deck.items[0].deck_status.link_status, "linked")
        self.assertEqual(devices_with_deck.items[0].deck_status.locations[0].location_code, "A1")
        self.assertEqual(devices_with_deck.items[1].deck_status.link_status, "legacy_device_missing")

    def test_device_log_endpoints_list_and_create(self):
        app = self.make_app()
        list_logs = self.get_endpoint(app, "/v1/devices/{device_id}/logs", "GET")
        create_log = self.get_endpoint(app, "/v1/devices/{device_id}/logs", "POST")

        list_response = DeviceLogListResponse.model_validate(list_logs(1, log_level=None, limit=50))
        self.assertEqual(len(list_response.items), 1)
        self.assertEqual(list_response.items[0].message, "device online")

        created = DeviceLogResponse.model_validate(
            create_log(1, DeviceLogCreate(log_level="warning", message="tip occlusion", context_json={"well": "A1"}))
        )
        self.assertEqual(created.device_id, 1)
        self.assertEqual(created.log_level, "warning")

        list_response = DeviceLogListResponse.model_validate(list_logs(1, log_level=None, limit=50))
        self.assertEqual(len(list_response.items), 2)


if __name__ == "__main__":
    unittest.main()
