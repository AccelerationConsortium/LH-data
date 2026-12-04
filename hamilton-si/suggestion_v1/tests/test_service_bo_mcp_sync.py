import unittest
from unittest.mock import patch

from suggestion_v1.optimizers.registry import OptimizerRegistry
from suggestion_v1.service import SuggestionService
from suggestion_v1.strategies.base import StageTransition
from suggestion_v1.strategies.budgeted_bo_mcp_verification import BudgetedBoMcpVerificationStrategy
from suggestion_v1.strategies.bo_mcp_only import BoMcpOnlyStrategy
from suggestion_v1.strategies.registry import StrategyRegistry


class _BoMcpRepo:
    def __init__(self, campaign, suggestions, *, device=None, analyzed_results=None):
        self.campaign = dict(campaign)
        self.suggestions = {item["suggestion_id"]: dict(item) for item in suggestions}
        self.device = dict(device or {"device_id": campaign["device_id"], "parameter_schema": {}})
        self.analyzed_results = {key: list(value) for key, value in (analyzed_results or {}).items()}
        self.updated_campaign_metadata = None
        self.updated_suggestion_metadata = None
        self.completed_campaign_id = None
        self._next_suggestion_id = max(self.suggestions, default=0) + 1

    def get_campaign(self, campaign_id):
        if campaign_id != self.campaign["campaign_id"]:
            raise KeyError(campaign_id)
        return dict(self.campaign)

    def get_active_campaign_for_device(self, device_id):
        if self.campaign["status"] == "active" and self.campaign["device_id"] == device_id:
            return dict(self.campaign)
        return None

    def get_round_suggestions(self, campaign_id, stage_name, stage_round, target_index=None):
        return self.list_campaign_suggestions(
            campaign_id,
            stage_name=stage_name,
            stage_round=stage_round,
            target_index=target_index,
        )

    def list_campaign_suggestions(self, campaign_id, stage_name=None, stage_round=None, status=None, target_index=None):
        items = []
        for suggestion in self.suggestions.values():
            if suggestion["campaign_id"] != campaign_id:
                continue
            if stage_name is not None and suggestion["stage_name"] != stage_name:
                continue
            if stage_round is not None and suggestion["stage_round"] != stage_round:
                continue
            if status is not None and suggestion["status"] != status:
                continue
            if target_index is not None and suggestion["target_index"] != target_index:
                continue
            items.append(dict(suggestion))
        return items

    def get_device(self, device_id):
        if device_id != self.device["device_id"]:
            raise KeyError(device_id)
        return dict(self.device)

    def update_campaign_progress(
        self,
        campaign_id,
        *,
        status=None,
        current_stage_name=None,
        current_stage_round=None,
        state_json=None,
        metadata_json=None,
        completed=False,
    ):
        if campaign_id != self.campaign["campaign_id"]:
            raise KeyError(campaign_id)
        if status is not None:
            self.campaign["status"] = status
        if current_stage_name is not None:
            self.campaign["current_stage_name"] = current_stage_name
        if current_stage_round is not None:
            self.campaign["current_stage_round"] = current_stage_round
        if state_json is not None:
            self.campaign["state_json"] = dict(state_json)
        if metadata_json is not None:
            self.campaign["metadata_json"] = dict(metadata_json)

    def update_campaign_metadata(self, campaign_id, metadata_json):
        if campaign_id != self.campaign["campaign_id"]:
            raise KeyError(campaign_id)
        self.updated_campaign_metadata = dict(metadata_json)
        self.campaign["metadata_json"] = dict(metadata_json)

    def generate_round_if_missing(self, campaign_id, stage_name, stage_round, suggestions, target_index=None):
        existing = self.get_round_suggestions(campaign_id, stage_name, stage_round, target_index=target_index)
        if existing:
            return existing
        created = []
        for suggestion in suggestions:
            item = {
                "suggestion_id": self._next_suggestion_id,
                "campaign_id": campaign_id,
                "stage_name": stage_name,
                "stage_round": stage_round,
                "target_index": suggestion["fixed_context"]["target_index"],
                "target_volume_ul": suggestion["fixed_context"]["target_volume_ul"],
                "fixed_context": dict(suggestion["fixed_context"]),
                "metadata_json": dict(suggestion.get("metadata_json", {})),
                "params": dict(suggestion["params"]),
                "suggestor_type": suggestion["suggestor_type"],
                "result_requirements": dict(suggestion["result_requirements"]),
                "status": "available",
            }
            self.suggestions[self._next_suggestion_id] = item
            created.append(dict(item))
            self._next_suggestion_id += 1
        return created

    def get_suggestion(self, suggestion_id):
        return dict(self.suggestions[suggestion_id])

    def list_raw_results(self, suggestion_id):
        return []

    def list_analyzed_results(self, suggestion_id):
        return list(self.analyzed_results.get(suggestion_id, []))

    def update_suggestion_metadata(self, suggestion_id, metadata_json):
        self.updated_suggestion_metadata = {"suggestion_id": suggestion_id, "metadata_json": dict(metadata_json)}
        self.suggestions[suggestion_id]["metadata_json"] = dict(metadata_json)

    def close_suggestion(self, suggestion_id):
        self.suggestions[suggestion_id]["status"] = "closed"

    def complete_campaign(self, campaign_id, state_json):
        self.completed_campaign_id = campaign_id
        self.campaign["status"] = "completed"
        self.campaign["state_json"] = dict(state_json)


class ServiceBoMcpSyncTests(unittest.TestCase):
    owner_id = "00000000-0000-0000-0000-000000000001"

    def _build_service(self, repo):
        strategy = BoMcpOnlyStrategy()
        optimizer_registry = OptimizerRegistry([])
        strategy.bind_optimizer_registry(optimizer_registry)
        strategy_registry = StrategyRegistry([strategy])
        return strategy, SuggestionService(
            repository=repo,
            strategy_registry=strategy_registry,
            optimizer_registry=optimizer_registry,
        )

    def test_request_suggestions_creates_remote_bo_mcp_campaign_once(self):
        campaign = {
            "campaign_id": 31,
            "name": "bo-mcp service",
            "device_id": 8,
            "liquid_id": 2,
            "status": "active",
            "strategy_name": "bo_mcp_only",
            "objective_config": {"target_volume_ul": 100.0},
            "override_config": {"bo_mcp.sse_url": "http://bo.example/sse", "bo_mcp.owner_id": self.owner_id},
            "state_json": {
                "targets": [{"target_index": 0, "target_volume_ul": 100.0}],
                "current_target_index": 0,
                "current_target_volume_ul": 100.0,
                "best_candidates_by_target": {},
                "history": [],
                "optimizers": {},
                "strategy_state": {},
            },
            "metadata_json": {},
            "current_stage_name": "bayesian",
            "current_stage_round": 1,
        }
        repo = _BoMcpRepo(
            campaign,
            [],
            device={"device_id": 8, "parameter_schema": {"x": {"type": "float", "min": 0.0, "max": 1.0}}},
        )
        strategy, service = self._build_service(repo)
        generated = [
            {
                "params": {"x": 0.4},
                "fixed_context": {"target_index": 0, "target_volume_ul": 100.0},
                "metadata_json": {"bo_mcp": {"remote_suggestion_id": "remote-suggestion-1"}},
                "suggestor_type": "bo_mcp_multi_objective",
                "result_requirements": {"replicates": 1, "required_metrics": ["volume_ul", "elapsed_s"]},
            }
        ]
        with patch(
            "suggestion_v1.optimizers.bo_mcp_adapter.build_bo_mcp_campaign_metadata",
            return_value={"bo_mcp": {"remote_campaign_id": "remote-campaign", "sse_url": "http://bo.example/sse", "owner_id": self.owner_id}},
        ):
            with patch.object(strategy, "generate_round", return_value=generated) as mock_generate:
                response = service.request_suggestions(8)

        self.assertEqual(response["campaign_id"], 31)
        self.assertEqual(repo.updated_campaign_metadata["bo_mcp"]["remote_campaign_id"], "remote-campaign")
        self.assertEqual(mock_generate.call_args.kwargs["override_config"]["bo_mcp.remote_campaign_id"], "remote-campaign")
        self.assertEqual(len(response["suggestions"]), 1)

    def test_refresh_submits_bo_mcp_result_before_closing_suggestion(self):
        campaign = {
            "campaign_id": 44,
            "device_id": 8,
            "liquid_id": 2,
            "status": "active",
            "strategy_name": "bo_mcp_only",
            "objective_config": {"target_volume_ul": 100.0},
            "override_config": {"bo_mcp.sse_url": "http://bo.example/sse", "bo_mcp.owner_id": self.owner_id},
            "state_json": {
                "targets": [{"target_index": 0, "target_volume_ul": 100.0}],
                "current_target_index": 0,
                "current_target_volume_ul": 100.0,
                "best_candidates_by_target": {},
                "history": [],
                "optimizers": {},
                "strategy_state": {},
            },
            "metadata_json": {"bo_mcp": {"remote_campaign_id": "remote-campaign"}},
            "current_stage_name": "bayesian",
            "current_stage_round": 1,
        }
        suggestion = {
            "suggestion_id": 101,
            "campaign_id": 44,
            "stage_name": "bayesian",
            "stage_round": 1,
            "target_index": 0,
            "target_volume_ul": 100.0,
            "fixed_context": {"target_index": 0, "target_volume_ul": 100.0},
            "metadata_json": {"bo_mcp": {"remote_suggestion_id": "remote-suggestion-101"}},
            "params": {"x": 0.8},
            "suggestor_type": "bo_mcp_multi_objective",
            "result_requirements": {"replicates": 1, "required_metrics": ["volume_ul", "elapsed_s"]},
            "status": "available",
        }
        repo = _BoMcpRepo(
            campaign,
            [suggestion],
            analyzed_results={
                101: [
                    {"metric": "volume_ul", "value": 100.5, "accepted": True, "replicate_index": 1},
                    {"metric": "elapsed_s", "value": 17.0, "accepted": True, "replicate_index": 1},
                ]
            },
        )
        strategy, service = self._build_service(repo)
        with patch(
            "suggestion_v1.optimizers.bo_mcp_adapter.submit_bo_mcp_result",
            return_value=(
                {"bo_mcp": {"remote_suggestion_id": "remote-suggestion-101", "result_submission": {"result_ids": ["r1"]}}},
                {"success": True},
            ),
        ):
            with patch.object(strategy, "on_round_complete", return_value=StageTransition(action="complete", state_json=campaign["state_json"])):
                service._refresh_suggestion_and_campaign(suggestion)

        self.assertEqual(repo.updated_suggestion_metadata["suggestion_id"], 101)
        self.assertEqual(repo.suggestions[101]["status"], "closed")
        self.assertEqual(repo.completed_campaign_id, 44)

    def test_budgeted_verification_duplicates_close_without_bo_mcp_submission(self):
        campaign = {
            "campaign_id": 46,
            "device_id": 8,
            "liquid_id": 2,
            "status": "active",
            "strategy_name": "budgeted_bo_mcp_verification",
            "objective_config": {"target_volume_ul": 100.0},
            "override_config": {
                "budget.batch_size": 2,
                "budget.total_suggestions": 4,
                "budget.quadrant": 1,
                "budget.plate_id": "plate-1",
                "verification.top_k": 1,
                "verification.duplicates_per_candidate": 2,
                "bo_mcp.sse_url": "http://mcp:8001/sse",
                "bo_mcp.owner_id": self.owner_id,
            },
            "state_json": {
                "targets": [{"target_index": 0, "target_volume_ul": 100.0}],
                "current_target_index": 0,
                "current_target_volume_ul": 100.0,
                "best_candidates_by_target": {},
                "history": [],
                "optimizers": {},
                "strategy_state": {
                    "sobol": {"completed_rounds": 1},
                    "bayesian": {"completed_rounds": 1},
                    "verification": {"completed_rounds": 0},
                },
                "verification_plan": [],
            },
            "metadata_json": {"bo_mcp": {"remote_campaign_id": "remote-campaign"}},
            "current_stage_name": "verification",
            "current_stage_round": 1,
        }
        suggestions = [
            {
                "suggestion_id": 201,
                "campaign_id": 46,
                "stage_name": "verification",
                "stage_round": 1,
                "target_index": 0,
                "target_volume_ul": 100.0,
                "fixed_context": {
                    "target_index": 0,
                    "target_volume_ul": 100.0,
                    "source_suggestion_id": 101,
                    "verification_rank": 1,
                    "verification_repeat": 1,
                },
                "metadata_json": {"well": "A1", "plate_id": "plate-1", "quadrant": 1},
                "params": {"x": 0.8},
                "suggestor_type": "top_candidate_duplicate",
                "result_requirements": {"replicates": 1, "required_metrics": ["volume_ul", "elapsed_s"]},
                "status": "available",
            },
            {
                "suggestion_id": 202,
                "campaign_id": 46,
                "stage_name": "verification",
                "stage_round": 1,
                "target_index": 0,
                "target_volume_ul": 100.0,
                "fixed_context": {
                    "target_index": 0,
                    "target_volume_ul": 100.0,
                    "source_suggestion_id": 101,
                    "verification_rank": 1,
                    "verification_repeat": 2,
                },
                "metadata_json": {"well": "C1", "plate_id": "plate-1", "quadrant": 1},
                "params": {"x": 0.8},
                "suggestor_type": "top_candidate_duplicate",
                "result_requirements": {"replicates": 1, "required_metrics": ["volume_ul", "elapsed_s"]},
                "status": "available",
            },
        ]
        repo = _BoMcpRepo(
            campaign,
            suggestions,
            analyzed_results={
                201: [
                    {"metric": "volume_ul", "value": 100.0, "accepted": True, "replicate_index": 1},
                    {"metric": "elapsed_s", "value": 11.9, "accepted": True, "replicate_index": 1},
                ],
                202: [
                    {"metric": "volume_ul", "value": 100.2, "accepted": True, "replicate_index": 1},
                    {"metric": "elapsed_s", "value": 12.0, "accepted": True, "replicate_index": 1},
                ],
            },
        )
        strategy = BudgetedBoMcpVerificationStrategy()
        optimizer_registry = OptimizerRegistry([])
        strategy.bind_optimizer_registry(optimizer_registry)
        service = SuggestionService(
            repository=repo,
            strategy_registry=StrategyRegistry([strategy]),
            optimizer_registry=optimizer_registry,
        )

        with patch("suggestion_v1.optimizers.bo_mcp_adapter.submit_bo_mcp_result") as mock_submit:
            service._refresh_suggestion_and_campaign(suggestions[0])
            self.assertEqual(repo.suggestions[201]["status"], "closed")
            self.assertEqual(repo.suggestions[202]["status"], "available")
            self.assertIsNone(repo.completed_campaign_id)

            service._refresh_suggestion_and_campaign(suggestions[1])

        mock_submit.assert_not_called()
        self.assertEqual(repo.suggestions[201]["status"], "closed")
        self.assertEqual(repo.suggestions[202]["status"], "closed")
        self.assertEqual(repo.completed_campaign_id, 46)
        self.assertEqual(repo.campaign["status"], "completed")

    def test_budgeted_bo_mcp_campaign_bootstrap_uses_budget_batch_size(self):
        campaign = {
            "campaign_id": 45,
            "name": "budgeted bo-mcp service",
            "device_id": 8,
            "liquid_id": 2,
            "status": "active",
            "strategy_name": "budgeted_bo_mcp_verification",
            "objective_config": {"target_volume_ul": 100.0},
            "override_config": {
                "budget.batch_size": 8,
                "budget.total_suggestions": 96,
                "budget.quadrant": 1,
                "budget.plate_id": "plate-1",
                "bo_mcp.sse_url": "http://mcp:8001/sse",
                "bo_mcp.owner_id": self.owner_id,
            },
            "state_json": {
                "targets": [{"target_index": 0, "target_volume_ul": 100.0}],
                "current_target_index": 0,
                "current_target_volume_ul": 100.0,
                "best_candidates_by_target": {},
                "history": [],
                "optimizers": {},
                "strategy_state": {},
            },
            "metadata_json": {},
            "current_stage_name": "sobol",
            "current_stage_round": 1,
        }
        repo = _BoMcpRepo(
            campaign,
            [],
            device={"device_id": 8, "parameter_schema": {"x": {"type": "float", "min": 0.0, "max": 1.0}}},
        )
        strategy = BudgetedBoMcpVerificationStrategy()
        optimizer_registry = OptimizerRegistry([])
        strategy.bind_optimizer_registry(optimizer_registry)
        service = SuggestionService(
            repository=repo,
            strategy_registry=StrategyRegistry([strategy]),
            optimizer_registry=optimizer_registry,
        )
        generated = [
            {
                "params": {"x": 0.4},
                "fixed_context": {"target_index": 0, "target_volume_ul": 100.0},
                "metadata_json": {"bo_mcp": {"remote_suggestion_id": "remote-suggestion-1"}},
                "suggestor_type": "bo_mcp_multi_objective",
                "result_requirements": {"replicates": 1, "required_metrics": ["volume_ul", "elapsed_s"]},
            }
        ]
        with patch(
            "suggestion_v1.optimizers.bo_mcp_adapter.build_bo_mcp_campaign_metadata",
            return_value={"bo_mcp": {"remote_campaign_id": "remote-campaign", "sse_url": "http://mcp:8001/sse", "owner_id": self.owner_id}},
        ) as mock_build:
            with patch.object(strategy, "generate_round", return_value=generated):
                service.request_suggestions(8)

        self.assertEqual(mock_build.call_args.kwargs["batch_size"], 8)


if __name__ == "__main__":
    unittest.main()
