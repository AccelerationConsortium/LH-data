import unittest
from types import SimpleNamespace
from unittest.mock import patch

from suggestion_v1.optimizers.bo_mcp_adapter import (
    _parse_tool_result,
    _history_objectives,
    build_bo_mcp_campaign_metadata,
    generate_bo_mcp_suggestions,
    parameter_schema_to_bo_mcp,
    submit_bo_mcp_result,
)


class BoMcpAdapterTests(unittest.TestCase):
    owner_id = "00000000-0000-0000-0000-000000000001"

    def test_parameter_schema_to_bo_mcp_maps_numeric_and_choice_types(self):
        params = parameter_schema_to_bo_mcp(
            {
                "flow_rate": {"type": "float", "min": 1, "max": 10},
                "cycles": {"type": "int", "min": 1, "max": 5, "values": [1, 3, 5]},
                "tip": {"type": "choice", "choices": ["a", "b"]},
            }
        )
        self.assertEqual(len(params), 3)
        self.assertEqual(params[0]["name"], "flow_rate")
        self.assertEqual(params[1]["type"], "discrete")
        self.assertEqual(params[1]["values"], [1, 3, 5])
        self.assertEqual(params[2]["type"], "categorical")

    def test_history_objectives_extracts_volume_and_time(self):
        detail = {
            "suggestion_id": 1,
            "params": {"x": 1},
            "fixed_context": {"target_index": 0, "target_volume_ul": 100},
            "target_index": 0,
            "target_volume_ul": 100,
            "analyzed_results": [
                {"metric": "volume_ul", "value": 101.5, "accepted": True},
                {"metric": "elapsed_s", "value": 25.0, "accepted": True},
            ],
            "completion": {"is_complete": True},
            "stage_name": "bayesian",
            "stage_round": 1,
        }
        objectives = _history_objectives(detail, 100.0)
        self.assertEqual(objectives["volume_error_abs_ul"], 1.5)
        self.assertEqual(objectives["elapsed_s"], 25.0)

    def test_build_bo_mcp_campaign_metadata_creates_remote_campaign(self):
        campaign = {
            "campaign_id": 11,
            "name": "remote-bo",
            "device_id": 2,
            "liquid_id": 7,
            "override_config": {"bo_mcp.sse_url": "http://bo.example/sse", "bo_mcp.owner_id": self.owner_id},
            "metadata_json": {},
        }
        with patch(
            "suggestion_v1.optimizers.bo_mcp_adapter.call_bo_mcp_tool",
            return_value={"success": True, "campaign_id": "remote-campaign", "spec_id": "remote-spec"},
        ) as mock_call:
            metadata = build_bo_mcp_campaign_metadata(
                campaign=campaign,
                parameter_schema={"x": {"type": "float", "min": 0.0, "max": 1.0}},
                objective_mode="multi",
                batch_size=3,
                target_volume_ul=100.0,
            )

        self.assertEqual(metadata["bo_mcp"]["remote_campaign_id"], "remote-campaign")
        self.assertEqual(metadata["bo_mcp"]["remote_spec_id"], "remote-spec")
        self.assertEqual(metadata["bo_mcp"]["objective_mode"], "multi")
        self.assertEqual(metadata["bo_mcp"]["batch_size"], 3)
        self.assertEqual(mock_call.call_args.args[0], "bo_create_campaign")
        intake = mock_call.call_args.args[1]["intake_data"]
        self.assertEqual([item["name"] for item in intake["objectives"]], ["volume_error_abs_ul", "elapsed_s"])

    def test_generate_bo_mcp_suggestions_maps_remote_batch_and_progress(self):
        state = {}
        with patch(
            "suggestion_v1.optimizers.bo_mcp_adapter.call_bo_mcp_tool",
            return_value={
                "success": True,
                "iteration": 4,
                "suggestions": [
                    {
                        "id": "remote-suggestion-1",
                        "parameter_values": {"x": 0.25},
                        "provenance": {
                            "iteration": 4,
                            "batch_index": 0,
                            "generation_method": "bayesian_optimization",
                            "model_type": "SingleTaskGP",
                        },
                        "created_at": "2026-03-26T12:00:00Z",
                    }
                ],
                "method_selection": {"warnings": [], "model_type": "SingleTaskGP"},
            },
        ):
            generated = generate_bo_mcp_suggestions(
                parameter_schema={"x": {"type": "float", "min": 0.0, "max": 1.0}},
                target_volume_ul=100.0,
                suggestion_details=[],
                round_size=1,
                fixed_context={"target_index": 0, "target_volume_ul": 100.0},
                result_requirements={"replicates": 1, "required_metrics": ["volume_ul", "elapsed_s"]},
                override_config={
                    "bo_mcp.sse_url": "http://bo.example/sse",
                    "bo_mcp.owner_id": self.owner_id,
                },
                objective_mode="multi",
                state_json=state,
                optimizer_config={"remote_campaign_id": "remote-campaign"},
            )

        self.assertEqual(len(generated), 1)
        self.assertEqual(generated[0]["suggestor_type"], "bo_mcp_multi_objective")
        self.assertEqual(generated[0]["metadata_json"]["bo_mcp"]["remote_suggestion_id"], "remote-suggestion-1")
        self.assertEqual(state["bo_mcp_state"]["remote_campaign_id"], "remote-campaign")
        self.assertEqual(state["bo_mcp_progress"]["bo_mcp_state"]["iteration"], 4)

    def test_submit_bo_mcp_result_uses_analyzed_summary(self):
        campaign = {
            "campaign_id": 20,
            "objective_config": {"target_volume_ul": 100.0},
            "override_config": {"bo_mcp.sse_url": "http://bo.example/sse", "bo_mcp.owner_id": self.owner_id},
            "metadata_json": {
                "bo_mcp": {
                    "remote_campaign_id": "remote-campaign",
                    "owner_id": self.owner_id,
                    "sse_url": "http://bo.example/sse",
                    "objective_mode": "multi",
                }
            },
            "state_json": {"current_target_volume_ul": 100.0},
        }
        suggestion_detail = {
            "suggestion_id": 5,
            "params": {"x": 0.8},
            "fixed_context": {"target_index": 0, "target_volume_ul": 100.0},
            "metadata_json": {"bo_mcp": {"remote_suggestion_id": "remote-suggestion-5"}},
            "result_requirements": {"required_metrics": ["volume_ul", "elapsed_s"], "replicates": 1},
            "analyzed_results": [
                {"metric": "volume_ul", "value": 101.2, "accepted": True, "replicate_index": 1},
                {"metric": "elapsed_s", "value": 18.5, "accepted": True, "replicate_index": 1},
            ],
            "completion": {"is_complete": True},
            "stage_name": "bayesian",
            "stage_round": 1,
        }
        with patch(
            "suggestion_v1.optimizers.bo_mcp_adapter.call_bo_mcp_tool",
            return_value={"success": True, "result_ids": ["result-1"], "warnings": []},
        ) as mock_call:
            metadata, response = submit_bo_mcp_result(campaign=campaign, suggestion_detail=suggestion_detail)

        self.assertTrue(response["success"])
        self.assertEqual(metadata["bo_mcp"]["result_submission"]["result_ids"], ["result-1"])
        payload = mock_call.call_args.args[1]["results"][0]
        self.assertEqual(payload["suggestion_id"], "remote-suggestion-5")
        self.assertAlmostEqual(payload["objective_values"]["volume_error_abs_ul"], 1.2)
        self.assertEqual(payload["objective_values"]["elapsed_s"], 18.5)
        self.assertEqual(payload["metadata"]["analyzed_results"]["mean_volume_ul"], 101.2)

    def test_build_bo_mcp_campaign_metadata_bootstraps_owner_from_api_key(self):
        campaign = {
            "campaign_id": 12,
            "name": "remote-bo",
            "device_id": 2,
            "liquid_id": 7,
            "override_config": {
                "bo_mcp.sse_url": "http://bo.example:8001/sse",
                "bo_mcp.owner_id": "example-api-key",
                "bo_mcp.api_url": "http://bo.example:8000",
            },
            "metadata_json": {},
        }
        with patch(
            "suggestion_v1.optimizers.bo_mcp_adapter._call_bo_mcp_api",
            return_value={"success": True, "campaign_id": "remote-campaign", "spec_id": "remote-spec"},
        ) as mock_api:
            with patch(
                "suggestion_v1.optimizers.bo_mcp_adapter.call_bo_mcp_tool",
                return_value={
                    "success": True,
                    "campaigns": [
                        {
                            "campaign_id": "remote-campaign",
                            "owner_id": self.owner_id,
                        }
                    ],
                    "errors": [],
                },
            ) as mock_mcp:
                metadata = build_bo_mcp_campaign_metadata(
                    campaign=campaign,
                    parameter_schema={"x": {"type": "float", "min": 0.0, "max": 1.0}},
                    objective_mode="multi",
                    batch_size=3,
                    target_volume_ul=100.0,
                )

        self.assertEqual(metadata["bo_mcp"]["owner_id"], self.owner_id)
        self.assertEqual(metadata["bo_mcp"]["create_transport"], "bo_mcp_api_bootstrap")
        self.assertEqual(metadata["bo_mcp"]["remote_campaign_id"], "remote-campaign")
        self.assertEqual(
            mock_api.call_args.kwargs["json_body"]["intake"]["name"],
            "remote-bo [suggestion_v1:12]",
        )
        self.assertEqual(mock_mcp.call_args.args[0], "bo_list_campaigns")

    def test_parse_tool_result_returns_error_payload_for_mcp_text_errors(self):
        result = SimpleNamespace(
            content=[SimpleNamespace(text="Error executing tool bo_create_campaign: owner missing")],
            structuredContent=None,
            isError=True,
        )

        parsed = _parse_tool_result(result)

        self.assertFalse(parsed["success"])
        self.assertEqual(parsed["errors"], ["Error executing tool bo_create_campaign: owner missing"])


if __name__ == "__main__":
    unittest.main()
