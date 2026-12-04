import unittest
from unittest.mock import patch

from suggestion_v1.strategies.budgeted_bo_mcp_verification import BudgetedBoMcpVerificationStrategy


class BudgetedBoMcpVerificationStrategyTests(unittest.TestCase):
    def setUp(self):
        self.strategy = BudgetedBoMcpVerificationStrategy()
        self.schema = {
            "flow_rate_aspirate": {"type": "float", "min": 1, "max": 500, "round_to": 0.1},
            "overaspirate_vol": {"type": "float", "min": 0, "max": 20, "round_to": 0.1},
        }
        self.objective = {"target_volume_ul": 100.0}

    def test_sobol_stage_uses_bo_mcp_batch_size_and_remote_config(self):
        state = self.strategy.initial_state(self.objective)
        with patch.object(
            self.strategy,
            "generate_optimizer_suggestions",
            return_value=[
                {
                    "params": {"flow_rate_aspirate": 100.0, "overaspirate_vol": 2.0},
                    "fixed_context": {"target_index": 0, "target_volume_ul": 100.0},
                    "suggestor_type": "bo_mcp_multi_objective",
                    "result_requirements": {"replicates": 1, "required_metrics": ["volume_ul", "elapsed_s"]},
                }
            ]
            * 8,
        ) as mock_generate:
            suggestions = self.strategy.generate_round(
                stage_name="sobol",
                stage_round=1,
                parameter_schema=self.schema,
                objective_config=self.objective,
                override_config={
                    "budget.quadrant": "Q1",
                    "budget.plate_id": "plate-1",
                    "bo_mcp.remote_campaign_id": "remote-campaign",
                    "bo_mcp.sse_url": "http://mcp:8001/sse",
                    "bo_mcp.owner_id": "owner-1",
                },
                state_json=state,
                history=[],
            )
        self.assertEqual(len(suggestions), 8)
        self.assertEqual(mock_generate.call_args.kwargs["batch_size"], 8)
        self.assertEqual(mock_generate.call_args.kwargs["optimizer_config"]["objective_mode"], "multi")
        self.assertEqual(mock_generate.call_args.kwargs["optimizer_config"]["remote_campaign_id"], "remote-campaign")
        self.assertEqual(mock_generate.call_args.kwargs["optimizer_config"]["sse_url"], "http://mcp:8001/sse")
        self.assertEqual([item["metadata_json"]["well"] for item in suggestions], ["A1", "C1", "E1", "G1", "I1", "K1", "M1", "O1"])

    def test_optimizer_slot_is_shared_across_budgeted_bo_mcp_rounds(self):
        state = self.strategy.initial_state(self.objective)
        sobol_slot = self.strategy.resolve_optimizer_state_slot(
            optimizer_key="bo_mcp",
            stage_name="sobol",
            stage_round=1,
            objective_config=self.objective,
            override_config={},
            state_json=state,
            history=[],
        )
        bayesian_slot = self.strategy.resolve_optimizer_state_slot(
            optimizer_key="bo_mcp",
            stage_name="bayesian",
            stage_round=1,
            objective_config=self.objective,
            override_config={},
            state_json=state,
            history=[],
        )
        self.assertEqual(sobol_slot, bayesian_slot)
        self.assertEqual(sobol_slot, "bo_mcp:budgeted:target:0:multi")

    def test_descriptor_uses_budget_hints_without_bo_mcp_round_size(self):
        descriptor = self.strategy.descriptor()
        hint_keys = {item["key"] for item in descriptor["override_config_hints"]}
        self.assertIn("budget.batch_size", hint_keys)
        self.assertIn("verification.top_k", hint_keys)
        self.assertIn("bo_mcp.sse_url", hint_keys)
        self.assertNotIn("bo_mcp.round_size", hint_keys)
        self.assertNotIn("bo_mcp.round_size", descriptor["override_config_defaults"])


if __name__ == "__main__":
    unittest.main()
