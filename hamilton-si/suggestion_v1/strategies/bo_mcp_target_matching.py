from __future__ import annotations

from typing import Any, Dict

from .bo_mcp_only import BoMcpOnlyStrategy


class BoMcpTargetMatchingStrategy(BoMcpOnlyStrategy):
    name = "bo_mcp_target_matching"
    label = "BO-MCP Target Matching"
    description = "Uses remote BO-MCP to match requested target volumes by minimizing absolute volume error."

    def _resolve_objective_mode(self, *, stage_name: str, override_config: Dict[str, Any]) -> str:
        explicit = override_config.get("bo_mcp.objective_mode", override_config.get(f"{stage_name}.objective_mode"))
        if explicit:
            return str(explicit)
        return "single"

    def _override_config_defaults(self) -> Dict[str, Any]:
        defaults = super()._override_config_defaults()
        defaults["bo_mcp.objective_mode"] = "single"
        return defaults
