import unittest

from suggestion_v1.strategies.percent_budget_multi_target_verified import PercentBudgetMultiTargetVerifiedStrategy


class PercentBudgetMultiTargetVerifiedTests(unittest.TestCase):
    def setUp(self) -> None:
        self.strategy = PercentBudgetMultiTargetVerifiedStrategy()

    def test_budget_plan_single_target_uses_remaining_after_verify(self) -> None:
        state = self.strategy.initial_state({"target_volumes_ul": [100.0]})
        state["targets"] = [{"target_volume_ul": 100.0}]
        plan = self.strategy._ensure_budget_plan(
            state,
            {"target_volumes_ul": [100.0]},
            {"budget.total_trials": 96, "budget.pct_global_explore": 0.4, "budget.pct_verify_total": 0.1},
        )
        self.assertEqual(plan["total"], 96)
        self.assertEqual(plan["verify_cap"], 9)
        self.assertEqual(plan["explore_cap"], 87)
        self.assertLessEqual(plan["sobol_cap"], plan["explore_cap"])

    def test_budget_plan_multi_target_splits_adaptive_pool(self) -> None:
        state = self.strategy.initial_state({"target_volumes_ul": [150.0, 100.0, 70.0]})
        state["targets"] = [
            {"target_volume_ul": 150.0},
            {"target_volume_ul": 100.0},
            {"target_volume_ul": 70.0},
        ]
        plan = self.strategy._ensure_budget_plan(
            state,
            {"target_volumes_ul": [150.0, 100.0, 70.0]},
            {
                "budget.total_trials": 96,
                "budget.pct_global_explore": 0.4,
                "budget.pct_verify_total": 0.1,
                "budget.pct_sobol_within_explore": 0.35,
            },
        )
        self.assertEqual(plan["explore_cap"], 38)
        self.assertEqual(plan["verify_cap"], 9)
        self.assertEqual(plan["adapt_pool"], 49)
        self.assertEqual(plan["adapt_cap_by_target"]["0"], 0)
        self.assertEqual(plan["adapt_cap_by_target"]["1"] + plan["adapt_cap_by_target"]["2"], 49)

    def test_merge_override_sets_sobol_from_plan(self) -> None:
        state = {"budget_plan": {"sobol_cap": 14}}
        merged = self.strategy._merge_budget_into_override({"ax.sobol_trials": 99}, state)
        self.assertEqual(merged["ax.sobol_trials"], 14)

    def test_budget_force_verify_respects_pending_delta(self) -> None:
        state = {
            "budget_plan": {"explore_cap": 10, "adapt_cap_by_target": {"1": 5}},
            "budget": {"explore_used": 8, "adapt_used": {"1": 3}},
            "_pending_round_delta": 2,
        }
        override = {"bayesian.min_rounds_before_verify": 1}
        self.assertTrue(
            self.strategy._budget_should_force_verify(
                state_json=state,
                override_config=override,
                target_index=0,
                stage_round=3,
            )
        )
        self.assertTrue(
            self.strategy._budget_should_force_verify(
                state_json=state,
                override_config=override,
                target_index=1,
                stage_round=2,
            )
        )


if __name__ == "__main__":
    unittest.main()
