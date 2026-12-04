import unittest

from suggestion_v1.optimizers.ax_adapter import (
    _history_objectives,
    _history_trial_parameters,
    generate_ax_suggestions,
    parameter_schema_to_ax,
)


class AxAdapterTests(unittest.TestCase):
    def test_parameter_schema_to_ax(self):
        params = parameter_schema_to_ax(
            {
                "flow_rate": {"type": "float", "min": 1, "max": 10},
                "cycles": {"type": "int", "min": 1, "max": 5},
                "tip": {"type": "choice", "choices": ["a", "b"]},
            }
        )
        self.assertEqual(len(params), 3)
        self.assertEqual(params[0]["type"], "range")
        self.assertEqual(params[2]["type"], "choice")

    def test_history_objectives_extracts_volume_and_time(self):
        detail = {
            "suggestion_id": 1,
            "params": {"x": 1},
            "fixed_context": {"target_index": 0, "target_volume_ul": 100},
            "target_index": 0,
            "target_volume_ul": 100,
            "raw_results": [{"metric": "elapsed_s", "value": 25.0, "payload_json": {}}],
            "analyzed_results": [
                {"metric": "volume_ul", "value": 101.5, "accepted": True},
                {"metric": "elapsed_s", "value": 25.0, "accepted": True}
            ],
            "completion": {"is_complete": True},
            "stage_name": "bayesian",
            "stage_round": 1,
        }
        objectives = _history_objectives(detail, 100.0)
        self.assertEqual(objectives["volume_error_abs_ul"], 1.5)
        self.assertEqual(objectives["elapsed_s"], 25.0)

    def test_history_objectives_supports_single_objective_mode(self):
        detail = {
            "suggestion_id": 1,
            "params": {"x": 1},
            "fixed_context": {"target_index": 1, "target_volume_ul": 50},
            "target_index": 1,
            "target_volume_ul": 50,
            "raw_results": [],
            "analyzed_results": [
                {"metric": "volume_ul", "value": 51.5, "accepted": True, "replicate_index": 1},
            ],
            "completion": {"is_complete": False},
            "stage_name": "bayesian",
            "stage_round": 1,
        }
        objectives = _history_objectives(detail, 50.0, objective_mode="single")
        self.assertEqual(objectives["volume_error_abs_ul"], 1.5)
        self.assertNotIn("elapsed_s", objectives)

    def test_generate_ax_suggestions_persists_state_between_rounds(self):
        state = {}
        round1 = generate_ax_suggestions(
            parameter_schema={"x": {"type": "float", "min": 0.0, "max": 1.0}},
            target_volume_ul=100.0,
            suggestion_details=[],
            round_size=1,
            fixed_context={"target_index": 0, "target_volume_ul": 100.0},
            result_requirements={"replicates": 1, "required_metrics": ["volume_ul", "elapsed_s"]},
            override_config={"ax.sobol_trials": 1},
            objective_mode="multi",
            state_json=state,
        )
        history = [
            {
                "suggestion_id": 1,
                "params": round1[0]["params"],
                "fixed_context": {"target_index": 0, "target_volume_ul": 100.0},
                "target_index": 0,
                "target_volume_ul": 100.0,
                "analyzed_results": [
                    {"metric": "volume_ul", "value": 100.5, "accepted": True, "replicate_index": 1},
                    {"metric": "elapsed_s", "value": 20.0, "accepted": True, "replicate_index": 1},
                ],
                "completion": {"is_complete": True},
                "stage_name": "bayesian",
                "stage_round": 1,
            }
        ]
        round2 = generate_ax_suggestions(
            parameter_schema={"x": {"type": "float", "min": 0.0, "max": 1.0}},
            target_volume_ul=100.0,
            suggestion_details=history,
            round_size=1,
            fixed_context={"target_index": 0, "target_volume_ul": 100.0},
            result_requirements={"replicates": 1, "required_metrics": ["volume_ul", "elapsed_s"]},
            override_config={"ax.sobol_trials": 1},
            objective_mode="multi",
            state_json=state,
        )
        self.assertIn("ax_client_state", state)
        self.assertEqual(round2[0]["suggestor_type"], "ax_multi_objective")
        self.assertNotEqual(round1[0]["params"], round2[0]["params"])

    def test_generate_ax_suggestions_can_model_target_volume_without_returning_it(self):
        state = {}
        generated = generate_ax_suggestions(
            parameter_schema={"x": {"type": "float", "min": 0.0, "max": 1.0}},
            target_volume_ul=100.0,
            suggestion_details=[],
            round_size=1,
            fixed_context={"target_index": 0, "target_volume_ul": 100.0},
            result_requirements={"replicates": 1, "required_metrics": ["volume_ul", "elapsed_s"]},
            override_config={"ax.sobol_trials": 1},
            objective_mode="multi",
            state_json=state,
            modeled_context_schema={"target_volume_ul": {"type": "float", "min": 50.0, "max": 100.0}},
            fixed_generation_params={"target_volume_ul": 100.0},
            hidden_param_names=["target_volume_ul"],
        )
        self.assertNotIn("target_volume_ul", generated[0]["params"])
        self.assertEqual(state["ax_client_state"]["context"]["modeled_context_names"], ["target_volume_ul"])

    def test_history_trial_parameters_filters_to_search_space(self):
        detail = {
            "suggestion_id": 1,
            "params": {
                "overaspirate_vol": 4.3,
                "flow_rate_aspirate": 120.0,
                "swap_speed": 40.0,
            },
            "fixed_context": {"target_index": 1, "target_volume_ul": 100.0},
        }
        filtered = _history_trial_parameters(
            detail,
            None,
            search_parameter_names={"overaspirate_vol"},
        )
        self.assertEqual(filtered, {"overaspirate_vol": 4.3})

    def test_generate_ax_suggestions_filters_history_params_to_search_space(self):
        state = {}
        full_params = {
            "overaspirate_vol": 4.3,
            "flow_rate_aspirate": 120.0,
            "flow_rate_dispense": 80.0,
            "swap_speed": 40.0,
        }
        history = [
            {
                "suggestion_id": 1,
                "params": full_params,
                "fixed_context": {"target_index": 1, "target_volume_ul": 100.0},
                "target_index": 1,
                "target_volume_ul": 100.0,
                "analyzed_results": [
                    {"metric": "volume_ul", "value": 97.5, "accepted": True, "replicate_index": 1},
                    {"metric": "volume_ul", "value": 97.2, "accepted": True, "replicate_index": 2},
                ],
                "completion": {"is_complete": True},
                "stage_name": "bayesian",
                "stage_round": 1,
            }
        ]
        generated = generate_ax_suggestions(
            parameter_schema={"overaspirate_vol": {"type": "float", "min": 0.0, "max": 20.0}},
            target_volume_ul=100.0,
            suggestion_details=history,
            round_size=1,
            fixed_context={"target_index": 1, "target_volume_ul": 100.0},
            result_requirements={"replicates": 2, "required_metrics": ["volume_ul", "elapsed_s"]},
            override_config={"ax.sobol_trials": 1},
            objective_mode="single",
            state_json=state,
        )
        self.assertEqual(len(generated), 1)
        self.assertIn("overaspirate_vol", generated[0]["params"])
        self.assertNotIn("flow_rate_aspirate", generated[0]["params"])

    def test_generate_ax_suggestions_reconciles_history_across_targets(self):
        state = {}
        round1 = generate_ax_suggestions(
            parameter_schema={"x": {"type": "float", "min": 0.0, "max": 1.0}},
            target_volume_ul=100.0,
            suggestion_details=[],
            round_size=1,
            fixed_context={"target_index": 0, "target_volume_ul": 100.0},
            result_requirements={"replicates": 1, "required_metrics": ["volume_ul", "elapsed_s"]},
            override_config={"ax.sobol_trials": 1},
            objective_mode="single",
            state_json=state,
            modeled_context_schema={"target_volume_ul": {"type": "float", "min": 50.0, "max": 100.0}},
            fixed_generation_params={"target_volume_ul": 100.0},
            hidden_param_names=["target_volume_ul"],
        )
        history = [
            {
                "suggestion_id": 1,
                "params": round1[0]["params"],
                "fixed_context": {"target_index": 0, "target_volume_ul": 100.0},
                "target_index": 0,
                "target_volume_ul": 100.0,
                "analyzed_results": [
                    {"metric": "volume_ul", "value": 100.25, "accepted": True, "replicate_index": 1},
                    {"metric": "elapsed_s", "value": 18.0, "accepted": True, "replicate_index": 1},
                ],
                "completion": {"is_complete": True},
                "stage_name": "bayesian_explore",
                "stage_round": 1,
            }
        ]
        round2 = generate_ax_suggestions(
            parameter_schema={"x": {"type": "float", "min": 0.0, "max": 1.0}},
            target_volume_ul=50.0,
            suggestion_details=history,
            round_size=1,
            fixed_context={"target_index": 1, "target_volume_ul": 50.0},
            result_requirements={"replicates": 1, "required_metrics": ["volume_ul", "elapsed_s"]},
            override_config={"ax.sobol_trials": 1},
            objective_mode="single",
            state_json=state,
            modeled_context_schema={"target_volume_ul": {"type": "float", "min": 50.0, "max": 100.0}},
            fixed_generation_params={"target_volume_ul": 50.0},
            hidden_param_names=["target_volume_ul"],
        )
        self.assertEqual(state["ax_progress"]["ax_client_state"]["trial_count"], 2)
        self.assertNotEqual(round1[0]["params"], round2[0]["params"])


if __name__ == "__main__":
    unittest.main()
