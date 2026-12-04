"""Screening must explore when seed_params are present."""

import unittest

from suggestion_v1.strategies.calibration_modular_v2_like import CalibrationModularV2LikeStrategy


class CalModScreeningTests(unittest.TestCase):
    def setUp(self) -> None:
        self.strategy = CalibrationModularV2LikeStrategy()
        self.schema = {
            "flow_rate_aspirate": {"type": "float", "min": 1, "max": 500, "round_to": 0.1},
            "overaspirate_vol": {"type": "float", "min": 0, "max": 20, "round_to": 0.1},
            "swap_speed": {"type": "float", "min": 0.3, "max": 160, "round_to": 0.1},
        }

    def test_seed_params_produce_diverse_screening_by_default(self) -> None:
        objective = {
            "target_volumes_ul": [150.0],
            "seed_params": {
                "flow_rate_aspirate": 486.7,
                "overaspirate_vol": 9.5,
                "swap_speed": 151.2,
            },
        }
        suggestions = self.strategy.generate_round(
            stage_name="screening",
            stage_round=1,
            parameter_schema=self.schema,
            objective_config=objective,
            override_config={"screening.round_size": 5, "screening.mode": "local_refine"},
            state_json=self.strategy.initial_state(objective),
            history=[],
        )
        param_sets = [tuple(sorted(s["params"].items())) for s in suggestions]
        self.assertEqual(len(param_sets), 5)
        self.assertGreater(len(set(param_sets)), 1)

    def test_lock_seed_params_pins_screening(self) -> None:
        objective = {
            "target_volumes_ul": [150.0],
            "seed_params": {"overaspirate_vol": 9.5, "flow_rate_aspirate": 486.7, "swap_speed": 151.2},
        }
        suggestions = self.strategy.generate_round(
            stage_name="screening",
            stage_round=1,
            parameter_schema=self.schema,
            objective_config=objective,
            override_config={"screening.round_size": 3, "screening.lock_seed_params": True},
            state_json=self.strategy.initial_state(objective),
            history=[],
        )
        first = suggestions[0]["params"]
        for item in suggestions[1:]:
            self.assertEqual(item["params"], first)


if __name__ == "__main__":
    unittest.main()
