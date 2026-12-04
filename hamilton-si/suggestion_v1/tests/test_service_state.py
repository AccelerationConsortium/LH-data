import unittest
from unittest.mock import patch

from suggestion_v1.optimizers.registry import OptimizerRegistry
from suggestion_v1.service import SuggestionService
from suggestion_v1.strategies.multi_target_bayesian_verified import MultiTargetBayesianVerifiedStrategy
from suggestion_v1.strategies.registry import StrategyRegistry
from suggestion_v1.strategies.screening_then_bayesian import ScreeningThenBayesianStrategy


class FakeRepository:
    def __init__(self, campaign, suggestions, analyzed_results, *, device=None):
        self._campaign = dict(campaign)
        self._suggestions = {item["suggestion_id"]: dict(item) for item in suggestions}
        self._analyzed_results = {key: list(value) for key, value in analyzed_results.items()}
        self._device = dict(device or {"device_id": campaign.get("device_id", 0), "parameter_schema": {}})
        self._next_suggestion_id = max(self._suggestions, default=0) + 1

    def get_campaign(self, campaign_id):
        if campaign_id != self._campaign["campaign_id"]:
            raise KeyError(campaign_id)
        return dict(self._campaign)

    def list_campaign_suggestions(self, campaign_id, stage_name=None, stage_round=None, status=None, target_index=None):
        items = []
        for item in self._suggestions.values():
            if item["campaign_id"] != campaign_id:
                continue
            if stage_name is not None and item["stage_name"] != stage_name:
                continue
            if stage_round is not None and item["stage_round"] != stage_round:
                continue
            if target_index is not None and item["target_index"] != target_index:
                continue
            if status is not None and item["status"] != status:
                continue
            items.append(dict(item))
        return items

    def get_round_suggestions(self, campaign_id, stage_name, stage_round, target_index=None):
        return self.list_campaign_suggestions(
            campaign_id,
            stage_name=stage_name,
            stage_round=stage_round,
            target_index=target_index,
        )

    def get_device(self, device_id):
        if device_id != self._device["device_id"]:
            raise KeyError(device_id)
        return dict(self._device)

    def get_active_campaign_for_device(self, device_id):
        if self._campaign["status"] != "active" or self._campaign["device_id"] != device_id:
            return None
        return dict(self._campaign)

    def update_campaign_progress(
        self,
        campaign_id,
        *,
        status=None,
        current_stage_name=None,
        current_stage_round=None,
        state_json=None,
        completed=False,
    ):
        if campaign_id != self._campaign["campaign_id"]:
            raise KeyError(campaign_id)
        if status is not None:
            self._campaign["status"] = status
        if current_stage_name is not None:
            self._campaign["current_stage_name"] = current_stage_name
        if current_stage_round is not None:
            self._campaign["current_stage_round"] = current_stage_round
        if state_json is not None:
            self._campaign["state_json"] = state_json
        self._campaign["updated_by_progress"] = {
            "status": status,
            "current_stage_name": current_stage_name,
            "current_stage_round": current_stage_round,
            "state_json": state_json,
            "completed": completed,
        }

    def generate_round_if_missing(self, campaign_id, stage_name, stage_round, suggestions, target_index=None):
        existing = self.get_round_suggestions(
            campaign_id,
            stage_name,
            stage_round,
            target_index=target_index,
        )
        if existing:
            return existing
        created = []
        for suggestion in suggestions:
            item = {
                "suggestion_id": self._next_suggestion_id,
                "campaign_id": campaign_id,
                "stage_name": stage_name,
                "stage_round": stage_round,
                "target_index": suggestion["fixed_context"]["target_index"],
                "target_volume_ul": suggestion["fixed_context"]["target_volume_ul"],
                "fixed_context": dict(suggestion["fixed_context"]),
                "metadata_json": dict(suggestion.get("metadata_json", {})),
                "params": dict(suggestion["params"]),
                "suggestor_type": suggestion["suggestor_type"],
                "result_requirements": dict(suggestion["result_requirements"]),
                "status": "available",
            }
            self._suggestions[self._next_suggestion_id] = item
            created.append(dict(item))
            self._next_suggestion_id += 1
        return created

    def get_suggestion(self, suggestion_id):
        return dict(self._suggestions[suggestion_id])

    def list_raw_results(self, suggestion_id):
        return []

    def list_analyzed_results(self, suggestion_id):
        return list(self._analyzed_results.get(suggestion_id, []))


class CampaignStateTests(unittest.TestCase):
    def test_completed_campaign_preserves_optimizer_state(self):
        strategy = ScreeningThenBayesianStrategy()
        strategy_registry = StrategyRegistry([strategy])
        optimizer_registry = OptimizerRegistry([])
        strategy.bind_optimizer_registry(optimizer_registry)

        state = strategy.initial_state({"target_volume_ul": 100.0})
        state["strategy_state"] = {
            "screening": {"completed_rounds": 1},
            "bayesian": {"completed_rounds": 1},
        }
        state["stop_reason"] = "bayesian_converged"
        state["optimizers"] = {
            "ax": {
                "optimizer_key": "ax",
                "progress": {"trial_count": 3, "current_node": "GenerationStep_0_Sobol"},
            }
        }

        campaign = {
            "campaign_id": 1,
            "status": "completed",
            "strategy_name": "screening_then_bayesian",
            "objective_config": {"target_volume_ul": 100.0},
            "override_config": {"optimizer.key": "ax"},
            "state_json": state,
            "current_stage_name": "bayesian",
            "current_stage_round": 1,
        }
        suggestions = [
            {
                "suggestion_id": 10,
                "campaign_id": 1,
                "stage_name": "bayesian",
                "stage_round": 1,
                "target_index": 0,
                "target_volume_ul": 100.0,
                "fixed_context": {"target_index": 0, "target_volume_ul": 100.0},
                "params": {"x": 1.0},
                "suggestor_type": "ax_multi_objective",
                "result_requirements": {"required_metrics": ["volume_ul", "elapsed_s"], "replicates": 1},
                "status": "closed",
            }
        ]
        analyzed_results = {
            10: [
                {"metric": "volume_ul", "value": 100.0, "accepted": True, "replicate_index": 1},
                {"metric": "elapsed_s", "value": 17.0, "accepted": True, "replicate_index": 1},
            ]
        }
        service = SuggestionService(
            repository=FakeRepository(campaign, suggestions, analyzed_results),
            strategy_registry=strategy_registry,
            optimizer_registry=optimizer_registry,
        )

        response = service.get_campaign_state(1)

        self.assertEqual(response["status"], "completed")
        self.assertEqual(response["optimizer_key"], "ax")
        self.assertEqual(response["optimizer_status"], {"trial_count": 3, "current_node": "GenerationStep_0_Sobol"})
        self.assertEqual(response["next_action"], "campaign_complete")

    def test_non_active_non_paused_campaigns_surface_status_next_action(self):
        strategy = ScreeningThenBayesianStrategy()
        strategy_registry = StrategyRegistry([strategy])
        optimizer_registry = OptimizerRegistry([])
        strategy.bind_optimizer_registry(optimizer_registry)

        service = SuggestionService(
            repository=FakeRepository(
                {
                    "campaign_id": 2,
                    "status": "draft",
                    "strategy_name": "screening_then_bayesian",
                    "objective_config": {"target_volume_ul": 100.0},
                    "override_config": {},
                    "state_json": strategy.initial_state({"target_volume_ul": 100.0}),
                    "current_stage_name": None,
                    "current_stage_round": 1,
                },
                [],
                {},
            ),
            strategy_registry=strategy_registry,
            optimizer_registry=optimizer_registry,
        )

        for status in ("draft", "stopped", "failed"):
            with self.subTest(status=status):
                service.repository._campaign["status"] = status
                response = service.get_campaign_state(2)
                self.assertEqual(response["status"], status)
                self.assertEqual(response["next_action"], status)

    def test_multitarget_state_ignores_previous_target_round_collision(self):
        strategy = MultiTargetBayesianVerifiedStrategy()
        strategy_registry = StrategyRegistry([strategy])
        optimizer_registry = OptimizerRegistry([])
        strategy.bind_optimizer_registry(optimizer_registry)

        state = strategy.initial_state({"target_volumes_ul": [100.0, 60.0, 30.0]})
        state["current_target_index"] = 1
        state["current_target_volume_ul"] = 60.0
        campaign = {
            "campaign_id": 11,
            "device_id": 3,
            "status": "active",
            "strategy_name": "multi_target_bayesian_verified",
            "objective_config": {"target_volumes_ul": [100.0, 60.0, 30.0]},
            "override_config": {"optimizer.key": "ax"},
            "state_json": state,
            "current_stage_name": "bayesian_explore",
            "current_stage_round": 1,
        }
        suggestions = [
            {
                "suggestion_id": 160,
                "campaign_id": 11,
                "stage_name": "bayesian_explore",
                "stage_round": 1,
                "target_index": 0,
                "target_volume_ul": 100.0,
                "fixed_context": {"target_index": 0, "target_volume_ul": 100.0},
                "params": {"flow_rate_aspirate": 100.0, "overaspirate_vol": 2.0, "blowout_vol": 1.0},
                "suggestor_type": "ax_multi_objective",
                "result_requirements": {"required_metrics": ["volume_ul", "elapsed_s"], "replicates": 1},
                "status": "closed",
            }
        ]
        analyzed_results = {
            160: [
                {"metric": "volume_ul", "value": 100.0, "accepted": True, "replicate_index": 1},
                {"metric": "elapsed_s", "value": 17.0, "accepted": True, "replicate_index": 1},
            ]
        }
        service = SuggestionService(
            repository=FakeRepository(campaign, suggestions, analyzed_results),
            strategy_registry=strategy_registry,
            optimizer_registry=optimizer_registry,
        )

        response = service.get_campaign_state(11)

        self.assertEqual(response["status"], "active")
        self.assertEqual(response["current_target_index"], 1)
        self.assertEqual(response["round_completion"], {"suggestions_total": 0, "suggestions_complete": 0})
        self.assertEqual(response["next_action"], "generate_or_return_suggestions")

    def test_request_suggestions_generates_new_round_for_new_target(self):
        strategy = MultiTargetBayesianVerifiedStrategy()
        strategy_registry = StrategyRegistry([strategy])
        optimizer_registry = OptimizerRegistry([])
        strategy.bind_optimizer_registry(optimizer_registry)

        state = strategy.initial_state({"target_volumes_ul": [100.0, 60.0, 30.0]})
        state["current_target_index"] = 1
        state["current_target_volume_ul"] = 60.0
        state["accepted_candidates_by_target"] = {
            "0": {
                "params": {
                    "flow_rate_aspirate": 125.0,
                    "overaspirate_vol": 4.0,
                    "blowout_vol": 1.0,
                }
            }
        }
        campaign = {
            "campaign_id": 12,
            "device_id": 3,
            "status": "active",
            "strategy_name": "multi_target_bayesian_verified",
            "objective_config": {"target_volumes_ul": [100.0, 60.0, 30.0]},
            "override_config": {"optimizer.key": "ax"},
            "state_json": state,
            "current_stage_name": "bayesian_explore",
            "current_stage_round": 1,
        }
        suggestions = [
            {
                "suggestion_id": 170,
                "campaign_id": 12,
                "stage_name": "bayesian_explore",
                "stage_round": 1,
                "target_index": 0,
                "target_volume_ul": 100.0,
                "fixed_context": {"target_index": 0, "target_volume_ul": 100.0},
                "params": {"flow_rate_aspirate": 100.0, "overaspirate_vol": 2.0, "blowout_vol": 1.0},
                "suggestor_type": "ax_multi_objective",
                "result_requirements": {"required_metrics": ["volume_ul", "elapsed_s"], "replicates": 1},
                "status": "closed",
            }
        ]
        device = {
            "device_id": 3,
            "parameter_schema": {
                "flow_rate_aspirate": {"type": "float", "min": 1, "max": 500, "round_to": 0.1},
                "overaspirate_vol": {"type": "float", "min": 0, "max": 20, "round_to": 0.1},
                "blowout_vol": {"type": "float", "min": 0, "max": 10, "round_to": 0.1},
            },
        }
        repo = FakeRepository(campaign, suggestions, {}, device=device)
        service = SuggestionService(
            repository=repo,
            strategy_registry=strategy_registry,
            optimizer_registry=optimizer_registry,
        )

        generated = [
            {
                "params": {"flow_rate_aspirate": 125.0, "overaspirate_vol": 4.5, "blowout_vol": 1.0},
                "fixed_context": {"target_index": 1, "target_volume_ul": 60.0},
                "suggestor_type": "ax_single_objective",
                "result_requirements": {"replicates": 1, "required_metrics": ["volume_ul", "elapsed_s"]},
            }
        ]
        with patch.object(strategy, "generate_round", return_value=generated):
            response = service.request_suggestions(3)

        self.assertEqual(response["campaign_id"], 12)
        self.assertEqual(len(response["suggestions"]), 1)
        self.assertEqual(response["suggestions"][0]["target_index"], 1)
        self.assertEqual(response["suggestions"][0]["fixed_context"]["target_volume_ul"], 60.0)

    def test_request_suggestions_heals_stale_campaign_pointer_to_latest_available_round(self):
        strategy = ScreeningThenBayesianStrategy()
        strategy_registry = StrategyRegistry([strategy])
        optimizer_registry = OptimizerRegistry([])
        strategy.bind_optimizer_registry(optimizer_registry)

        state = strategy.initial_state({"target_volume_ul": 100.0})
        state["strategy_state"] = {
            "screening": {"completed_rounds": 1},
            "bayesian": {"completed_rounds": 0},
        }
        campaign = {
            "campaign_id": 13,
            "device_id": 3,
            "status": "active",
            "strategy_name": "screening_then_bayesian",
            "objective_config": {"target_volume_ul": 100.0},
            "override_config": {"optimizer.key": "ax"},
            "state_json": state,
            "current_stage_name": "screening",
            "current_stage_round": 1,
        }
        suggestions = [
            {
                "suggestion_id": 180,
                "campaign_id": 13,
                "stage_name": "screening",
                "stage_round": 1,
                "target_index": 0,
                "target_volume_ul": 100.0,
                "fixed_context": {"target_index": 0, "target_volume_ul": 100.0},
                "metadata_json": {},
                "params": {"flow_rate_aspirate": 100.0},
                "suggestor_type": "ax_multi_objective",
                "result_requirements": {"required_metrics": ["volume_ul", "elapsed_s"], "replicates": 1},
                "status": "closed",
            },
            {
                "suggestion_id": 181,
                "campaign_id": 13,
                "stage_name": "bayesian",
                "stage_round": 1,
                "target_index": 0,
                "target_volume_ul": 100.0,
                "fixed_context": {"target_index": 0, "target_volume_ul": 100.0},
                "metadata_json": {},
                "params": {"flow_rate_aspirate": 110.0},
                "suggestor_type": "ax_multi_objective",
                "result_requirements": {"required_metrics": ["volume_ul", "elapsed_s"], "replicates": 1},
                "status": "available",
            },
            {
                "suggestion_id": 182,
                "campaign_id": 13,
                "stage_name": "bayesian",
                "stage_round": 1,
                "target_index": 0,
                "target_volume_ul": 100.0,
                "fixed_context": {"target_index": 0, "target_volume_ul": 100.0},
                "metadata_json": {},
                "params": {"flow_rate_aspirate": 120.0},
                "suggestor_type": "ax_multi_objective",
                "result_requirements": {"required_metrics": ["volume_ul", "elapsed_s"], "replicates": 1},
                "status": "available",
            },
        ]
        repo = FakeRepository(campaign, suggestions, {})
        service = SuggestionService(
            repository=repo,
            strategy_registry=strategy_registry,
            optimizer_registry=optimizer_registry,
        )

        response = service.request_suggestions(3)

        self.assertEqual(response["campaign_id"], 13)
        self.assertEqual(response["stage_name"], "bayesian")
        self.assertEqual(response["stage_round"], 1)
        self.assertEqual([item["suggestion_id"] for item in response["suggestions"]], [181, 182])
        self.assertEqual(repo._campaign["current_stage_name"], "bayesian")
        self.assertEqual(repo._campaign["current_stage_round"], 1)


if __name__ == "__main__":
    unittest.main()
