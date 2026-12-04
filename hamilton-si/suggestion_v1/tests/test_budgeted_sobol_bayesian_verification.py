import unittest
from unittest.mock import patch

from suggestion_v1.strategies.budgeted_sobol_bayesian_verification import (
    BudgetedSobolBayesianVerificationStrategy,
)


class BudgetedSobolBayesianVerificationStrategyTests(unittest.TestCase):
    def setUp(self):
        self.strategy = BudgetedSobolBayesianVerificationStrategy()
        self.schema = {
            "flow_rate_aspirate": {"type": "float", "min": 1, "max": 500, "round_to": 0.1},
            "overaspirate_vol": {"type": "float", "min": 0, "max": 20, "round_to": 0.1},
        }
        self.objective = {"target_volume_ul": 100.0}

    def _detail(
        self,
        *,
        suggestion_id: int,
        params: dict,
        stage_name: str,
        stage_round: int,
        volume: float,
        elapsed: float,
        source_suggestion_id: int | None = None,
    ) -> dict:
        fixed_context = {"target_index": 0, "target_volume_ul": 100.0}
        if source_suggestion_id is not None:
            fixed_context["source_suggestion_id"] = source_suggestion_id
        return {
            "suggestion_id": suggestion_id,
            "campaign_id": 1,
            "params": dict(params),
            "fixed_context": fixed_context,
            "target_index": 0,
            "target_volume_ul": 100.0,
            "analyzed_results": [
                {"metric": "volume_ul", "value": volume, "accepted": True, "replicate_index": 1},
                {"metric": "elapsed_s", "value": elapsed, "accepted": True, "replicate_index": 1},
            ],
            "completion": {"is_complete": True},
            "stage_name": stage_name,
            "stage_round": stage_round,
        }

    def test_sobol_round_uses_fixed_batch_size_and_exact_sobol_budget(self):
        state = self.strategy.initial_state(self.objective)
        with patch.object(
            self.strategy,
            "generate_optimizer_suggestions",
            return_value=[
                {
                    "params": {"flow_rate_aspirate": 100.0, "overaspirate_vol": 2.0},
                    "fixed_context": {"target_index": 0, "target_volume_ul": 100.0},
                    "suggestor_type": "ax_multi_objective",
                    "result_requirements": {"replicates": 1, "required_metrics": ["volume_ul", "elapsed_s"]},
                }
            ]
            * 8,
        ) as mock_generate:
            suggestions = self.strategy.generate_round(
                stage_name="sobol",
                stage_round=1,
                parameter_schema=self.schema,
                objective_config=self.objective,
                override_config={"budget.quadrant": "Q1", "budget.plate_id": "plate-1"},
                state_json=state,
                history=[],
            )
        self.assertEqual(len(suggestions), 8)
        self.assertEqual(mock_generate.call_args.kwargs["batch_size"], 8)
        self.assertEqual(mock_generate.call_args.kwargs["override_config"]["ax.sobol_trials"], 8)
        self.assertEqual([item["metadata_json"]["well"] for item in suggestions], ["A1", "C1", "E1", "G1", "I1", "K1", "M1", "O1"])
        self.assertEqual(suggestions[0]["metadata_json"]["quadrant"], 1)
        self.assertEqual(suggestions[0]["metadata_json"]["plate_id"], "plate-1")

    def test_bayesian_round_assigns_next_quadrant_column_wells(self):
        state = self.strategy.initial_state(self.objective)
        with patch.object(
            self.strategy,
            "generate_optimizer_suggestions",
            return_value=[
                {
                    "params": {"flow_rate_aspirate": 100.0, "overaspirate_vol": 2.0},
                    "fixed_context": {"target_index": 0, "target_volume_ul": 100.0},
                    "suggestor_type": "ax_multi_objective",
                    "result_requirements": {"replicates": 1, "required_metrics": ["volume_ul", "elapsed_s"]},
                }
            ]
            * 8,
        ):
            suggestions = self.strategy.generate_round(
                stage_name="bayesian",
                stage_round=1,
                parameter_schema=self.schema,
                objective_config=self.objective,
                override_config={"budget.quadrant": 1, "budget.plate_id": "plate-1"},
                state_json=state,
                history=[],
            )
        self.assertEqual([item["metadata_json"]["well"] for item in suggestions], ["A2", "C2", "E2", "G2", "I2", "K2", "M2", "O2"])

    def test_bayesian_round_budget_advances_to_verification_after_tenth_round(self):
        state = self.strategy.initial_state(self.objective)
        transition = self.strategy.on_round_complete(
            campaign={"objective_config": self.objective, "override_config": {}, "state_json": state},
            stage_name="bayesian",
            stage_round=10,
            suggestion_details=[
                self._detail(
                    suggestion_id=10,
                    params={"flow_rate_aspirate": 120.0, "overaspirate_vol": 3.0},
                    stage_name="bayesian",
                    stage_round=10,
                    volume=100.5,
                    elapsed=20.0,
                )
            ],
        )
        self.assertEqual(transition.action, "advance_stage")
        self.assertEqual(transition.stage_name, "verification")
        self.assertEqual(transition.stage_round, 1)

    def test_verification_round_duplicates_top_four_candidates(self):
        state = self.strategy.initial_state(self.objective)
        history = [
            self._detail(
                suggestion_id=index,
                params={"flow_rate_aspirate": 100.0 + index, "overaspirate_vol": float(index)},
                stage_name="bayesian",
                stage_round=1,
                volume=100.0 + (index * 0.1),
                elapsed=20.0 + index,
            )
            for index in range(1, 7)
        ]
        suggestions = self.strategy.generate_round(
            stage_name="verification",
            stage_round=1,
            parameter_schema=self.schema,
            objective_config=self.objective,
            override_config={"budget.quadrant": "Q4", "budget.plate_id": "plate-77"},
            state_json=state,
            history=history,
        )
        self.assertEqual(len(suggestions), 8)
        self.assertEqual(len({tuple(sorted(item["params"].items())) for item in suggestions}), 4)
        counts = {}
        for item in suggestions:
            key = tuple(sorted(item["params"].items()))
            counts[key] = counts.get(key, 0) + 1
        self.assertEqual(sorted(counts.values()), [2, 2, 2, 2])
        self.assertEqual(suggestions[0]["suggestor_type"], "top_candidate_duplicate")
        self.assertEqual([item["metadata_json"]["well"] for item in suggestions], ["B24", "D24", "F24", "H24", "J24", "L24", "N24", "P24"])
        self.assertEqual(suggestions[0]["metadata_json"]["plate_id"], "plate-77")

    def test_verification_round_completes_using_grouped_duplicate_results(self):
        state = self.strategy.initial_state(self.objective)
        transition = self.strategy.on_round_complete(
            campaign={"objective_config": self.objective, "override_config": {}, "state_json": state},
            stage_name="verification",
            stage_round=1,
            suggestion_details=[
                self._detail(
                    suggestion_id=101,
                    source_suggestion_id=11,
                    params={"flow_rate_aspirate": 100.0, "overaspirate_vol": 2.0},
                    stage_name="verification",
                    stage_round=1,
                    volume=101.0,
                    elapsed=18.0,
                ),
                self._detail(
                    suggestion_id=102,
                    source_suggestion_id=11,
                    params={"flow_rate_aspirate": 100.0, "overaspirate_vol": 2.0},
                    stage_name="verification",
                    stage_round=1,
                    volume=99.0,
                    elapsed=20.0,
                ),
                self._detail(
                    suggestion_id=103,
                    source_suggestion_id=12,
                    params={"flow_rate_aspirate": 120.0, "overaspirate_vol": 3.0},
                    stage_name="verification",
                    stage_round=1,
                    volume=104.0,
                    elapsed=16.0,
                ),
                self._detail(
                    suggestion_id=104,
                    source_suggestion_id=12,
                    params={"flow_rate_aspirate": 120.0, "overaspirate_vol": 3.0},
                    stage_name="verification",
                    stage_round=1,
                    volume=105.0,
                    elapsed=17.0,
                ),
            ],
        )
        self.assertEqual(transition.action, "complete")
        self.assertEqual(transition.state_json["stop_reason"], "verification_complete")
        self.assertEqual(
            transition.state_json["best_candidate"]["params"],
            {"flow_rate_aspirate": 100.0, "overaspirate_vol": 2.0},
        )


if __name__ == "__main__":
    unittest.main()
