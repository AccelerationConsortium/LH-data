import unittest

from suggestion_v1.strategies.volume_oa_calibrate import CONFIRM_SUGGESTOR_TYPE, VolumeOaCalibrateStrategy
from suggestion_v1.strategies.volume_oa_calibrate_conditional_verify import (
    VolumeOaCalibrateConditionalVerifyStrategy,
)


def _detail(
    *,
    suggestion_id: int,
    params: dict,
    mean_volume: float,
    stage_name: str = "verify",
    stage_round: int = 1,
    target_volume_ul: float = 100.0,
    suggestor_type: str = "volume_oa_verify",
    fixed_context: dict | None = None,
    primary_suggestion_id: int | None = None,
) -> dict:
    context = {"target_index": 0, "target_volume_ul": target_volume_ul}
    if fixed_context:
        context.update(fixed_context)
    if primary_suggestion_id is not None:
        context["is_confirmation"] = True
        context["primary_suggestion_id"] = primary_suggestion_id
    return {
        "suggestion_id": suggestion_id,
        "params": params,
        "target_index": 0,
        "target_volume_ul": target_volume_ul,
        "analyzed_results": [
            {"metric": "volume_ul", "value": mean_volume, "accepted": True},
            {"metric": "elapsed_s", "value": 12.0, "accepted": True},
        ],
        "completion": {"is_complete": True},
        "stage_name": stage_name,
        "stage_round": stage_round,
        "suggestor_type": suggestor_type,
        "fixed_context": context,
    }


class VolumeOaCalibrateConditionalVerifyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.strategy = VolumeOaCalibrateConditionalVerifyStrategy()
        self.base_strategy = VolumeOaCalibrateStrategy()
        self.objective = {
            "target_volumes_ul": [100.0],
            "shared_params": {"flow_rate_aspirate": 500.0, "flow_rate_dispense": 300.0},
            "overaspirate_by_volume": {"100": 26.6},
        }
        self.override = {
            "calibrate.parameter_name": "overaspirate_vol",
            "calibrate.tolerance_abs_ul": 1.0,
            "calibrate.max_adapt_rounds": 2,
            "conditional.confirm_tolerance_pct": 3.0,
            "volume_oa_calibrate.conditional_verify": True,
        }
        self.campaign = {
            "objective_config": self.objective,
            "override_config": self.override,
        }
        self.params = {"flow_rate_aspirate": 500.0, "overaspirate_vol": 26.6}

    def test_disabled_on_base_strategy_by_default(self) -> None:
        state = self.base_strategy.initial_state(self.objective)
        state["volume_oa_calibrate"]["working_params"] = dict(self.params)
        campaign = {
            "objective_config": self.objective,
            "override_config": {**self.override, "volume_oa_calibrate.conditional_verify": False},
            "state_json": state,
        }
        transition = self.base_strategy.on_round_complete(
            campaign=campaign,
            stage_name="verify",
            stage_round=1,
            suggestion_details=[
                _detail(suggestion_id=1, params=self.params, mean_volume=100.2, stage_name="verify")
            ],
        )
        self.assertNotEqual(transition.action, "extend_round")
        self.assertEqual(transition.action, "complete")

    def test_verify_within_confirm_tolerance_appends_confirmation(self) -> None:
        state = self.strategy.initial_state(self.objective)
        state["volume_oa_calibrate"]["working_params"] = dict(self.params)
        self.campaign["state_json"] = state
        transition = self.strategy.on_round_complete(
            campaign=self.campaign,
            stage_name="verify",
            stage_round=1,
            suggestion_details=[
                _detail(suggestion_id=10, params=self.params, mean_volume=100.2, stage_name="verify")
            ],
        )
        self.assertEqual(transition.action, "extend_round")
        self.assertEqual(transition.stage_name, "verify")
        self.assertEqual(transition.stage_round, 1)
        confirm = transition.suggestions[0]
        self.assertEqual(confirm["suggestor_type"], CONFIRM_SUGGESTOR_TYPE)
        self.assertTrue(confirm["fixed_context"]["is_confirmation"])
        self.assertEqual(confirm["fixed_context"]["primary_suggestion_id"], 10)

    def test_verify_outside_confirm_tolerance_skips_confirmation(self) -> None:
        state = self.strategy.initial_state(self.objective)
        state["volume_oa_calibrate"]["working_params"] = dict(self.params)
        self.campaign["state_json"] = state
        transition = self.strategy.on_round_complete(
            campaign=self.campaign,
            stage_name="verify",
            stage_round=1,
            suggestion_details=[
                _detail(suggestion_id=11, params=self.params, mean_volume=94.0, stage_name="verify")
            ],
        )
        self.assertEqual(transition.action, "advance_stage")
        self.assertEqual(transition.stage_name, "adapt")

    def test_verify_confirmation_merges_before_advance(self) -> None:
        state = self.strategy.initial_state(self.objective)
        state["volume_oa_calibrate"]["working_params"] = dict(self.params)
        self.campaign["state_json"] = state
        transition = self.strategy.on_round_complete(
            campaign=self.campaign,
            stage_name="verify",
            stage_round=1,
            suggestion_details=[
                _detail(suggestion_id=12, params=self.params, mean_volume=100.2, stage_name="verify"),
                _detail(
                    suggestion_id=13,
                    params=self.params,
                    mean_volume=99.8,
                    stage_name="verify",
                    suggestor_type=CONFIRM_SUGGESTOR_TYPE,
                    primary_suggestion_id=12,
                ),
            ],
        )
        self.assertEqual(transition.action, "complete")
        tuned = transition.state_json["volume_oa_calibrate"]["tuned_params_by_volume"]["100.0"]
        self.assertEqual(tuned["overaspirate_vol"], 26.6)
        summary = transition.state_json["best_candidate"]
        self.assertAlmostEqual(summary["mean_volume_ul"], 100.0, places=1)

    def test_adapt_within_confirm_tolerance_appends_confirmation(self) -> None:
        state = self.strategy.initial_state(self.objective)
        state["volume_oa_calibrate"]["working_params"] = dict(self.params)
        state["volume_oa_calibrate"]["adapt_round"] = 1
        self.campaign["state_json"] = state
        transition = self.strategy.on_round_complete(
            campaign=self.campaign,
            stage_name="adapt",
            stage_round=1,
            suggestion_details=[
                _detail(
                    suggestion_id=20,
                    params=self.params,
                    mean_volume=101.0,
                    stage_name="adapt",
                    suggestor_type="volume_oa_adapt",
                )
            ],
        )
        self.assertEqual(transition.action, "extend_round")
        self.assertEqual(transition.stage_name, "adapt")


if __name__ == "__main__":
    unittest.main()
