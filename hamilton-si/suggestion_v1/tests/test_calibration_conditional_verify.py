"""Tests for the calibration_conditional_verify strategy.

Covers the conditional verification behavior in the Bayesian stage: a second
(confirmation) measurement is appended only when the first reading is within
tolerance, the fixed measurement budget is respected, and confirmation
measurements are merged into their primary for evaluation and optimizer history.
"""

import unittest

from suggestion_v1.strategies.calibration_conditional_verify import (
    CONFIRM_SUGGESTOR_TYPE,
    CalibrationConditionalVerifyStrategy,
)


def _primary_detail(
    volume_ul: float,
    *,
    suggestion_id: int = 100,
    elapsed_s: float = 10.0,
    stage_round: int = 1,
) -> dict:
    return {
        "suggestion_id": suggestion_id,
        "analyzed_results": [
            {"metric": "volume_ul", "value": volume_ul, "accepted": True},
            {"metric": "elapsed_s", "value": elapsed_s, "accepted": True},
        ],
        "params": {"overaspirate_vol": 5.0, "flow_rate_aspirate": 200.0},
        "fixed_context": {"target_index": 0, "target_volume_ul": 150.0},
        "completion": {"is_complete": True},
        "stage_name": "bayesian",
        "stage_round": stage_round,
        "target_index": 0,
        "target_volume_ul": 150.0,
        "suggestor_type": "ax_multi_objective",
    }


def _confirmation_detail(
    volume_ul: float,
    *,
    primary_suggestion_id: int = 100,
    suggestion_id: int = 101,
    stage_round: int = 1,
) -> dict:
    return {
        "suggestion_id": suggestion_id,
        "analyzed_results": [
            {"metric": "volume_ul", "value": volume_ul, "accepted": True},
            {"metric": "elapsed_s", "value": 10.0, "accepted": True},
        ],
        "params": {"overaspirate_vol": 5.0, "flow_rate_aspirate": 200.0},
        "fixed_context": {
            "target_index": 0,
            "target_volume_ul": 150.0,
            "is_confirmation": True,
            "primary_suggestion_id": primary_suggestion_id,
        },
        "completion": {"is_complete": True},
        "stage_name": "bayesian",
        "stage_round": stage_round,
        "target_index": 0,
        "target_volume_ul": 150.0,
        "suggestor_type": CONFIRM_SUGGESTOR_TYPE,
    }


def _campaign(state_json: dict | None = None, **override) -> dict:
    base_override = {
        "budget.total_measurements": 60,
        "screening.round_size": 5,
        "conditional.confirm_tolerance_pct": 3.0,
        "success.min_replicates": 2,
        "success.min_good_trials_first_target": 2,
        "success.max_error_abs_ul_to_advance": 0.5,
        "success.volume_tolerance_ranges": [{"max_ul": 1000000, "tolerance_pct": 2.0}],
        "bayesian.max_rounds": 53,
        "bayesian.min_rounds_before_advance": 53,
    }
    base_override.update(override)
    return {
        "objective_config": {"target_volume_ul": 150.0},
        "override_config": base_override,
        "state_json": state_json or {},
    }


class ConditionalVerifyStrategyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.strategy = CalibrationConditionalVerifyStrategy()

    def test_stage_requirements_single_replicate(self) -> None:
        for stage in ("screening", "calibration", "bayesian"):
            requirements = self.strategy.stage_result_requirements(stage, {})
            self.assertEqual(requirements["replicates"], 1)

    def test_within_tolerance_first_reading_appends_confirmation(self) -> None:
        campaign = _campaign()
        transition = self.strategy.on_round_complete(
            campaign=campaign,
            stage_name="bayesian",
            stage_round=1,
            suggestion_details=[_primary_detail(149.5)],  # 0.33% deviation
        )
        self.assertEqual(transition.action, "extend_round")
        self.assertEqual(transition.stage_name, "bayesian")
        self.assertEqual(transition.stage_round, 1)
        self.assertEqual(len(transition.suggestions), 1)
        confirm = transition.suggestions[0]
        self.assertEqual(confirm["suggestor_type"], CONFIRM_SUGGESTOR_TYPE)
        self.assertTrue(confirm["fixed_context"]["is_confirmation"])
        self.assertEqual(confirm["fixed_context"]["primary_suggestion_id"], 100)
        self.assertEqual(confirm["params"], {"overaspirate_vol": 5.0, "flow_rate_aspirate": 200.0})
        self.assertEqual(confirm["result_requirements"]["replicates"], 1)

    def test_outside_tolerance_first_reading_advances_without_confirmation(self) -> None:
        campaign = _campaign()
        transition = self.strategy.on_round_complete(
            campaign=campaign,
            stage_name="bayesian",
            stage_round=1,
            suggestion_details=[_primary_detail(140.0)],  # 6.7% deviation
        )
        self.assertEqual(transition.action, "next_round")
        self.assertEqual(transition.stage_round, 2)

    def test_confirmation_round_does_not_re_extend(self) -> None:
        campaign = _campaign()
        details = [_primary_detail(149.5), _confirmation_detail(150.2)]
        transition = self.strategy.on_round_complete(
            campaign=campaign,
            stage_name="bayesian",
            stage_round=1,
            suggestion_details=details,
        )
        self.assertIn(transition.action, {"next_round", "complete"})
        # Both measurements counted exactly once.
        self.assertEqual(transition.state_json["bayesian_measurements_used"], 2)

    def test_budget_exhaustion_completes_campaign(self) -> None:
        # bayesian budget = 60 - screening(5) - calibration(2) = 53. Pre-fill 52
        # so this round's single measurement reaches the cap.
        state = {
            "bayesian_measurements_used": 52,
            "bayesian_counted_suggestion_ids": list(range(52)),
        }
        campaign = _campaign(state_json=state)
        transition = self.strategy.on_round_complete(
            campaign=campaign,
            stage_name="bayesian",
            stage_round=10,
            suggestion_details=[_primary_detail(140.0, suggestion_id=999)],  # outside tol, no confirm
        )
        self.assertEqual(transition.action, "complete")

    def test_no_confirmation_when_budget_full(self) -> None:
        state = {
            "bayesian_measurements_used": 53,
            "bayesian_counted_suggestion_ids": list(range(53)),
        }
        campaign = _campaign(state_json=state)
        transition = self.strategy.on_round_complete(
            campaign=campaign,
            stage_name="bayesian",
            stage_round=20,
            suggestion_details=[_primary_detail(149.9, suggestion_id=999)],  # within tol but no budget
        )
        # Cannot confirm (budget full) and budget exhausted -> complete.
        self.assertEqual(transition.action, "complete")

    def test_merge_round_details_combines_replicates(self) -> None:
        merged = self.strategy._merge_round_details(
            [_primary_detail(149.5), _confirmation_detail(150.5)]
        )
        self.assertEqual(len(merged), 1)
        volume_values = [
            item["value"] for item in merged[0]["analyzed_results"] if item["metric"] == "volume_ul"
        ]
        self.assertEqual(len(volume_values), 2)

    def test_collapse_confirmations_folds_into_primary(self) -> None:
        history = [_primary_detail(149.5), _confirmation_detail(150.5)]
        collapsed = self.strategy._collapse_confirmations(history)
        details = collapsed.to_detail_dicts()
        self.assertEqual(len(details), 1)
        volume_values = [
            item["value"] for item in details[0]["analyzed_results"] if item["metric"] == "volume_ul"
        ]
        self.assertEqual(len(volume_values), 2)

    def test_screening_delegates_to_parent(self) -> None:
        schema = {
            "flow_rate_aspirate": {"type": "float", "min": 1, "max": 500, "round_to": 0.1},
            "overaspirate_vol": {"type": "float", "min": 0, "max": 20, "round_to": 0.1},
        }
        objective = {"target_volume_ul": 150.0, "seed_params": {"flow_rate_aspirate": 200.0, "overaspirate_vol": 5.0}}
        suggestions = self.strategy.generate_round(
            stage_name="screening",
            stage_round=1,
            parameter_schema=schema,
            objective_config=objective,
            override_config={"screening.round_size": 5, "screening.mode": "local_refine"},
            state_json=self.strategy.initial_state(objective),
            history=[],
        )
        self.assertEqual(len(suggestions), 5)


if __name__ == "__main__":
    unittest.main()
