import unittest
from unittest.mock import patch

from suggestion_v1.optimizers.registry import OptimizerRegistry
from suggestion_v1.service import SuggestionService
from suggestion_v1.strategies.manual_input import ManualInputStrategy
from suggestion_v1.strategies.registry import StrategyRegistry

from suggestion_v1.tests.test_service_state import FakeRepository


def _make_manual_campaign(*, target_volumes_ul=None, target_volume_ul=100.0):
    strategy = ManualInputStrategy()
    if target_volumes_ul is not None:
        objective = {"target_volumes_ul": list(target_volumes_ul)}
    else:
        objective = {"target_volume_ul": float(target_volume_ul)}
    state = strategy.initial_state(objective)
    campaign = {
        "campaign_id": 51,
        "device_id": 7,
        "status": "active",
        "strategy_name": "manual_input",
        "objective_config": objective,
        "override_config": {},
        "state_json": state,
        "metadata_json": {},
        "current_stage_name": "manual",
        "current_stage_round": 1,
        "updated_at": None,
    }
    device = {
        "device_id": 7,
        "parameter_schema": {
            "flow_rate_aspirate": {"type": "float", "min": 1, "max": 500, "round_to": 0.1},
            "overaspirate_vol": {"type": "float", "min": 0, "max": 20, "round_to": 0.1},
        },
    }
    return strategy, campaign, device


def _build_service(strategy, campaign, device, suggestions=None, analyzed_results=None):
    strategy_registry = StrategyRegistry([strategy])
    optimizer_registry = OptimizerRegistry([])
    strategy.bind_optimizer_registry(optimizer_registry)
    repo = FakeRepository(
        campaign,
        suggestions or [],
        analyzed_results or {},
        device=device,
    )
    return SuggestionService(
        repository=repo,
        strategy_registry=strategy_registry,
        optimizer_registry=optimizer_registry,
    ), repo


def _suggestion_detail(suggestion_id, *, target_volume_ul=100.0, stage_round=1):
    return {
        "suggestion_id": suggestion_id,
        "campaign_id": 51,
        "stage_name": "manual",
        "stage_round": stage_round,
        "target_index": 0,
        "target_volume_ul": target_volume_ul,
        "fixed_context": {"target_index": 0, "target_volume_ul": target_volume_ul},
        "metadata_json": {},
        "params": {"flow_rate_aspirate": 100.0, "overaspirate_vol": 2.0},
        "suggestor_type": "manual",
        "status": "closed",
        "result_requirements": {"required_metrics": ["volume_ul", "elapsed_s"], "replicates": 1},
        "analyzed_results": [
            {"metric": "volume_ul", "value": target_volume_ul + 0.5, "accepted": True, "replicate_index": 1},
            {"metric": "elapsed_s", "value": 18.0, "accepted": True, "replicate_index": 1},
        ],
        "completion": {"is_complete": True, "required_metrics_satisfied": True, "raw_result_count": 2},
    }


class ManualInputStrategyTests(unittest.TestCase):
    def test_generate_round_always_returns_empty(self):
        strategy, campaign, _device = _make_manual_campaign()
        result = strategy.generate_round(
            stage_name="manual",
            stage_round=1,
            parameter_schema={},
            objective_config=campaign["objective_config"],
            override_config={},
            state_json=campaign["state_json"],
            history=[],
        )
        self.assertEqual(result, [])

    def test_initial_state_marks_awaiting_manual_input(self):
        strategy = ManualInputStrategy()
        state = strategy.initial_state({"target_volume_ul": 100.0})
        self.assertEqual(state["manual"]["next_progression"], "next_round")
        self.assertTrue(state["manual"]["awaiting_suggestions"])
        self.assertIn("manual", state["strategy_state"])

    def test_on_round_complete_default_advances_to_next_round(self):
        strategy, campaign, _device = _make_manual_campaign()
        transition = strategy.on_round_complete(
            campaign=campaign,
            stage_name="manual",
            stage_round=1,
            suggestion_details=[_suggestion_detail(101)],
        )
        self.assertEqual(transition.action, "next_round")
        self.assertEqual(transition.stage_name, "manual")
        self.assertEqual(transition.stage_round, 2)
        self.assertEqual(transition.state_json["manual"]["next_progression"], "next_round")

    def test_on_round_complete_complete_action_finishes_campaign(self):
        strategy, campaign, _device = _make_manual_campaign()
        campaign["state_json"]["manual"]["next_progression"] = "complete"
        transition = strategy.on_round_complete(
            campaign=campaign,
            stage_name="manual",
            stage_round=1,
            suggestion_details=[_suggestion_detail(101)],
        )
        self.assertEqual(transition.action, "complete")
        self.assertEqual(transition.state_json["stop_reason"], "manual_complete")

    def test_on_round_complete_stop_action_returns_stop_transition(self):
        strategy, campaign, _device = _make_manual_campaign()
        campaign["state_json"]["manual"]["next_progression"] = "stop"
        campaign["state_json"]["manual"]["stop_reason"] = "operator_abort"
        transition = strategy.on_round_complete(
            campaign=campaign,
            stage_name="manual",
            stage_round=1,
            suggestion_details=[_suggestion_detail(101)],
        )
        self.assertEqual(transition.action, "stop")
        self.assertEqual(transition.state_json["stop_reason"], "operator_abort")

    def test_on_round_complete_advance_target_moves_to_next_target(self):
        strategy, campaign, _device = _make_manual_campaign(target_volumes_ul=[100.0, 60.0])
        campaign["state_json"]["manual"]["next_progression"] = "advance_target"
        transition = strategy.on_round_complete(
            campaign=campaign,
            stage_name="manual",
            stage_round=1,
            suggestion_details=[_suggestion_detail(101)],
        )
        self.assertEqual(transition.action, "advance_stage")
        self.assertEqual(transition.stage_name, "manual")
        self.assertEqual(transition.stage_round, 1)
        self.assertEqual(transition.state_json["current_target_index"], 1)
        self.assertEqual(transition.state_json["current_target_volume_ul"], 60.0)

    def test_on_round_complete_advance_target_on_last_target_completes(self):
        strategy, campaign, _device = _make_manual_campaign(target_volumes_ul=[100.0])
        campaign["state_json"]["manual"]["next_progression"] = "advance_target"
        transition = strategy.on_round_complete(
            campaign=campaign,
            stage_name="manual",
            stage_round=1,
            suggestion_details=[_suggestion_detail(101)],
        )
        self.assertEqual(transition.action, "complete")

    def test_descriptor_advertises_manual_stage_and_no_optimizer(self):
        descriptor = ManualInputStrategy().descriptor()
        self.assertEqual(descriptor["key"], "manual_input")
        self.assertIsNone(descriptor["default_optimizer_key"])
        self.assertEqual(descriptor["optimizer_stages"], [])
        self.assertIn("manual", descriptor["supported_stages"])
        keys = {hint["key"] for hint in descriptor["override_config_hints"]}
        self.assertIn("manual.default_suggestor_type", keys)


class ManualInputServiceTests(unittest.TestCase):
    def test_submit_manual_suggestions_inserts_items_for_current_round(self):
        strategy, campaign, device = _make_manual_campaign()
        service, repo = _build_service(strategy, campaign, device)

        response = service.submit_manual_suggestions(
            51,
            {
                "suggestions": [
                    {"params": {"flow_rate_aspirate": 120.0, "overaspirate_vol": 1.5}},
                    {"params": {"flow_rate_aspirate": 140.0, "overaspirate_vol": 2.5}},
                ]
            },
        )
        self.assertEqual(response["stage_name"], "manual")
        self.assertEqual(response["stage_round"], 1)
        self.assertEqual(response["target_index"], 0)
        self.assertEqual(len(response["suggestions"]), 2)
        stored = repo.list_campaign_suggestions(51, stage_name="manual", stage_round=1)
        self.assertEqual(len(stored), 2)
        for item in stored:
            self.assertEqual(item["suggestor_type"], "manual")
            self.assertEqual(item["target_volume_ul"], 100.0)
            self.assertEqual(item["target_index"], 0)
            self.assertEqual(item["metadata_json"]["source"], "manual")

    def test_submit_manual_suggestions_validates_params_against_schema(self):
        strategy, campaign, device = _make_manual_campaign()
        service, _repo = _build_service(strategy, campaign, device)

        with self.assertRaises(Exception):
            service.submit_manual_suggestions(
                51,
                {"suggestions": [{"params": {"flow_rate_aspirate": 9999.0, "overaspirate_vol": 1.0}}]},
            )

    def test_submit_manual_suggestions_rejects_non_manual_strategy(self):
        strategy, campaign, device = _make_manual_campaign()
        campaign["strategy_name"] = "screening_then_bayesian"
        from suggestion_v1.strategies.screening_then_bayesian import ScreeningThenBayesianStrategy

        screening = ScreeningThenBayesianStrategy()
        strategy_registry = StrategyRegistry([strategy, screening])
        optimizer_registry = OptimizerRegistry([])
        strategy.bind_optimizer_registry(optimizer_registry)
        screening.bind_optimizer_registry(optimizer_registry)
        repo = FakeRepository(campaign, [], {}, device=device)
        service = SuggestionService(
            repository=repo,
            strategy_registry=strategy_registry,
            optimizer_registry=optimizer_registry,
        )

        with self.assertRaises(ValueError):
            service.submit_manual_suggestions(51, {"suggestions": [{"params": {"flow_rate_aspirate": 100.0, "overaspirate_vol": 1.0}}]})

    def test_submit_manual_suggestions_rejects_inactive_campaign(self):
        strategy, campaign, device = _make_manual_campaign()
        campaign["status"] = "paused"
        service, _repo = _build_service(strategy, campaign, device)
        with self.assertRaises(ValueError):
            service.submit_manual_suggestions(
                51,
                {"suggestions": [{"params": {"flow_rate_aspirate": 100.0, "overaspirate_vol": 1.0}}]},
            )

    def test_submit_manual_suggestions_requires_non_empty_list(self):
        strategy, campaign, device = _make_manual_campaign()
        service, _repo = _build_service(strategy, campaign, device)
        with self.assertRaises(ValueError):
            service.submit_manual_suggestions(51, {"suggestions": []})

    def test_set_manual_progression_persists_action_to_state(self):
        strategy, campaign, device = _make_manual_campaign()
        service, repo = _build_service(strategy, campaign, device)
        response = service.set_manual_progression(51, {"action": "advance_target"})
        self.assertEqual(response["status"], "active")
        self.assertEqual(
            repo._campaign["state_json"]["manual"]["next_progression"],
            "advance_target",
        )

    def test_set_manual_progression_rejects_unknown_action(self):
        strategy, campaign, device = _make_manual_campaign()
        service, _repo = _build_service(strategy, campaign, device)
        with self.assertRaises(ValueError):
            service.set_manual_progression(51, {"action": "do_something_weird"})

    def test_set_manual_progression_with_stop_stores_reason(self):
        strategy, campaign, device = _make_manual_campaign()
        service, repo = _build_service(strategy, campaign, device)
        service.set_manual_progression(51, {"action": "stop", "reason": "operator_abort"})
        manual_state = repo._campaign["state_json"]["manual"]
        self.assertEqual(manual_state["next_progression"], "stop")
        self.assertEqual(manual_state["stop_reason"], "operator_abort")

    def test_next_action_reports_wait_for_manual_input_when_empty(self):
        strategy, campaign, device = _make_manual_campaign()
        service, _repo = _build_service(strategy, campaign, device)
        state_payload = service.get_campaign_state(51)
        self.assertEqual(state_payload["next_action"], "wait_for_manual_input")

    def test_request_suggestions_returns_manual_inserts(self):
        strategy, campaign, device = _make_manual_campaign()
        service, _repo = _build_service(strategy, campaign, device)

        service.submit_manual_suggestions(
            51,
            {"suggestions": [{"params": {"flow_rate_aspirate": 110.0, "overaspirate_vol": 1.0}}]},
        )

        with patch.object(strategy, "generate_round", return_value=[]):
            response = service.request_suggestions(7)
        self.assertEqual(response["campaign_id"], 51)
        self.assertEqual(len(response["suggestions"]), 1)
        self.assertEqual(response["stage_name"], "manual")
        self.assertEqual(response["stage_round"], 1)


if __name__ == "__main__":
    unittest.main()
