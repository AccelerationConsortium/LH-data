import unittest

from suggestion_v1.strategies.base import best_summary, normalize_targets
from suggestion_v1.strategies.screening_then_bayesian import ScreeningThenBayesianStrategy


class MultiTargetTests(unittest.TestCase):
    def test_normalize_targets_from_ul_list(self):
        targets = normalize_targets({"target_volumes_ul": [100, 50, 25]})
        self.assertEqual(len(targets), 3)
        self.assertEqual(targets[1]["target_volume_ul"], 50.0)

    def test_generated_suggestions_include_target_context(self):
        strategy = ScreeningThenBayesianStrategy()
        objective = {"target_volumes_ul": [100, 50]}
        state = strategy.initial_state(objective)
        schema = {
            "flow_rate_aspirate": {"type": "float", "min": 1, "max": 500, "round_to": 0.1},
            "overaspirate_vol": {"type": "float", "min": 0, "max": 20, "round_to": 0.1},
        }
        suggestions = strategy.generate_round(
            stage_name="screening",
            stage_round=1,
            parameter_schema=schema,
            objective_config=objective,
            override_config={"screening.round_size": 2},
            state_json=state,
            history=[],
        )
        self.assertEqual(suggestions[0]["fixed_context"]["target_index"], 0)
        self.assertEqual(suggestions[0]["fixed_context"]["target_volume_ul"], 100.0)

    def test_best_summary_can_use_elapsed_time_from_raw_payload(self):
        details = [
            {
                "suggestion_id": 1,
                "params": {"x": 1},
                "fixed_context": {"target_index": 0, "target_volume_ul": 100},
                "target_index": 0,
                "target_volume_ul": 100,
                "raw_results": [{"metric": "elapsed_s", "value": 40.0, "payload_json": {}}],
                "analyzed_results": [
                    {"metric": "volume_ul", "value": 100.4, "accepted": True},
                    {"metric": "elapsed_s", "value": 40.0, "accepted": True}
                ],
                "completion": {"is_complete": True},
                "stage_name": "screening",
                "stage_round": 1,
            },
            {
                "suggestion_id": 2,
                "params": {"x": 2},
                "fixed_context": {"target_index": 0, "target_volume_ul": 100},
                "target_index": 0,
                "target_volume_ul": 100,
                "raw_results": [{"metric": "elapsed_s", "value": 20.0, "payload_json": {}}],
                "analyzed_results": [
                    {"metric": "volume_ul", "value": 100.4, "accepted": True},
                    {"metric": "elapsed_s", "value": 20.0, "accepted": True}
                ],
                "completion": {"is_complete": True},
                "stage_name": "screening",
                "stage_round": 1,
            },
        ]
        best = best_summary(details, 100.0, volume_weight=0.9, time_weight=0.1)
        self.assertEqual(best["suggestion_id"], 2)


if __name__ == "__main__":
    unittest.main()
