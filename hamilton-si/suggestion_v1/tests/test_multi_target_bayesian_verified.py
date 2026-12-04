import unittest
from unittest.mock import patch

from suggestion_v1.strategies.multi_target_bayesian_verified import MultiTargetBayesianVerifiedStrategy


class MultiTargetBayesianVerifiedStrategyTests(unittest.TestCase):
    def setUp(self):
        self.strategy = MultiTargetBayesianVerifiedStrategy()
        self.schema = {
            "flow_rate_aspirate": {"type": "float", "min": 1, "max": 500, "round_to": 0.1},
            "overaspirate_vol": {"type": "float", "min": 0, "max": 20, "round_to": 0.1},
            "blowout_vol": {"type": "float", "min": 0, "max": 10, "round_to": 0.1},
        }
        self.objective = {"target_volumes_ul": [100.0, 50.0]}

    def test_descriptor_defaults_match_three_target_transfer_plan(self):
        descriptor = self.strategy.descriptor()
        objective_defaults = descriptor["objective_config_defaults"]
        override_defaults = descriptor["override_config_defaults"]
        hint_keys = {item["key"] for item in descriptor["override_config_hints"]}

        self.assertEqual(objective_defaults["target_volumes_ul"], [150.0, 100.0, 70.0])
        self.assertEqual(override_defaults["transfer.volume_dependent_params"], ["overaspirate_vol"])
        self.assertFalse(override_defaults["bootstrap.later_targets_enabled"])

        planned_total = (
            int(override_defaults["ax.sobol_trials"])
            + (int(override_defaults["target.0.bayesian.round_size"]) * int(override_defaults["target.0.bayesian.max_rounds"]))
            + ((len(objective_defaults["target_volumes_ul"]) - 1) * int(override_defaults["bayesian.round_size"]) * int(override_defaults["bayesian.max_rounds"]))
            + len(objective_defaults["target_volumes_ul"])
        )
        self.assertEqual(planned_total, 96)

        self.assertIn("ax.sobol_trials", hint_keys)
        self.assertIn("bootstrap.round_size", hint_keys)
        self.assertIn("bootstrap.later_targets_enabled", hint_keys)
        self.assertIn("transfer.volume_dependent_params", hint_keys)
        self.assertIn("bayesian.min_rounds_before_verify", hint_keys)
        self.assertIn("target.0.bayesian.round_size", hint_keys)
        self.assertIn("target.0.bayesian.max_rounds", hint_keys)
        self.assertIn("target.0.bayesian.min_rounds_before_verify", hint_keys)
        self.assertIn("verification.checkpoint_enabled", hint_keys)

    def _complete_detail(self, *, params, target_index=0, target_volume_ul=100.0, volume_values=(100.1,), elapsed_values=(20.0,), stage_name="bootstrap", stage_round=1):
        analyzed = []
        for replicate_index, value in enumerate(volume_values, start=1):
            analyzed.append({"metric": "volume_ul", "value": value, "accepted": True, "replicate_index": replicate_index})
        for replicate_index, value in enumerate(elapsed_values, start=1):
            analyzed.append({"metric": "elapsed_s", "value": value, "accepted": True, "replicate_index": replicate_index})
        return {
            "suggestion_id": 1,
            "params": dict(params),
            "fixed_context": {"target_index": target_index, "target_volume_ul": target_volume_ul},
            "target_index": target_index,
            "target_volume_ul": target_volume_ul,
            "analyzed_results": analyzed,
            "completion": {"is_complete": True},
            "stage_name": stage_name,
            "stage_round": stage_round,
        }

    def test_bootstrap_generation_uses_modeled_target_volume_and_tracks_sobol(self):
        state = self.strategy.initial_state(self.objective)
        with patch.object(
            self.strategy,
            "generate_optimizer_suggestions",
            return_value=[
                {
                    "params": {"flow_rate_aspirate": 100.0, "overaspirate_vol": 2.0, "blowout_vol": 1.0},
                    "fixed_context": {"target_index": 0, "target_volume_ul": 100.0},
                    "suggestor_type": "ax_multi_objective",
                    "result_requirements": {"replicates": 1, "required_metrics": ["volume_ul", "elapsed_s"]},
                },
                {
                    "params": {"flow_rate_aspirate": 120.0, "overaspirate_vol": 3.0, "blowout_vol": 1.5},
                    "fixed_context": {"target_index": 0, "target_volume_ul": 100.0},
                    "suggestor_type": "ax_multi_objective",
                    "result_requirements": {"replicates": 1, "required_metrics": ["volume_ul", "elapsed_s"]},
                },
            ],
        ) as mock_generate:
            suggestions = self.strategy.generate_round(
                stage_name="bootstrap",
                stage_round=1,
                parameter_schema=self.schema,
                objective_config=self.objective,
                override_config={"ax.sobol_trials": 5, "bootstrap.round_size": 2},
                state_json=state,
                history=[],
            )
        self.assertEqual(len(suggestions), 2)
        self.assertEqual(state["sobol_generated_count"], 2)
        kwargs = mock_generate.call_args.kwargs
        self.assertEqual(kwargs["optimizer_config"]["fixed_generation_params"]["target_volume_ul"], 100.0)
        self.assertEqual(kwargs["optimizer_config"]["objective_mode"], "multi")
        self.assertEqual(kwargs["optimizer_config"]["hidden_param_names"], ["target_volume_ul"])

    def test_later_target_freezes_non_volume_dependent_params(self):
        state = self.strategy.initial_state(self.objective)
        state["current_target_index"] = 1
        state["current_target_volume_ul"] = 50.0
        state["accepted_candidates_by_target"] = {
            "0": {
                "params": {
                    "flow_rate_aspirate": 125.0,
                    "overaspirate_vol": 4.0,
                    "blowout_vol": 1.0,
                }
            }
        }
        with patch.object(
            self.strategy,
            "generate_optimizer_suggestions",
            return_value=[
                {
                    "params": {"flow_rate_aspirate": 125.0, "overaspirate_vol": 4.5, "blowout_vol": 1.0},
                    "fixed_context": {"target_index": 1, "target_volume_ul": 50.0},
                    "suggestor_type": "ax_single_objective",
                    "result_requirements": {"replicates": 1, "required_metrics": ["volume_ul", "elapsed_s"]},
                }
            ],
        ) as mock_generate:
            self.strategy.generate_round(
                stage_name="bayesian_explore",
                stage_round=1,
                parameter_schema=self.schema,
                objective_config=self.objective,
                override_config={"transfer.volume_dependent_params": ["overaspirate_vol"]},
                state_json=state,
                history=[],
            )
        fixed_generation_params = mock_generate.call_args.kwargs["optimizer_config"]["fixed_generation_params"]
        self.assertEqual(fixed_generation_params["target_volume_ul"], 50.0)
        self.assertEqual(fixed_generation_params["flow_rate_aspirate"], 125.0)
        self.assertEqual(fixed_generation_params["blowout_vol"], 1.0)
        self.assertNotIn("overaspirate_vol", fixed_generation_params)

    def test_later_target_can_freeze_all_device_params_except_target_volume_context(self):
        state = self.strategy.initial_state(self.objective)
        state["current_target_index"] = 1
        state["current_target_volume_ul"] = 50.0
        state["accepted_candidates_by_target"] = {
            "0": {
                "params": {
                    "flow_rate_aspirate": 125.0,
                    "overaspirate_vol": 4.0,
                    "blowout_vol": 1.0,
                }
            }
        }
        with patch.object(
            self.strategy,
            "generate_optimizer_suggestions",
            return_value=[
                {
                    "params": {"flow_rate_aspirate": 125.0, "overaspirate_vol": 4.0, "blowout_vol": 1.0},
                    "fixed_context": {"target_index": 1, "target_volume_ul": 50.0},
                    "suggestor_type": "ax_single_objective",
                    "result_requirements": {"replicates": 1, "required_metrics": ["volume_ul", "elapsed_s"]},
                }
            ],
        ) as mock_generate:
            self.strategy.generate_round(
                stage_name="bayesian_explore",
                stage_round=1,
                parameter_schema=self.schema,
                objective_config=self.objective,
                override_config={
                    "transfer.frozen_params_after_first_target": [
                        "flow_rate_aspirate",
                        "overaspirate_vol",
                        "blowout_vol",
                    ]
                },
                state_json=state,
                history=[],
            )
        fixed_generation_params = mock_generate.call_args.kwargs["optimizer_config"]["fixed_generation_params"]
        self.assertEqual(
            fixed_generation_params,
            {
                "target_volume_ul": 50.0,
                "flow_rate_aspirate": 125.0,
                "overaspirate_vol": 4.0,
                "blowout_vol": 1.0,
            },
        )

    def test_bootstrap_round_completes_into_bayesian_when_sobol_limit_reached(self):
        state = self.strategy.initial_state(self.objective)
        state["sobol_generated_count"] = 2
        transition = self.strategy.on_round_complete(
            campaign={
                "objective_config": self.objective,
                "override_config": {"ax.sobol_trials": 2},
                "state_json": state,
            },
            stage_name="bootstrap",
            stage_round=1,
            suggestion_details=[
                self._complete_detail(params={"flow_rate_aspirate": 100.0, "overaspirate_vol": 2.0, "blowout_vol": 1.0})
            ],
        )
        self.assertEqual(transition.action, "advance_stage")
        self.assertEqual(transition.stage_name, "bayesian_explore")

    def test_target_specific_bayesian_round_limit_controls_when_later_target_verifies(self):
        state = self.strategy.initial_state(self.objective)
        state["current_target_index"] = 1
        state["current_target_volume_ul"] = 50.0
        transition = self.strategy.on_round_complete(
            campaign={
                "objective_config": self.objective,
                "override_config": {
                    "bayesian.max_rounds": 22,
                    "bayesian.min_rounds_before_verify": 22,
                    "target.1.bayesian.max_rounds": 18,
                    "target.1.bayesian.min_rounds_before_verify": 18,
                },
                "state_json": state,
            },
            stage_name="bayesian_explore",
            stage_round=18,
            suggestion_details=[
                self._complete_detail(
                    params={"flow_rate_aspirate": 125.0, "overaspirate_vol": 4.0, "blowout_vol": 1.0},
                    target_index=1,
                    target_volume_ul=50.0,
                    stage_name="bayesian_explore",
                    stage_round=18,
                    volume_values=(50.0,),
                    elapsed_values=(20.0,),
                )
            ],
        )
        self.assertEqual(transition.action, "advance_stage")
        self.assertEqual(transition.stage_name, "verification")
        self.assertEqual(
            transition.state_json["verification_context"],
            {
                "source_stage_round": 18,
                "trigger_stage_round": 18,
                "candidate_stage_round": 18,
                "candidate_suggestion_id": 1,
                "kind": "terminal",
            },
        )

    def test_verification_uses_best_historical_candidate_not_latest_round_candidate(self):
        state = self.strategy.initial_state(self.objective)
        state["history"] = [
            {
                "target_index": 0,
                "target_volume_ul": 100.0,
                "stage_name": "bayesian_explore",
                "stage_round": 1,
                "best": {
                    "suggestion_id": 41,
                    "params": {"flow_rate_aspirate": 90.0, "overaspirate_vol": 2.0, "blowout_vol": 1.0},
                    "target_index": 0,
                    "target_volume_ul": 100.0,
                    "stage_name": "bayesian_explore",
                    "stage_round": 1,
                    "mean_volume_ul": 100.2,
                    "error_abs_ul": 0.2,
                    "mean_elapsed_s": 24.0,
                    "replicate_count": 1,
                    "cv_volume_pct": None,
                    "verification_status": None,
                },
            }
        ]
        transition = self.strategy.on_round_complete(
            campaign={
                "objective_config": self.objective,
                "override_config": {
                    "bayesian.max_rounds": 5,
                    "bayesian.min_rounds_before_verify": 5,
                },
                "state_json": state,
            },
            stage_name="bayesian_explore",
            stage_round=5,
            suggestion_details=[
                self._complete_detail(
                    params={"flow_rate_aspirate": 130.0, "overaspirate_vol": 5.0, "blowout_vol": 2.0},
                    stage_name="bayesian_explore",
                    stage_round=5,
                    volume_values=(110.0,),
                    elapsed_values=(20.0,),
                )
            ],
        )
        self.assertEqual(transition.action, "advance_stage")
        self.assertEqual(transition.stage_name, "verification")
        self.assertEqual(transition.state_json["verification_candidate"]["suggestion_id"], 41)
        self.assertEqual(transition.state_json["verification_context"]["trigger_stage_round"], 5)
        self.assertEqual(transition.state_json["verification_context"]["candidate_stage_round"], 1)
        self.assertEqual(transition.state_json["verification_context"]["kind"], "terminal")

    def test_checkpoint_verification_triggers_on_low_error_before_max_rounds(self):
        state = self.strategy.initial_state(self.objective)
        transition = self.strategy.on_round_complete(
            campaign={
                "objective_config": self.objective,
                "override_config": {
                    "bayesian.max_rounds": 20,
                    "bayesian.min_rounds_before_verify": 1,
                    "verification.checkpoint_enabled": True,
                    "verification.checkpoint_max_error_abs_ul": 2.0,
                    "verification.checkpoint_max_per_target": 2,
                },
                "state_json": state,
            },
            stage_name="bayesian_explore",
            stage_round=2,
            suggestion_details=[
                self._complete_detail(
                    params={"flow_rate_aspirate": 100.0, "overaspirate_vol": 2.0, "blowout_vol": 1.0},
                    stage_name="bayesian_explore",
                    stage_round=2,
                    volume_values=(100.15,),
                    elapsed_values=(20.0,),
                )
            ],
        )
        self.assertEqual(transition.action, "advance_stage")
        self.assertEqual(transition.stage_name, "verification")
        self.assertEqual(transition.state_json["verification_context"]["kind"], "checkpoint")

    def test_verification_failure_returns_to_exploration_when_budget_remains(self):
        state = self.strategy.initial_state(self.objective)
        state["verification_candidate"] = {
            "params": {"flow_rate_aspirate": 100.0, "overaspirate_vol": 2.0, "blowout_vol": 1.0}
        }
        state["verification_context"] = {"source_stage_round": 1}
        transition = self.strategy.on_round_complete(
            campaign={
                "objective_config": self.objective,
                "override_config": {"bayesian.max_rounds": 3, "verification.replicates": 2, "verification.max_error_pct": 5.0},
                "state_json": state,
            },
            stage_name="verification",
            stage_round=1,
            suggestion_details=[
                self._complete_detail(
                    params={"flow_rate_aspirate": 100.0, "overaspirate_vol": 2.0, "blowout_vol": 1.0},
                    volume_values=(106.0, 107.0),
                    elapsed_values=(20.0, 21.0),
                    stage_name="verification",
                )
            ],
        )
        self.assertEqual(transition.action, "advance_stage")
        self.assertEqual(transition.stage_name, "bayesian_explore")
        self.assertEqual(transition.stage_round, 2)

    def test_verification_failure_resumes_after_trigger_round_not_candidate_round(self):
        state = self.strategy.initial_state(self.objective)
        state["verification_candidate"] = {
            "suggestion_id": 41,
            "stage_round": 1,
            "params": {"flow_rate_aspirate": 100.0, "overaspirate_vol": 2.0, "blowout_vol": 1.0},
        }
        state["verification_context"] = {
            "source_stage_round": 4,
            "trigger_stage_round": 4,
            "candidate_stage_round": 1,
            "candidate_suggestion_id": 41,
        }
        transition = self.strategy.on_round_complete(
            campaign={
                "objective_config": self.objective,
                "override_config": {"bayesian.max_rounds": 6, "verification.replicates": 2, "verification.max_error_pct": 5.0},
                "state_json": state,
            },
            stage_name="verification",
            stage_round=1,
            suggestion_details=[
                self._complete_detail(
                    params={"flow_rate_aspirate": 100.0, "overaspirate_vol": 2.0, "blowout_vol": 1.0},
                    volume_values=(106.0, 107.0),
                    elapsed_values=(20.0, 21.0),
                    stage_name="verification",
                )
            ],
        )
        self.assertEqual(transition.action, "advance_stage")
        self.assertEqual(transition.stage_name, "bayesian_explore")
        self.assertEqual(transition.stage_round, 5)

    def test_verification_failure_can_stop_campaign_at_budget_limit(self):
        state = self.strategy.initial_state(self.objective)
        state["verification_candidate"] = {
            "params": {"flow_rate_aspirate": 100.0, "overaspirate_vol": 2.0, "blowout_vol": 1.0}
        }
        state["verification_context"] = {"source_stage_round": 3}
        transition = self.strategy.on_round_complete(
            campaign={
                "objective_config": self.objective,
                "override_config": {"bayesian.max_rounds": 3, "verification.replicates": 2, "verification.max_error_pct": 5.0},
                "state_json": state,
            },
            stage_name="verification",
            stage_round=1,
            suggestion_details=[
                self._complete_detail(
                    params={"flow_rate_aspirate": 100.0, "overaspirate_vol": 2.0, "blowout_vol": 1.0},
                    volume_values=(106.0, 107.0),
                    elapsed_values=(20.0, 21.0),
                    stage_name="verification",
                )
            ],
        )
        self.assertEqual(transition.action, "stop")
        self.assertEqual(transition.state_json["stop_reason"], "verification_failed")

    def test_verification_uses_target_specific_percent_threshold_override(self):
        state = self.strategy.initial_state(self.objective)
        state["current_target_index"] = 1
        state["current_target_volume_ul"] = 50.0
        state["verification_candidate"] = {
            "params": {"flow_rate_aspirate": 100.0, "overaspirate_vol": 2.0, "blowout_vol": 1.0}
        }
        state["verification_context"] = {"source_stage_round": 2}
        transition = self.strategy.on_round_complete(
            campaign={
                "objective_config": self.objective,
                "override_config": {
                    "bayesian.max_rounds": 2,
                    "verification.replicates": 2,
                    "verification.max_error_pct": 5.0,
                    "target.1.verification.max_error_pct": 3.0,
                },
                "state_json": state,
            },
            stage_name="verification",
            stage_round=1,
            suggestion_details=[
                self._complete_detail(
                    params={"flow_rate_aspirate": 100.0, "overaspirate_vol": 2.0, "blowout_vol": 1.0},
                    target_index=1,
                    target_volume_ul=50.0,
                    volume_values=(52.0, 52.0),
                    elapsed_values=(20.0, 21.0),
                    stage_name="verification",
                )
            ],
        )
        self.assertEqual(transition.action, "stop")
        self.assertEqual(transition.state_json["stop_reason"], "verification_failed")

    def test_verification_supports_legacy_absolute_error_threshold_override(self):
        state = self.strategy.initial_state(self.objective)
        state["verification_candidate"] = {
            "params": {"flow_rate_aspirate": 100.0, "overaspirate_vol": 2.0, "blowout_vol": 1.0}
        }
        state["verification_context"] = {"source_stage_round": 1}
        transition = self.strategy.on_round_complete(
            campaign={
                "objective_config": self.objective,
                "override_config": {
                    "bayesian.max_rounds": 3,
                    "verification.replicates": 2,
                    "verification.max_error_abs_ul": 1.0,
                },
                "state_json": state,
            },
            stage_name="verification",
            stage_round=1,
            suggestion_details=[
                self._complete_detail(
                    params={"flow_rate_aspirate": 100.0, "overaspirate_vol": 2.0, "blowout_vol": 1.0},
                    volume_values=(100.0, 102.5),
                    elapsed_values=(20.0, 21.0),
                    stage_name="verification",
                )
            ],
        )
        self.assertEqual(transition.action, "advance_stage")
        self.assertEqual(transition.stage_name, "bayesian_explore")
        self.assertEqual(transition.stage_round, 2)


if __name__ == "__main__":
    unittest.main()
