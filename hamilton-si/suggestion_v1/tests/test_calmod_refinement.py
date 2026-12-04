"""Tests for calibration_modular_v2_like refinement gates."""

import unittest

from suggestion_v1.strategies.calibration_modular_v2_like import CalibrationModularV2LikeStrategy


def _volume_detail(mean_ul: float, *, reps: int = 2, suggestion_id: int = 1) -> dict:
    analyzed = [
        {"metric": "volume_ul", "value": mean_ul, "accepted": True},
        {"metric": "elapsed_s", "value": 10.0, "accepted": True},
    ]
    if reps > 1:
        analyzed.append({"metric": "volume_ul", "value": mean_ul, "accepted": True})
    return {
        "suggestion_id": suggestion_id,
        "analyzed_results": analyzed,
        "params": {"overaspirate_vol": 5.0},
        "completion": {"is_complete": True},
        "stage_name": "test",
        "stage_round": 1,
    }


class CalModRefinementTests(unittest.TestCase):
    def setUp(self) -> None:
        self.strategy = CalibrationModularV2LikeStrategy()

    def test_inherited_success_routes_to_bayesian_by_default(self) -> None:
        campaign = {
            "objective_config": {"target_volumes_ul": [100.0, 70.0]},
            "override_config": {
                "success.min_replicates": 2,
                "success.volume_tolerance_ranges": [{"max_ul": 1000000, "tolerance_pct": 5.0}],
            },
            "state_json": {
                "current_target_index": 1,
                "current_target_volume_ul": 70.0,
                "first_target_optimal_params": {"overaspirate_vol": 6.0},
                "inherited_trial_candidate": {"overaspirate_vol": 5.5},
            },
        }
        transition = self.strategy.on_round_complete(
            campaign=campaign,
            stage_name="inherited_check",
            stage_round=1,
            suggestion_details=[_volume_detail(70.0)],
        )
        self.assertEqual(transition.action, "advance_stage")
        self.assertEqual(transition.stage_name, "bayesian")

    def test_inherited_can_finalize_when_explicitly_enabled_and_accurate(self) -> None:
        campaign = {
            "objective_config": {"target_volumes_ul": [100.0, 70.0]},
            "override_config": {
                "inherited_check.advance_on_success": True,
                "success.max_error_abs_ul_to_advance": 0.5,
                "success.min_replicates": 2,
                "success.volume_tolerance_ranges": [{"max_ul": 1000000, "tolerance_pct": 5.0}],
            },
            "state_json": {
                "current_target_index": 1,
                "current_target_volume_ul": 70.0,
                "first_target_optimal_params": {"overaspirate_vol": 6.0},
                "inherited_trial_candidate": {"overaspirate_vol": 5.8},
            },
        }
        transition = self.strategy.on_round_complete(
            campaign=campaign,
            stage_name="inherited_check",
            stage_round=1,
            suggestion_details=[_volume_detail(70.05)],
        )
        self.assertEqual(transition.action, "complete")

    def test_bayesian_waits_for_min_rounds_even_with_good_trial(self) -> None:
        override = {
            "success.min_good_trials_later_targets": 1,
            "bayesian.min_rounds_before_advance": 2,
            "bayesian.max_rounds": 4,
            "success.max_error_abs_ul_to_advance": 0.5,
            "success.min_replicates": 2,
            "success.volume_tolerance_ranges": [{"max_ul": 1000000, "tolerance_pct": 5.0}],
        }
        campaign = {
            "objective_config": {"target_volumes_ul": [100.0]},
            "override_config": override,
            "state_json": {
                "current_target_index": 0,
                "current_target_volume_ul": 100.0,
            },
        }
        transition = self.strategy.on_round_complete(
            campaign=campaign,
            stage_name="bayesian",
            stage_round=1,
            suggestion_details=[_volume_detail(100.1)],
        )
        self.assertEqual(transition.action, "next_round")

    def test_bayesian_blocks_advance_when_error_above_gate(self) -> None:
        self.assertFalse(
            self.strategy._bayesian_can_complete_target(
                override_config={
                    "success.min_good_trials_later_targets": 1,
                    "bayesian.min_rounds_before_advance": 1,
                    "success.max_error_abs_ul_to_advance": 0.5,
                },
                target_idx=1,
                stage_round=3,
                successful_count=2,
                best={"error_abs_ul": 2.0, "successful": True},
            )
        )


if __name__ == "__main__":
    unittest.main()
