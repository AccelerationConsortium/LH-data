import unittest

from suggestion_v1.strategies.base import StageTransition
from suggestion_v1.strategies.volume_param_calibrate import VolumeParamCalibrateStrategy
from suggestion_v1.strategies.volume_param_extrapolation import (
    linear_scalar_at_volume,
    propose_calibration_adjustment,
    resolve_params_for_volume,
)


class VolumeParamExtrapolationTests(unittest.TestCase):
    def test_extrapolates_overaspirate_from_three_anchors_to_200(self):
        anchors = {150.0: 6.0, 100.0: 4.0, 70.0: 2.0}
        value = linear_scalar_at_volume(200.0, anchors)
        self.assertAlmostEqual(value, 8.0, places=1)

    def test_single_anchor_reused_for_all_volumes(self):
        value = linear_scalar_at_volume(200.0, {200.0: 49.5})
        self.assertEqual(value, 49.5)

    def test_resolve_params_uses_shared_and_extrapolated_oa(self):
        objective = {
            "shared_params": {
                "flow_rate_aspirate": 120.0,
                "flow_rate_dispense": 80.0,
            },
            "overaspirate_by_volume": {"150": 6.0, "100": 4.0, "70": 2.0},
        }
        schema = {"overaspirate_vol": {"type": "float", "min": 0, "max": 70, "round_to": 0.1}}
        params = resolve_params_for_volume(
            200.0,
            objective_config=objective,
            parameter_schema=schema,
            override_config={"calibrate.parameter_name": "overaspirate_vol"},
        )
        self.assertEqual(params["flow_rate_aspirate"], 120.0)
        self.assertAlmostEqual(params["overaspirate_vol"], 8.0, places=1)

    def test_propose_calibration_adjustment_reduces_oa_on_overshoot(self):
        schema = {"overaspirate_vol": {"type": "float", "min": 0, "max": 70, "round_to": 0.1}}
        adjusted = propose_calibration_adjustment(
            8.0,
            measured_volume_ul=201.8,
            target_volume_ul=200.0,
            parameter_schema=schema,
            override_config={"calibrate.oa_error_gain": 0.67, "calibrate.oa_min_step": 0.5},
            calibration_param="overaspirate_vol",
        )
        self.assertLess(adjusted, 8.0)

    def test_propose_calibration_adjustment_increases_oa_on_undershoot(self):
        schema = {"overaspirate_vol": {"type": "float", "min": 0, "max": 70, "round_to": 0.1}}
        adjusted = propose_calibration_adjustment(
            42.4,
            measured_volume_ul=144.0,
            target_volume_ul=150.0,
            parameter_schema=schema,
            override_config={"calibrate.oa_error_gain": 0.67, "calibrate.oa_min_step": 0.5},
            calibration_param="overaspirate_vol",
        )
        self.assertGreater(adjusted, 42.4)


class VolumeParamCalibrateStrategyTests(unittest.TestCase):
    def setUp(self):
        self.strategy = VolumeParamCalibrateStrategy()
        self.schema = {
            "flow_rate_aspirate": {"type": "float", "min": 1, "max": 500, "round_to": 0.1},
            "overaspirate_vol": {"type": "float", "min": 0, "max": 70, "round_to": 0.1},
        }
        self.objective = {
            "target_volumes_ul": [200.0, 150.0],
            "shared_params": {"flow_rate_aspirate": 120.0},
            "overaspirate_by_volume": {"200": 8.0, "150": 6.0},
        }
        self.override = {
            "calibrate.parameter_name": "overaspirate_vol",
            "calibrate.tolerance_abs_ul": 1.0,
            "calibrate.max_adapt_rounds": 2,
            "calibrate.parameter_bounds": {"min": 0, "max": 70, "round_to": 0.1},
        }
        self.campaign = {
            "objective_config": self.objective,
            "override_config": self.override,
        }

    def _detail(
        self,
        *,
        suggestion_id: int,
        params: dict,
        mean_volume: float,
        stage_name: str = "initial_test",
        stage_round: int = 1,
    ) -> dict:
        return {
            "suggestion_id": suggestion_id,
            "params": params,
            "target_index": 0,
            "target_volume_ul": 200.0,
            "analyzed_results": [{"metric": "volume_ul", "value": mean_volume, "accepted": True}],
            "completion": {"is_complete": True},
            "stage_name": stage_name,
            "stage_round": stage_round,
        }

    def test_initial_test_generates_one_extrapolated_suggestion(self):
        state = self.strategy.initial_state(self.objective)
        suggestions = self.strategy.generate_round(
            stage_name="initial_test",
            stage_round=1,
            parameter_schema=self.schema,
            objective_config=self.objective,
            override_config=self.override,
            state_json=state,
            history=[],
        )
        self.assertEqual(len(suggestions), 1)
        self.assertEqual(suggestions[0]["params"]["overaspirate_vol"], 8.0)
        self.assertEqual(suggestions[0]["suggestor_type"], "volume_calibrate_initial")

    def test_initial_test_within_tolerance_skips_adapt_and_goes_to_verify(self):
        state = self.strategy.initial_state(self.objective)
        transition = self.strategy.on_round_complete(
            campaign=self.campaign,
            stage_name="initial_test",
            stage_round=1,
            suggestion_details=[
                self._detail(
                    suggestion_id=1,
                    params={"flow_rate_aspirate": 120.0, "overaspirate_vol": 8.0},
                    mean_volume=200.4,
                )
            ],
        )
        self.assertEqual(transition.action, "advance_stage")
        self.assertEqual(transition.stage_name, "verify")

    def test_initial_test_outside_tolerance_enters_adapt(self):
        state = self.strategy.initial_state(self.objective)
        self.campaign["state_json"] = state
        transition = self.strategy.on_round_complete(
            campaign=self.campaign,
            stage_name="initial_test",
            stage_round=1,
            suggestion_details=[
                self._detail(
                    suggestion_id=1,
                    params={"flow_rate_aspirate": 120.0, "overaspirate_vol": 8.0},
                    mean_volume=198.0,
                )
            ],
        )
        self.assertEqual(transition.action, "advance_stage")
        self.assertEqual(transition.stage_name, "adapt")
        working = transition.state_json["volume_calibrate"]["working_params"]
        self.assertGreater(working["overaspirate_vol"], 8.0)

    def test_verify_stores_tuned_params_and_advances_target(self):
        state = self.strategy.initial_state(self.objective)
        state["volume_calibrate"]["working_params"] = {
            "flow_rate_aspirate": 120.0,
            "overaspirate_vol": 8.0,
        }
        self.campaign["state_json"] = state
        transition = self.strategy.on_round_complete(
            campaign=self.campaign,
            stage_name="verify",
            stage_round=1,
            suggestion_details=[
                self._detail(
                    suggestion_id=2,
                    params={"flow_rate_aspirate": 120.0, "overaspirate_vol": 8.0},
                    mean_volume=200.1,
                    stage_name="verify",
                )
            ],
        )
        self.assertEqual(transition.action, "advance_stage")
        self.assertEqual(transition.stage_name, "initial_test")
        self.assertEqual(transition.state_json["current_target_index"], 1)
        tuned = transition.state_json["volume_calibrate"]["tuned_params_by_volume"]["200.0"]
        self.assertEqual(tuned["overaspirate_vol"], 8.0)

    def test_extrapolated_second_target_uses_first_target_tuning(self):
        state = self.strategy.initial_state(self.objective)
        state["current_target_index"] = 1
        state["current_target_volume_ul"] = 150.0
        state["volume_calibrate"]["tuned_params_by_volume"] = {
            "200.0": {"flow_rate_aspirate": 120.0, "overaspirate_vol": 10.8},
        }
        suggestions = self.strategy.generate_round(
            stage_name="initial_test",
            stage_round=1,
            parameter_schema=self.schema,
            objective_config=self.objective,
            override_config=self.override,
            state_json=state,
            history=[],
        )
        self.assertEqual(suggestions[0]["params"]["overaspirate_vol"], 6.0)


if __name__ == "__main__":
    unittest.main()
