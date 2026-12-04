from __future__ import annotations

from typing import Any, Dict, List

from suggestion_v1.history import ensure_campaign_history

from .bayesian_only import BayesianOnlyStrategy


class BoMcpOnlyStrategy(BayesianOnlyStrategy):
    name = "bo_mcp_only"
    label = "BO-MCP Only"
    description = "Uses a remote BO-MCP MCP service for initial design and Bayesian refinement."
    default_optimizer_key = "bo_mcp"

    def resolve_optimizer_state_slot(
        self,
        *,
        optimizer_key: str,
        stage_name: str,
        stage_round: int,
        objective_config: Dict[str, Any],
        override_config: Dict[str, Any],
        state_json: Dict[str, Any],
        history,
    ) -> str:
        objective_mode = self._resolve_objective_mode(stage_name=stage_name, override_config=override_config)
        target_index = int(state_json.get("current_target_index", 0))
        return f"{optimizer_key}:{stage_name}:target:{target_index}:{objective_mode}"

    def _resolve_objective_mode(self, *, stage_name: str, override_config: Dict[str, Any]) -> str:
        explicit = override_config.get("bo_mcp.objective_mode", override_config.get(f"{stage_name}.objective_mode"))
        if explicit:
            return str(explicit)
        required_metrics = self.stage_result_requirements(stage_name, override_config)["required_metrics"]
        return "multi" if "elapsed_s" in required_metrics else "single"

    def generate_round(
        self,
        *,
        stage_name: str,
        stage_round: int,
        parameter_schema: Dict[str, Any],
        objective_config: Dict[str, Any],
        override_config: Dict[str, Any],
        state_json: Dict[str, Any],
        history: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        if stage_name != "bayesian":
            raise ValueError(f"Unsupported stage for bo_mcp_only: {stage_name}")
        state = self.ensure_state(objective_config, state_json)
        round_size = int(override_config.get("bo_mcp.round_size", override_config.get("bayesian.round_size", 3)))
        objective_mode = self._resolve_objective_mode(stage_name=stage_name, override_config=override_config)
        current_target_history = ensure_campaign_history(history).for_target(int(state["current_target_index"]))
        return self.generate_optimizer_suggestions(
            stage_name=stage_name,
            stage_round=stage_round,
            parameter_schema=parameter_schema,
            objective_config=objective_config,
            override_config=override_config,
            state_json=state,
            history=current_target_history,
            fixed_context=self.build_fixed_context(state),
            result_requirements=self.stage_result_requirements(stage_name, override_config),
            batch_size=round_size,
            optimizer_config={
                "target_volume_ul": state["current_target_volume_ul"],
                "objective_mode": objective_mode,
                "remote_campaign_id": override_config.get("bo_mcp.remote_campaign_id"),
                "sse_url": override_config.get("bo_mcp.sse_url"),
                "owner_id": override_config.get("bo_mcp.owner_id"),
            },
        )
