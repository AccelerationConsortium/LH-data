import unittest

from suggestion_v1.strategies.calibration_modular_v2_like import CalibrationModularV2LikeStrategy


class CalModLikeTests(unittest.TestCase):
    def setUp(self):
        self.strategy = CalibrationModularV2LikeStrategy()
        self.schema = {
            "flow_rate_aspirate": {"type": "float", "min": 1, "max": 500, "round_to": 0.1},
            "overaspirate_vol": {"type": "float", "min": 0, "max": 20, "round_to": 0.1},
            "blowout_vol": {"type": "float", "min": 0, "max": 10, "round_to": 0.1},
        }

    def test_first_target_starts_with_screening(self):
        objective = {"target_volumes_ul": [100, 50]}
        state = self.strategy.initial_state(objective)
        suggestions = self.strategy.generate_round(
            stage_name="screening",
            stage_round=1,
            parameter_schema=self.schema,
            objective_config=objective,
            override_config={"screening.round_size": 3},
            state_json=state,
            history=[],
        )
        self.assertEqual(len(suggestions), 3)
        self.assertEqual(suggestions[0]["fixed_context"]["target_volume_ul"], 100.0)

    def test_later_target_calibration_uses_first_target_baseline(self):
        objective = {"target_volumes_ul": [100, 50]}
        state = self.strategy.initial_state(objective)
        state["current_target_index"] = 1
        state["current_target_volume_ul"] = 50.0
        state["first_target_optimal_params"] = {"flow_rate_aspirate": 100, "overaspirate_vol": 3, "blowout_vol": 1}
        suggestions = self.strategy.generate_round(
            stage_name="calibration",
            stage_round=1,
            parameter_schema=self.schema,
            objective_config=objective,
            override_config={"calibration.parameter_name": "overaspirate_vol"},
            state_json=state,
            history=[],
        )
        self.assertEqual(len(suggestions), 2)


if __name__ == "__main__":
    unittest.main()
