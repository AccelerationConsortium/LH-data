import unittest
from unittest.mock import patch

from suggestion_v1.strategies import (
    BayesianOnlyStrategy,
    BoMcpOnlyStrategy,
    BoMcpTargetMatchingStrategy,
    RandomAllParamsStrategy,
    ScreeningCalibrationBayesianStrategy,
    ScreeningCalibrationBayesianValidationStrategy,
    ScreeningThenBayesianStrategy,
)


class StrategyTests(unittest.TestCase):
    def setUp(self):
        self.schema = {
            "flow_rate_aspirate": {"type": "float", "min": 1, "max": 500, "round_to": 0.1},
            "overaspirate_vol": {"type": "float", "min": 0, "max": 20, "round_to": 0.1},
        }
        self.objective = {"target_volume_ul": 100}

    def test_screening_then_bayesian_generates_screening_round(self):
        strategy = ScreeningThenBayesianStrategy()
        suggestions = strategy.generate_round(
            stage_name="screening",
            stage_round=1,
            parameter_schema=self.schema,
            objective_config=self.objective,
            override_config={"screening.round_size": 4},
            state_json=strategy.initial_state(self.objective),
            history=[],
        )
        self.assertEqual(len(suggestions), 4)

    def test_default_stage_requirements_expect_volume_and_elapsed(self):
        strategy = ScreeningThenBayesianStrategy()
        requirements = strategy.stage_result_requirements("screening", {})
        self.assertEqual(requirements["required_metrics"], ["volume_ul", "elapsed_s"])

    def test_bayesian_only_starts_in_bayesian_stage(self):
        strategy = BayesianOnlyStrategy()
        self.assertEqual(strategy.initial_stage_name, "bayesian")
        self.assertEqual(strategy.next_target_initial_stage(1), "bayesian")

    def test_calibration_stage_emits_probe_pair(self):
        strategy = ScreeningCalibrationBayesianStrategy()
        suggestions = strategy.generate_round(
            stage_name="calibration",
            stage_round=1,
            parameter_schema=self.schema,
            objective_config=self.objective,
            override_config={"calibration.parameter_name": "overaspirate_vol"},
            state_json={"best_candidate": {"params": {"flow_rate_aspirate": 100, "overaspirate_vol": 4}}},
            history=[],
        )
        self.assertEqual(len(suggestions), 2)

    def test_bayesian_stage_uses_ax_generator(self):
        strategy = ScreeningThenBayesianStrategy()
        state = strategy.initial_state(self.objective)
        state["best_candidate"] = {"params": {"flow_rate_aspirate": 100, "overaspirate_vol": 4}}
        with patch.object(
            strategy,
            "generate_optimizer_suggestions",
            return_value=[
                {
                    "params": {"flow_rate_aspirate": 100, "overaspirate_vol": 4},
                    "fixed_context": {"target_index": 0, "target_volume_ul": 100.0},
                    "suggestor_type": "ax_multi_objective",
                    "result_requirements": {"replicates": 1, "required_metrics": ["volume_ul", "elapsed_s"]},
                }
            ],
        ) as mock_generate:
            suggestions = strategy.generate_round(
                stage_name="bayesian",
                stage_round=1,
                parameter_schema=self.schema,
                objective_config=self.objective,
                override_config={},
                state_json=state,
                history=[],
            )
        self.assertEqual(len(suggestions), 1)
        mock_generate.assert_called_once()

    def test_bayesian_only_uses_ax_generator(self):
        strategy = BayesianOnlyStrategy()
        state = strategy.initial_state(self.objective)
        with patch.object(
            strategy,
            "generate_optimizer_suggestions",
            return_value=[
                {
                    "params": {"flow_rate_aspirate": 100, "overaspirate_vol": 4},
                    "fixed_context": {"target_index": 0, "target_volume_ul": 100.0},
                    "suggestor_type": "ax_multi_objective",
                    "result_requirements": {"replicates": 1, "required_metrics": ["volume_ul", "elapsed_s"]},
                }
            ],
        ) as mock_generate:
            suggestions = strategy.generate_round(
                stage_name="bayesian",
                stage_round=1,
                parameter_schema=self.schema,
                objective_config=self.objective,
                override_config={},
                state_json=state,
                history=[],
            )
        self.assertEqual(len(suggestions), 1)
        mock_generate.assert_called_once()

    def test_bayesian_only_rejects_screening_stage(self):
        strategy = BayesianOnlyStrategy()
        with self.assertRaises(ValueError):
            strategy.generate_round(
                stage_name="screening",
                stage_round=1,
                parameter_schema=self.schema,
                objective_config=self.objective,
                override_config={},
                state_json=strategy.initial_state(self.objective),
                    history=[],
                )

    def test_bo_mcp_only_uses_target_scoped_bo_mcp_generator(self):
        strategy = BoMcpOnlyStrategy()
        state = strategy.initial_state({"target_volumes_ul": [100.0, 50.0]})
        history = [
            {
                "suggestion_id": 1,
                "campaign_id": 77,
                "stage_name": "bayesian",
                "stage_round": 1,
                "target_index": 1,
                "target_volume_ul": 50.0,
                "params": {"flow_rate_aspirate": 90, "overaspirate_vol": 3},
                "fixed_context": {"target_index": 1, "target_volume_ul": 50.0},
                "analyzed_results": [
                    {"metric": "volume_ul", "value": 49.5, "accepted": True, "replicate_index": 1},
                    {"metric": "elapsed_s", "value": 19.0, "accepted": True, "replicate_index": 1},
                ],
                "completion": {"is_complete": True},
            }
        ]
        with patch.object(
            strategy,
            "generate_optimizer_suggestions",
            return_value=[
                {
                    "params": {"flow_rate_aspirate": 100, "overaspirate_vol": 4},
                    "fixed_context": {"target_index": 0, "target_volume_ul": 100.0},
                    "suggestor_type": "bo_mcp_multi_objective",
                    "result_requirements": {"replicates": 1, "required_metrics": ["volume_ul", "elapsed_s"]},
                }
            ],
        ) as mock_generate:
            suggestions = strategy.generate_round(
                stage_name="bayesian",
                stage_round=1,
                parameter_schema=self.schema,
                objective_config={"target_volumes_ul": [100.0, 50.0]},
                override_config={
                    "bo_mcp.remote_campaign_id": "remote-campaign",
                    "bo_mcp.sse_url": "http://bo.example/sse",
                    "bo_mcp.owner_id": "owner-1",
                },
                state_json=state,
                history=history,
            )
        self.assertEqual(len(suggestions), 1)
        mock_generate.assert_called_once()
        called_history = mock_generate.call_args.kwargs["history"]
        self.assertEqual(len(called_history), 0)
        optimizer_config = mock_generate.call_args.kwargs["optimizer_config"]
        self.assertEqual(optimizer_config["remote_campaign_id"], "remote-campaign")
        self.assertEqual(optimizer_config["sse_url"], "http://bo.example/sse")
        self.assertEqual(
            mock_generate.call_args.kwargs["optimizer_config"]["objective_mode"],
            "multi",
        )

    def test_bo_mcp_target_matching_defaults_to_single_objective(self):
        strategy = BoMcpTargetMatchingStrategy()
        state = strategy.initial_state(self.objective)
        with patch.object(
            strategy,
            "generate_optimizer_suggestions",
            return_value=[
                {
                    "params": {"flow_rate_aspirate": 100, "overaspirate_vol": 4},
                    "fixed_context": {"target_index": 0, "target_volume_ul": 100.0},
                    "suggestor_type": "bo_mcp_single_objective",
                    "result_requirements": {"replicates": 1, "required_metrics": ["volume_ul", "elapsed_s"]},
                }
            ],
        ) as mock_generate:
            suggestions = strategy.generate_round(
                stage_name="bayesian",
                stage_round=1,
                parameter_schema=self.schema,
                objective_config=self.objective,
                override_config={
                    "bo_mcp.remote_campaign_id": "remote-campaign",
                    "bo_mcp.sse_url": "http://bo.example/sse",
                    "bo_mcp.owner_id": "owner-1",
                },
                state_json=state,
                history=[],
            )
        self.assertEqual(len(suggestions), 1)
        self.assertEqual(
            mock_generate.call_args.kwargs["optimizer_config"]["objective_mode"],
            "single",
        )

    def test_bayesian_stage_propagates_ax_failures(self):
        strategy = ScreeningThenBayesianStrategy()
        state = strategy.initial_state(self.objective)
        state["best_candidate"] = {"params": {"flow_rate_aspirate": 100, "overaspirate_vol": 4}}
        with patch.object(strategy, "generate_optimizer_suggestions", side_effect=RuntimeError("ax failed")):
            with self.assertRaises(RuntimeError):
                strategy.generate_round(
                    stage_name="bayesian",
                    stage_round=1,
                    parameter_schema=self.schema,
                    objective_config=self.objective,
                    override_config={},
                    state_json=state,
                    history=[],
                )

    def test_validation_stage_uses_best_candidate(self):
        strategy = ScreeningCalibrationBayesianValidationStrategy()
        suggestions = strategy.generate_round(
            stage_name="validation",
            stage_round=1,
            parameter_schema=self.schema,
            objective_config=self.objective,
            override_config={},
            state_json={"best_candidate": {"params": {"flow_rate_aspirate": 100, "overaspirate_vol": 4}}},
            history=[],
        )
        self.assertEqual(len(suggestions), 1)
        self.assertEqual(suggestions[0]["suggestor_type"], "validation_best_candidate")
        self.assertEqual(
            suggestions[0]["result_requirements"]["required_metrics"],
            ["volume_ul", "elapsed_s"],
        )

    def test_random_all_params_generates_random_screening_round(self):
        strategy = RandomAllParamsStrategy()
        suggestions = strategy.generate_round(
            stage_name="screening",
            stage_round=1,
            parameter_schema=self.schema,
            objective_config=self.objective,
            override_config={"random.round_size": 3, "random.seed": 123},
            state_json=strategy.initial_state(self.objective),
            history=[],
        )
        self.assertEqual(len(suggestions), 3)
        self.assertEqual(suggestions[0]["suggestor_type"], "random_all_params")
        self.assertEqual(suggestions[0]["fixed_context"]["target_volume_ul"], 100.0)
        for item in suggestions:
            self.assertGreaterEqual(item["params"]["flow_rate_aspirate"], 1.0)
            self.assertLessEqual(item["params"]["flow_rate_aspirate"], 500.0)
            self.assertGreaterEqual(item["params"]["overaspirate_vol"], 0.0)
            self.assertLessEqual(item["params"]["overaspirate_vol"], 20.0)


if __name__ == "__main__":
    unittest.main()
