"""Tests for subsequent-only campaigns with imported anchor params."""

import unittest

from suggestion_v1.history import ensure_campaign_history
from suggestion_v1.strategies.calibration_modular_v2_like import CalibrationModularV2LikeStrategy


class CalModSubsequentAnchorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.strategy = CalibrationModularV2LikeStrategy()
        self.schema = {
            "flow_rate_aspirate": {"type": "float", "min": 1, "max": 500, "round_to": 0.1},
            "overaspirate_vol": {"type": "float", "min": 0, "max": 20, "round_to": 0.1},
        }

    def test_anchor_skips_screening_stage(self) -> None:
        objective = {
            "target_volumes_ul": [100.0, 70.0],
            "anchor_first_target_optimal_params": {
                "flow_rate_aspirate": 500.0,
                "overaspirate_vol": 40.0,
            },
        }
        self.assertEqual(self.strategy.get_initial_stage_name(objective), "calibration")
        state = self.strategy.initial_state(objective)
        self.assertEqual(state["first_target_optimal_params"]["flow_rate_aspirate"], 500.0)

    def test_first_subsequent_target_calibration_uses_anchor_baseline(self) -> None:
        objective = {
            "target_volumes_ul": [100.0, 70.0],
            "anchor_first_target_optimal_params": {
                "flow_rate_aspirate": 500.0,
                "overaspirate_vol": 40.0,
            },
        }
        state = self.strategy.initial_state(objective)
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
        self.assertEqual(suggestions[0]["params"]["flow_rate_aspirate"], 500.0)


    def test_subsequent_bayesian_history_is_scoped_to_target_and_stage(self) -> None:
        history = ensure_campaign_history(
            [
                {
                    "suggestion_id": 1,
                    "params": {"overaspirate_vol": 9.0},
                    "target_index": 0,
                    "stage_name": "bayesian",
                    "stage_round": 1,
                },
                {
                    "suggestion_id": 2,
                    "params": {"overaspirate_vol": 4.0},
                    "target_index": 1,
                    "stage_name": "calibration",
                    "stage_round": 1,
                },
            ]
        )
        filtered = history.for_target(1).for_stage("bayesian")
        self.assertEqual(len(filtered), 0)


if __name__ == "__main__":
    unittest.main()
