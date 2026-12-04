import unittest

from suggestion_v1.calibration.prior import parse_prior_oa_anchors
from suggestion_v1.calibration.planner import plan_volume
from suggestion_v1.calibration.store import CalibrationStore
from suggestion_v1.calibration.two_point import interpolate_oa_from_points, two_point_oa_values
from suggestion_v1.strategies.volume_oa_calibrate import VolumeOaCalibrateStrategy


class TwoPointCalibrationTests(unittest.TestCase):
    def test_interpolate_oa_from_trusted_slope(self):
        result = interpolate_oa_from_points(
            target_volume_ul=100.0,
            oa_a=37.0,
            volume_a=91.76,
            oa_b=49.0,
            volume_b=99.49,
        )
        self.assertTrue(result.slope_trusted)
        self.assertAlmostEqual(result.optimal_oa, 49.8, places=0)

    def test_interpolate_oa_fallback_on_bad_slope(self):
        result = interpolate_oa_from_points(
            target_volume_ul=100.0,
            oa_a=10.0,
            volume_a=95.0,
            oa_b=20.0,
            volume_b=95.5,
        )
        self.assertFalse(result.slope_trusted)
        self.assertAlmostEqual(result.optimal_oa, 15.0)

    def test_two_point_oa_values_enforces_minimum_spread(self):
        low, high = two_point_oa_values(10.0, minimum=0.0, maximum=70.0, delta_fraction=0.01, min_spread=2.0)
        self.assertGreaterEqual(high - low, 2.0)


class CalibrationStoreTests(unittest.TestCase):
    def test_predict_oa_extrapolates_from_prior_calibration(self):
        store = CalibrationStore(
            objective_config={
                "shared_params": {"flow_rate_aspirate": 500.0},
                "prior_calibration": [
                    {"volume_ul": 100.0, "overaspirate_vol": 26.6},
                    {"volume_ul": 150.0, "overaspirate_vol": 31.0},
                ],
            }
        )
        self.assertAlmostEqual(store.predict_oa(150.0), 31.0)
        self.assertAlmostEqual(store.predict_oa(125.0), 28.8, places=1)

    def test_confidence_high_for_measured_anchor(self):
        store = CalibrationStore(
            objective_config={"overaspirate_by_volume": {"100": 26.6}},
            tuned_params_by_volume={100.0: {"overaspirate_vol": 26.6}},
        )
        self.assertEqual(store.confidence(100.0, {}), "high")


class VolumeOaCalibrateStrategyTests(unittest.TestCase):
    def setUp(self):
        self.strategy = VolumeOaCalibrateStrategy()
        self.schema = {
            "flow_rate_aspirate": {"type": "float", "min": 1, "max": 500, "round_to": 0.1},
            "overaspirate_vol": {"type": "float", "min": 0, "max": 70, "round_to": 0.1},
        }
        self.objective = {
            "target_volumes_ul": [100.0, 150.0],
            "shared_params": {"flow_rate_aspirate": 500.0, "flow_rate_dispense": 300.0},
            "overaspirate_by_volume": {"100": 26.6, "150": 31.0},
        }
        self.override = {
            "calibrate.parameter_name": "overaspirate_vol",
            "calibrate.tolerance_abs_ul": 1.0,
            "calibrate.max_adapt_rounds": 2,
            "two_point.delta_fraction": 0.1,
            "two_point.min_spread_ul": 2.0,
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
        stage_name: str = "two_point",
        stage_round: int = 1,
        target_volume_ul: float = 100.0,
    ) -> dict:
        return {
            "suggestion_id": suggestion_id,
            "params": params,
            "target_index": 0,
            "target_volume_ul": target_volume_ul,
            "analyzed_results": [{"metric": "volume_ul", "value": mean_volume, "accepted": True}],
            "completion": {"is_complete": True},
            "stage_name": stage_name,
            "stage_round": stage_round,
        }

    def test_two_point_generates_low_and_high_suggestions(self):
        state = self.strategy.initial_state(self.objective)
        suggestions = self.strategy.generate_round(
            stage_name="two_point",
            stage_round=1,
            parameter_schema=self.schema,
            objective_config=self.objective,
            override_config=self.override,
            state_json=state,
            history=[],
        )
        self.assertEqual(len(suggestions), 2)
        oa_values = sorted(item["params"]["overaspirate_vol"] for item in suggestions)
        self.assertLess(oa_values[0], oa_values[1])
        self.assertEqual(suggestions[0]["params"]["flow_rate_aspirate"], 500.0)

    def test_two_point_completes_and_advances_to_verify(self):
        state = self.strategy.initial_state(self.objective)
        self.campaign["state_json"] = state
        transition = self.strategy.on_round_complete(
            campaign=self.campaign,
            stage_name="two_point",
            stage_round=1,
            suggestion_details=[
                self._detail(
                    suggestion_id=1,
                    params={"flow_rate_aspirate": 500.0, "overaspirate_vol": 24.0},
                    mean_volume=97.0,
                ),
                self._detail(
                    suggestion_id=2,
                    params={"flow_rate_aspirate": 500.0, "overaspirate_vol": 29.0},
                    mean_volume=101.0,
                ),
            ],
        )
        self.assertEqual(transition.action, "advance_stage")
        self.assertEqual(transition.stage_name, "verify")
        self.assertIsNotNone(transition.state_json["volume_oa_calibrate"]["interpolated_oa"])

    def test_verify_within_tolerance_advances_target(self):
        state = self.strategy.initial_state(self.objective)
        state["volume_oa_calibrate"]["interpolated_oa"] = 26.6
        state["volume_oa_calibrate"]["working_params"] = {
            "flow_rate_aspirate": 500.0,
            "overaspirate_vol": 26.6,
        }
        self.campaign["state_json"] = state
        transition = self.strategy.on_round_complete(
            campaign=self.campaign,
            stage_name="verify",
            stage_round=1,
            suggestion_details=[
                self._detail(
                    suggestion_id=3,
                    params={"flow_rate_aspirate": 500.0, "overaspirate_vol": 26.6},
                    mean_volume=100.2,
                    stage_name="verify",
                )
            ],
        )
        self.assertEqual(transition.action, "advance_stage")
        self.assertEqual(transition.state_json["current_target_index"], 1)
        tuned = transition.state_json["volume_oa_calibrate"]["tuned_params_by_volume"]["100.0"]
        self.assertEqual(tuned["overaspirate_vol"], 26.6)

    def test_verify_miss_enters_adapt(self):
        state = self.strategy.initial_state(self.objective)
        state["volume_oa_calibrate"]["working_params"] = {
            "flow_rate_aspirate": 500.0,
            "overaspirate_vol": 26.6,
        }
        self.campaign["state_json"] = state
        transition = self.strategy.on_round_complete(
            campaign=self.campaign,
            stage_name="verify",
            stage_round=1,
            suggestion_details=[
                self._detail(
                    suggestion_id=4,
                    params={"flow_rate_aspirate": 500.0, "overaspirate_vol": 26.6},
                    mean_volume=94.0,
                    stage_name="verify",
                )
            ],
        )
        self.assertEqual(transition.action, "advance_stage")
        self.assertEqual(transition.stage_name, "adapt")
        working = transition.state_json["volume_oa_calibrate"]["working_params"]
        self.assertGreater(working["overaspirate_vol"], 26.6)

    def test_two_point_respects_device_schema_max(self):
        schema = {
            "flow_rate_aspirate": {"type": "float", "min": 1, "max": 500, "round_to": 0.1},
            "overaspirate_vol": {"type": "float", "min": 0, "max": 60, "round_to": 0.1},
        }
        objective = {
            "target_volumes_ul": [200.0],
            "shared_params": {"flow_rate_aspirate": 500.0, "flow_rate_dispense": 300.0},
            "prior_calibration": [
                {"volume_ul": 100.0, "overaspirate_vol": 52.6},
                {"volume_ul": 200.0, "overaspirate_vol": 80.0},
            ],
        }
        override = {
            **self.override,
            "calibrate.parameter_bounds": {"min": 0, "max": 80, "round_to": 0.1},
        }
        state = self.strategy.initial_state(objective)
        suggestions = self.strategy.generate_round(
            stage_name="two_point",
            stage_round=1,
            parameter_schema=schema,
            objective_config=objective,
            override_config=override,
            state_json=state,
            history=[],
        )
        oa_values = sorted(item["params"]["overaspirate_vol"] for item in suggestions)
        self.assertLess(oa_values[0], oa_values[1])
        self.assertLessEqual(oa_values[1], 60.0)

    def test_two_point_completes_when_both_runs_share_oa(self):
        state = self.strategy.initial_state(self.objective)
        self.campaign["state_json"] = state
        transition = self.strategy.on_round_complete(
            campaign=self.campaign,
            stage_name="two_point",
            stage_round=1,
            suggestion_details=[
                self._detail(
                    suggestion_id=10,
                    params={"flow_rate_aspirate": 500.0, "overaspirate_vol": 60.0},
                    mean_volume=189.0,
                    target_volume_ul=200.0,
                ),
                self._detail(
                    suggestion_id=11,
                    params={"flow_rate_aspirate": 500.0, "overaspirate_vol": 60.0},
                    mean_volume=199.8,
                    target_volume_ul=200.0,
                ),
            ],
        )
        self.assertEqual(transition.action, "advance_stage")
        self.assertEqual(transition.stage_name, "verify")
        self.assertEqual(transition.state_json["volume_oa_calibrate"]["interpolated_oa"], 60.0)

    def test_planner_always_two_point_for_scheduled_target_with_prior(self):
        objective = {
            "target_volumes_ul": [100.0, 70.0],
            "prior_calibration": [{"volume_ul": 100.0, "overaspirate_vol": 26.6}],
        }
        store = CalibrationStore(objective_config=objective)
        plan = plan_volume(store, 100.0, self.override, objective_config=objective)
        self.assertEqual(plan.entry_stage, "two_point")
        self.assertFalse(plan.skip_two_point)
        self.assertTrue(plan.seeded_from_prior)
        self.assertAlmostEqual(plan.predicted_oa, 26.6)

    def test_planner_extrapolates_oa_for_new_volume_from_prior(self):
        objective = {
            "target_volumes_ul": [70.0],
            "prior_calibration": [
                {"volume_ul": 100.0, "overaspirate_vol": 26.6},
                {"volume_ul": 150.0, "overaspirate_vol": 31.0},
            ],
        }
        store = CalibrationStore(objective_config=objective)
        plan = plan_volume(store, 70.0, self.override, objective_config=objective)
        self.assertEqual(plan.entry_stage, "two_point")
        self.assertAlmostEqual(plan.predicted_oa, 24.0, places=1)

    def test_prior_parsing_supports_shorthand_map(self):
        anchors = parse_prior_oa_anchors({"prior_oa_by_volume": {"100": 26.6, "150": 31.0}})
        self.assertEqual(anchors[100.0], 26.6)
        self.assertEqual(anchors[150.0], 31.0)


if __name__ == "__main__":
    unittest.main()
