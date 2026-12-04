import unittest

from suggestion_v1.history import ensure_campaign_history
from suggestion_v1.models import StrategyDescriptorItem, StrategyListResponse
from suggestion_v1.registries import build_optimizer_registry, build_strategy_registry
from suggestion_v1.strategies.budgeted_bo_mcp_verification import BudgetedBoMcpVerificationStrategy
from suggestion_v1.strategies.budgeted_sobol_bayesian_verification import BudgetedSobolBayesianVerificationStrategy
from suggestion_v1.strategies.multi_target_bayesian_verified import MultiTargetBayesianVerifiedStrategy
from suggestion_v1.strategies.screening_then_bayesian import ScreeningThenBayesianStrategy


class HistoryAndRegistryTests(unittest.TestCase):
    def test_campaign_history_normalizes_suggestion_details(self):
        history = ensure_campaign_history(
            [
                {
                    "suggestion_id": 1,
                    "campaign_id": 11,
                    "stage_name": "bayesian",
                    "stage_round": 2,
                    "target_index": 0,
                    "target_volume_ul": 100.0,
                    "params": {"x": 1.5},
                    "fixed_context": {"target_index": 0, "target_volume_ul": 100.0},
                    "analyzed_results": [
                        {"metric": "volume_ul", "value": 100.5, "accepted": True, "replicate_index": 1},
                        {"metric": "elapsed_s", "value": 22.0, "accepted": True, "replicate_index": 1},
                    ],
                    "completion": {"is_complete": True},
                }
            ]
        )
        self.assertEqual(len(history), 1)
        observation = history.completed()[0]
        self.assertEqual(observation.suggestion_id, 1)
        self.assertEqual(observation.metric_values("volume_ul"), [100.5])
        self.assertTrue(observation.is_complete())

    def test_default_registries_expose_builtins(self):
        optimizer_registry = build_optimizer_registry()
        strategy_registry = build_strategy_registry(optimizer_registry)
        optimizer_keys = {item["key"] for item in optimizer_registry.list_descriptors()}
        strategy_keys = {item["key"] for item in strategy_registry.list_descriptors()}
        self.assertIn("ax", optimizer_keys)
        self.assertIn("bo_mcp", optimizer_keys)
        self.assertIn("budgeted_bo_mcp_verification", strategy_keys)
        self.assertIn("budgeted_sobol_bayesian_verification", strategy_keys)
        self.assertIn("bo_mcp_only", strategy_keys)
        self.assertIn("bo_mcp_target_matching", strategy_keys)
        self.assertIn("screening_then_bayesian", strategy_keys)
        self.assertIn("multi_target_bayesian_verified", strategy_keys)
        self.assertIn("percent_budget_multi_target_verified", strategy_keys)

    def test_strategy_descriptors_include_setup_metadata(self):
        screening = ScreeningThenBayesianStrategy().descriptor()
        budgeted = BudgetedSobolBayesianVerificationStrategy().descriptor()
        budgeted_bo_mcp = BudgetedBoMcpVerificationStrategy().descriptor()
        descriptors = [screening, budgeted, budgeted_bo_mcp]

        response = StrategyListResponse.model_validate({"items": descriptors})
        self.assertEqual(len(response.items), 3)

        screening_item = StrategyDescriptorItem.model_validate(screening)
        self.assertIn("seed_params", screening_item.objective_config_defaults)
        self.assertIn("objective.volume_weight", screening_item.override_config_defaults)
        self.assertIn("screening.round_size", {item.key for item in screening_item.override_config_hints})
        self.assertIn("bayesian.round_size", {item.key for item in screening_item.override_config_hints})

        budgeted_item = StrategyDescriptorItem.model_validate(budgeted)
        self.assertIn("budget.batch_size", budgeted_item.override_config_defaults)
        self.assertIn("budget.quadrant", {item.key for item in budgeted_item.override_config_hints})
        self.assertIn("budget.plate_id", {item.key for item in budgeted_item.override_config_hints})
        self.assertIn("verification.top_k", {item.key for item in budgeted_item.override_config_hints})
        self.assertIn("verification.duplicates_per_candidate", {item.key for item in budgeted_item.override_config_hints})

        budgeted_bo_mcp_item = StrategyDescriptorItem.model_validate(budgeted_bo_mcp)
        self.assertIn("budget.batch_size", budgeted_bo_mcp_item.override_config_defaults)
        self.assertIn("bo_mcp.sse_url", {item.key for item in budgeted_bo_mcp_item.override_config_hints})
        self.assertNotIn("bo_mcp.round_size", {item.key for item in budgeted_bo_mcp_item.override_config_hints})

    def test_multi_target_strategy_can_resolve_state_specific_optimizer_key(self):
        strategy = MultiTargetBayesianVerifiedStrategy()
        state = strategy.initial_state({"target_volumes_ul": [100.0, 50.0]})
        optimizer_key = strategy.resolve_optimizer_key(
            stage_name="bootstrap",
            stage_round=1,
            objective_config={"target_volumes_ul": [100.0, 50.0]},
            override_config={"bootstrap.multi.optimizer_key": "ax_explore", "optimizer.key": "ax"},
            state_json=state,
            history=[],
        )
        self.assertEqual(optimizer_key, "ax_explore")


if __name__ == "__main__":
    unittest.main()
