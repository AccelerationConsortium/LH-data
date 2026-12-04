from __future__ import annotations

from typing import Any, Dict, List

from suggestion_v1.history import ensure_campaign_history

from .budgeted_sobol_bayesian_verification import BudgetedSobolBayesianVerificationStrategy


class BudgetedBoMcpVerificationStrategy(BudgetedSobolBayesianVerificationStrategy):
    name = "budgeted_bo_mcp_verification"
    label = "Budgeted BO-MCP Verification"
    description = (
        "Runs one BO-MCP initial-design batch, a fixed number of BO-MCP refinement batches, "
        "then verifies the top four candidates twice each."
    )
    default_optimizer_key = "bo_mcp"

    def _override_config_hints(self) -> List[Dict[str, Any]]:
        return [item for item in super()._override_config_hints() if item["key"] != "bo_mcp.round_size"]

    def _override_config_defaults(self) -> Dict[str, Any]:
        defaults = super()._override_config_defaults()
        defaults.pop("bo_mcp.round_size", None)
        return defaults

    def _optimizer_override_config(self, override_config: Dict[str, Any], *, batch_size: int) -> Dict[str, Any]:
        del batch_size
        return dict(override_config)

    def _resolve_objective_mode(self, *, stage_name: str, override_config: Dict[str, Any]) -> str:
        explicit = override_config.get("bo_mcp.objective_mode", override_config.get(f"{stage_name}.objective_mode"))
        if explicit:
            return str(explicit)
        required_metrics = self.stage_result_requirements(stage_name, override_config)["required_metrics"]
        return "multi" if "elapsed_s" in required_metrics else "single"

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
        del stage_name, stage_round, objective_config, history
        objective_mode = self._resolve_objective_mode(stage_name="bayesian", override_config=override_config)
        target_index = int(state_json.get("current_target_index", 0))
        return f"{optimizer_key}:budgeted:target:{target_index}:{objective_mode}"

    def bo_mcp_round_size(self, *, stage_name: str, override_config: Dict[str, Any]) -> int:
        if stage_name in {"sobol", "bayesian"}:
            return self._budget_settings(override_config)["batch_size"]
        return super().bo_mcp_round_size(stage_name=stage_name, override_config=override_config)

    def generate_round(
        self,
        *,
        stage_name: str,
        stage_round: int,
        parameter_schema: Dict[str, Any],
        objective_config: Dict[str, Any],
        override_config: Dict[str, Any],
        state_json: Dict[str, Any],
        history,
    ) -> List[Dict[str, Any]]:
        state_json = self.ensure_state(objective_config, state_json)
        settings = self._budget_settings(override_config)
        fixed_context = self.build_fixed_context(state_json)
        requirements = self.stage_result_requirements(stage_name, override_config)

        if stage_name in {"sobol", "bayesian"}:
            current_target_history = ensure_campaign_history(history).for_target(int(state_json["current_target_index"]))
            objective_mode = self._resolve_objective_mode(stage_name=stage_name, override_config=override_config)
            suggestions = self.generate_optimizer_suggestions(
                stage_name=stage_name,
                stage_round=stage_round,
                parameter_schema=parameter_schema,
                objective_config=objective_config,
                override_config=self._optimizer_override_config(override_config, batch_size=settings["batch_size"]),
                state_json=state_json,
                history=current_target_history,
                fixed_context=fixed_context,
                result_requirements=requirements,
                batch_size=settings["batch_size"],
                optimizer_config={
                    "target_volume_ul": state_json["current_target_volume_ul"],
                    "objective_mode": objective_mode,
                    "remote_campaign_id": override_config.get("bo_mcp.remote_campaign_id"),
                    "sse_url": override_config.get("bo_mcp.sse_url"),
                    "owner_id": override_config.get("bo_mcp.owner_id"),
                },
            )
            return self._attach_handling_metadata(
                suggestions=suggestions,
                stage_name=stage_name,
                stage_round=stage_round,
                override_config=override_config,
                settings=settings,
            )

        return super().generate_round(
            stage_name=stage_name,
            stage_round=stage_round,
            parameter_schema=parameter_schema,
            objective_config=objective_config,
            override_config=override_config,
            state_json=state_json,
            history=history,
        )
