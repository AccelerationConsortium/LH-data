from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, List

from ..history import CampaignHistory, ensure_campaign_history


@dataclass
class StageTransition:
    action: str
    stage_name: str | None = None
    stage_round: int | None = None
    state_json: Dict[str, Any] | None = None
    # Used by the ``extend_round`` action to append follow-up suggestions
    # (e.g. conditional confirmation measurements) to the current round
    # without advancing the stage/round pointer.
    suggestions: List[Dict[str, Any]] | None = None


class StrategyBase:
    name = "base"
    label = "Base Strategy"
    description = ""
    initial_stage_name = "screening"
    supported_stage_names: tuple[str, ...] = ()
    optimizer_stage_names: tuple[str, ...] = ()
    default_optimizer_key: str | None = None
    supports_multi_target = True

    def __init__(self) -> None:
        self._optimizer_registry = None

    def bind_optimizer_registry(self, optimizer_registry) -> None:
        self._optimizer_registry = optimizer_registry

    @staticmethod
    def _config_hint(key: str, label: str, description: str, *, kind: str = "string", default: Any = None) -> Dict[str, Any]:
        return {
            "key": key,
            "label": label,
            "description": description,
            "kind": kind,
            "default": default,
        }

    def _objective_config_hints(self) -> List[Dict[str, Any]]:
        hints = [
            self._config_hint(
                "target_volume_ul",
                "Target volume (uL)",
                "Single-target campaigns can set the target directly in microliters.",
                kind="number",
            ),
            self._config_hint(
                "target_volume_ml",
                "Target volume (mL)",
                "Single-target campaigns can set the target directly in milliliters.",
                kind="number",
            ),
            self._config_hint(
                "seed_params",
                "Seed parameters",
                "Optional fixed starting parameters to reuse across strategy stages.",
                kind="object",
                default={},
            ),
        ]
        if self.supports_multi_target:
            hints.extend(
                [
                    self._config_hint(
                        "target_volumes_ul",
                        "Target volumes (uL)",
                        "Multi-target campaigns can provide an ordered list of target volumes in microliters.",
                        kind="array",
                    ),
                    self._config_hint(
                        "target_volumes_ml",
                        "Target volumes (mL)",
                        "Multi-target campaigns can provide an ordered list of target volumes in milliliters.",
                        kind="array",
                    ),
                ]
            )
        return hints

    def _override_config_hints(self) -> List[Dict[str, Any]]:
        stage_names = set(self.supported_stage_names) | {self.initial_stage_name}
        hints = [
            self._config_hint(
                "objective.volume_weight",
                "Objective volume weight",
                "Weight used when ranking candidates by volume accuracy.",
                kind="number",
                default=0.9,
            ),
            self._config_hint(
                "objective.time_weight",
                "Objective time weight",
                "Weight used when ranking candidates by elapsed time.",
                kind="number",
                default=0.1,
            ),
            self._config_hint(
                "replicates",
                "Replicates",
                "Fallback replicate count for result requirements.",
                kind="integer",
                default=1,
            ),
            self._config_hint(
                "required_metrics",
                "Required metrics",
                "Fallback metrics required for a suggestion to count as complete.",
                kind="array",
                default=["volume_ul", "elapsed_s"],
            ),
        ]
        if self.default_optimizer_key is not None:
            hints.append(
                self._config_hint(
                    "optimizer.key",
                    "Optimizer key",
                    "Default optimizer to use for optimizer-driven stages.",
                    kind="string",
                    default=self.default_optimizer_key,
                )
            )
        if "screening" in stage_names:
            hints.extend(
                [
                    self._config_hint(
                        "screening.round_size",
                        "Screening round size",
                        "Number of suggestions to generate in screening stages.",
                        kind="integer",
                        default=4,
                    ),
                    self._config_hint(
                        "screening.suggestor_type",
                        "Screening suggestor type",
                        "Suggestion generator to use during screening stages.",
                        kind="string",
                        default="sobol",
                    ),
                ]
            )
        if "bayesian" in stage_names:
            hints.extend(
                [
                    self._config_hint(
                        "bayesian.round_size",
                        "Bayesian round size",
                        "Number of suggestions to generate in Bayesian stages.",
                        kind="integer",
                        default=3,
                    ),
                    self._config_hint(
                        "bayesian.max_rounds",
                        "Bayesian max rounds",
                        "Maximum number of Bayesian rounds before a target completes.",
                        kind="integer",
                        default=3,
                    ),
                    self._config_hint(
                        "bayesian.convergence_threshold",
                        "Bayesian convergence threshold",
                        "Absolute error threshold used to stop Bayesian refinement early.",
                        kind="number",
                        default=1.0,
                    ),
                ]
            )
        if self.name in {"budgeted_sobol_bayesian_verification", "budgeted_bo_mcp_verification"}:
            hints.extend(
                [
                    self._config_hint(
                        "budget.batch_size",
                        "Budget batch size",
                        "Number of suggestions in each budgeted round.",
                        kind="integer",
                        default=8,
                    ),
                    self._config_hint(
                        "budget.total_suggestions",
                        "Budget total suggestions",
                        "Total number of suggestions to generate across the campaign.",
                        kind="integer",
                        default=96,
                    ),
                    self._config_hint(
                        "budget.quadrant",
                        "Budget quadrant",
                        "Quadrant assignment used when mapping suggestions to plate positions.",
                        kind="integer",
                    ),
                    self._config_hint(
                        "budget.plate_id",
                        "Budget plate ID",
                        "Plate identifier used when mapping suggestions to plate positions.",
                        kind="string",
                    ),
                    self._config_hint(
                        "verification.top_k",
                        "Verification top K",
                        "Number of top candidates selected for verification.",
                        kind="integer",
                        default=4,
                    ),
                    self._config_hint(
                        "verification.duplicates_per_candidate",
                        "Verification duplicates per candidate",
                        "Number of duplicate verification suggestions generated per selected candidate.",
                        kind="integer",
                        default=2,
                    ),
                ]
            )
        if self.default_optimizer_key == "bo_mcp":
            hints.extend(
                [
                    self._config_hint(
                        "bo_mcp.objective_mode",
                        "BO-MCP objective mode",
                        "Objective mode passed to the remote BO-MCP optimizer.",
                        kind="string",
                    ),
                    self._config_hint(
                        "bo_mcp.round_size",
                        "BO-MCP round size",
                        "Number of suggestions to request from BO-MCP in Bayesian stages.",
                        kind="integer",
                        default=3,
                    ),
                    self._config_hint(
                        "bo_mcp.remote_campaign_id",
                        "BO-MCP remote campaign ID",
                        "Optional remote campaign linkage used by BO-MCP-backed campaigns.",
                        kind="string",
                    ),
                    self._config_hint(
                        "bo_mcp.sse_url",
                        "BO-MCP SSE URL",
                        "Optional SSE endpoint for the remote BO-MCP service.",
                        kind="string",
                    ),
                    self._config_hint(
                        "bo_mcp.owner_id",
                        "BO-MCP owner ID",
                        "Optional remote owner identifier passed to BO-MCP.",
                        kind="string",
                    ),
                    self._config_hint(
                        "bo_mcp.api_url",
                        "BO-MCP API URL",
                        "Optional REST API base URL used for BO-MCP owner bootstrap.",
                        kind="string",
                    ),
                    self._config_hint(
                        "bo_mcp.api_key",
                        "BO-MCP API key",
                        "Optional REST API key used when suggestion_v1 bootstraps a BO-MCP owner.",
                        kind="string",
                    ),
                ]
            )
        return hints

    def _objective_config_defaults(self) -> Dict[str, Any]:
        return {
            "seed_params": {},
        }

    def _override_config_defaults(self) -> Dict[str, Any]:
        defaults: Dict[str, Any] = {
            "objective.volume_weight": 0.9,
            "objective.time_weight": 0.1,
            "replicates": 1,
            "required_metrics": ["volume_ul", "elapsed_s"],
        }
        if self.default_optimizer_key is not None:
            defaults["optimizer.key"] = self.default_optimizer_key
        stage_names = set(self.supported_stage_names) | {self.initial_stage_name}
        if "screening" in stage_names:
            defaults["screening.round_size"] = 4
            defaults["screening.suggestor_type"] = "sobol"
        if "bayesian" in stage_names:
            defaults["bayesian.round_size"] = 3
            defaults["bayesian.max_rounds"] = 3
            defaults["bayesian.convergence_threshold"] = 1.0
        if self.name in {"budgeted_sobol_bayesian_verification", "budgeted_bo_mcp_verification"}:
            defaults["budget.batch_size"] = 8
            defaults["budget.total_suggestions"] = 96
            defaults["verification.top_k"] = 4
            defaults["verification.duplicates_per_candidate"] = 2
        if self.default_optimizer_key == "bo_mcp":
            defaults["bo_mcp.round_size"] = 3
        return defaults

    def descriptor(self) -> Dict[str, Any]:
        stages = sorted({self.initial_stage_name, *self.optimizer_stage_names, *self.supported_stage_names})
        return {
            "key": self.name,
            "label": self.label,
            "description": self.description,
            "initial_stage_name": self.initial_stage_name,
            "supported_stages": stages,
            "optimizer_stages": list(self.optimizer_stage_names),
            "default_optimizer_key": self.default_optimizer_key,
            "supports_multi_target": self.supports_multi_target,
            "objective_config_hints": self._objective_config_hints(),
            "objective_config_defaults": self._objective_config_defaults(),
            "override_config_hints": self._override_config_hints(),
            "override_config_defaults": self._override_config_defaults(),
        }

    def initial_state(self, objective_config: Dict[str, Any] | None = None) -> Dict[str, Any]:
        objective_config = objective_config or {}
        targets = normalize_targets(objective_config)
        return {
            "strategy_state": {},
            "best_candidate": None,
            "history": [],
            "targets": targets,
            "current_target_index": 0,
            "current_target_volume_ul": targets[0]["target_volume_ul"],
            "best_candidates_by_target": {},
            "optimizers": {},
        }

    def ensure_state(self, objective_config: Dict[str, Any], state_json: Dict[str, Any] | None) -> Dict[str, Any]:
        state = state_json if state_json is not None else {}
        if "targets" not in state:
            initialized = self.initial_state(objective_config)
            initialized.update(state)
            state.clear()
            state.update(initialized)
        state.setdefault("current_target_index", 0)
        targets = state["targets"]
        state["current_target_volume_ul"] = targets[state["current_target_index"]]["target_volume_ul"]
        state.setdefault("history", [])
        state.setdefault("best_candidates_by_target", {})
        state.setdefault("optimizers", {})
        return state

    def stage_result_requirements(self, stage_name: str, override_config: Dict[str, Any]) -> Dict[str, Any]:
        prefix = stage_name
        replicates = int(override_config.get(f"{prefix}.replicates", override_config.get("replicates", 1)))
        metrics = override_config.get(f"{prefix}.required_metrics", override_config.get("required_metrics", ["volume_ul", "elapsed_s"]))
        return {
            "replicates": replicates,
            "required_metrics": metrics,
            "completion_policy": "all_required_metrics_present",
        }

    def next_target_initial_stage(self, next_target_index: int) -> str:
        return self.initial_stage_name

    def build_fixed_context(self, state_json: Dict[str, Any], extra: Dict[str, Any] | None = None) -> Dict[str, Any]:
        context = {
            "target_index": state_json["current_target_index"],
            "target_volume_ul": state_json["current_target_volume_ul"],
        }
        if extra:
            context.update(extra)
        return context

    def finalize_target_or_campaign(self, campaign: Dict[str, Any], state_json: Dict[str, Any], *, next_target_stage: str | None = None) -> StageTransition:
        state = self.ensure_state(campaign["objective_config"], state_json)
        idx = state["current_target_index"]
        target_key = str(idx)
        state["best_candidates_by_target"][target_key] = state.get("best_candidate")
        if idx + 1 < len(state["targets"]):
            state["current_target_index"] = idx + 1
            state["current_target_volume_ul"] = state["targets"][idx + 1]["target_volume_ul"]
            next_stage = next_target_stage or self.next_target_initial_stage(idx + 1)
            return StageTransition(action="advance_stage", stage_name=next_stage, stage_round=1, state_json=state)
        return StageTransition(action="complete", state_json=state)

    def generate_round(
        self,
        *,
        stage_name: str,
        stage_round: int,
        parameter_schema: Dict[str, Any],
        objective_config: Dict[str, Any],
        override_config: Dict[str, Any],
        state_json: Dict[str, Any],
        history: CampaignHistory | List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        raise NotImplementedError

    def on_round_complete(
        self,
        *,
        campaign: Dict[str, Any],
        stage_name: str,
        stage_round: int,
        suggestion_details: List[Dict[str, Any]],
    ) -> StageTransition:
        raise NotImplementedError

    def resolve_optimizer_key(
        self,
        *,
        stage_name: str,
        stage_round: int,
        objective_config: Dict[str, Any],
        override_config: Dict[str, Any],
        state_json: Dict[str, Any],
        history: CampaignHistory | List[Dict[str, Any]],
    ) -> str | None:
        if stage_name not in set(self.optimizer_stage_names):
            return None
        if override_config.get(f"{stage_name}.optimizer_key"):
            return str(override_config[f"{stage_name}.optimizer_key"])
        if override_config.get("optimizer.key"):
            return str(override_config["optimizer.key"])
        return self.default_optimizer_key

    def resolve_optimizer_state_slot(
        self,
        *,
        optimizer_key: str,
        stage_name: str,
        stage_round: int,
        objective_config: Dict[str, Any],
        override_config: Dict[str, Any],
        state_json: Dict[str, Any],
        history: CampaignHistory | List[Dict[str, Any]],
    ) -> str:
        override = override_config.get(f"{stage_name}.optimizer_state_slot")
        return str(override or optimizer_key)

    def optimizer_context(
        self,
        *,
        optimizer_key: str,
        stage_name: str,
        stage_round: int,
        objective_config: Dict[str, Any],
        override_config: Dict[str, Any],
        state_json: Dict[str, Any],
        history: CampaignHistory | List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        return {
            "optimizer_key": optimizer_key,
            "stage_name": stage_name,
            "stage_round": stage_round,
            "target_index": state_json.get("current_target_index"),
            "target_volume_ul": state_json.get("current_target_volume_ul"),
        }

    def bo_mcp_round_size(self, *, stage_name: str, override_config: Dict[str, Any]) -> int:
        return int(override_config.get("bo_mcp.round_size", override_config.get(f"{stage_name}.round_size", 3)))

    def _optimizer_slot(self, state_json: Dict[str, Any], slot_key: str, optimizer_key: str) -> Dict[str, Any]:
        optimizers = dict(state_json.get("optimizers") or {})
        slot = dict(optimizers.get(slot_key) or {})
        slot["optimizer_key"] = optimizer_key
        slot["state"] = dict(slot.get("state") or {})
        slot["progress"] = dict(slot.get("progress") or {})
        slot["telemetry"] = dict(slot.get("telemetry") or {})
        slot["warnings"] = list(slot.get("warnings") or [])
        optimizers[slot_key] = slot
        state_json["optimizers"] = optimizers
        return slot

    def _sync_legacy_optimizer_progress(self, state_json: Dict[str, Any]) -> None:
        optimizers = state_json.get("optimizers") or {}
        progress = {}
        for slot_key, slot in optimizers.items():
            optimizer_key = slot.get("optimizer_key")
            slot_progress = dict(slot.get("progress") or {})
            if not slot_progress:
                continue
            progress[slot_key] = {
                **slot_progress,
                "optimizer_key": optimizer_key,
            }
        if progress:
            state_json["ax_progress"] = progress
        else:
            state_json.pop("ax_progress", None)

    def generate_optimizer_suggestions(
        self,
        *,
        stage_name: str,
        stage_round: int,
        parameter_schema: Dict[str, Any],
        objective_config: Dict[str, Any],
        override_config: Dict[str, Any],
        state_json: Dict[str, Any],
        history: CampaignHistory | List[Dict[str, Any]],
        fixed_context: Dict[str, Any],
        result_requirements: Dict[str, Any],
        batch_size: int,
        optimizer_config: Dict[str, Any] | None = None,
    ) -> List[Dict[str, Any]]:
        if self._optimizer_registry is None:
            from ..optimizers.ax_adapter import AxOptimizer
            from ..optimizers.registry import OptimizerRegistry

            self._optimizer_registry = OptimizerRegistry([AxOptimizer()])
        normalized_history = ensure_campaign_history(history)
        optimizer_key = self.resolve_optimizer_key(
            stage_name=stage_name,
            stage_round=stage_round,
            objective_config=objective_config,
            override_config=override_config,
            state_json=state_json,
            history=normalized_history,
        )
        if optimizer_key is None:
            raise ValueError(f"Strategy {self.name} does not define an optimizer for stage {stage_name}")
        slot_key = self.resolve_optimizer_state_slot(
            optimizer_key=optimizer_key,
            stage_name=stage_name,
            stage_round=stage_round,
            objective_config=objective_config,
            override_config=override_config,
            state_json=state_json,
            history=normalized_history,
        )
        slot = self._optimizer_slot(state_json, slot_key, optimizer_key)
        optimizer = self._optimizer_registry.get(optimizer_key)
        output = optimizer.generate_candidates(
            parameter_schema=parameter_schema,
            fixed_context=fixed_context,
            objective_config=objective_config,
            override_config=override_config,
            history=normalized_history,
            batch_size=batch_size,
            state=dict(slot.get("state") or {}),
            context=self.optimizer_context(
                optimizer_key=optimizer_key,
                stage_name=stage_name,
                stage_round=stage_round,
                objective_config=objective_config,
                override_config=override_config,
                state_json=state_json,
                history=normalized_history,
            ),
            optimizer_config={"result_requirements": result_requirements, **dict(optimizer_config or {})},
        )
        slot["state"] = dict(output.state or {})
        slot["progress"] = dict(output.progress or {})
        slot["telemetry"] = dict(output.telemetry or {})
        slot["warnings"] = list(output.warnings or [])
        state_json["optimizers"][slot_key] = slot
        self._sync_legacy_optimizer_progress(state_json)
        return output.suggestions


def normalize_targets(objective_config: Dict[str, Any]) -> List[Dict[str, Any]]:
    if "target_volumes_ul" in objective_config:
        return [{"target_index": idx, "target_volume_ul": float(value)} for idx, value in enumerate(objective_config["target_volumes_ul"])]
    if "target_volumes_ml" in objective_config:
        return [{"target_index": idx, "target_volume_ul": float(value) * 1000.0} for idx, value in enumerate(objective_config["target_volumes_ml"])]
    if "target_volume_ul" in objective_config:
        return [{"target_index": 0, "target_volume_ul": float(objective_config["target_volume_ul"])}]
    if "target_volume_ml" in objective_config:
        return [{"target_index": 0, "target_volume_ul": float(objective_config["target_volume_ml"]) * 1000.0}]
    raise ValueError("objective_config must include target_volume_ul, target_volume_ml, target_volumes_ul, or target_volumes_ml")


def target_volume_ul(objective_config: Dict[str, Any], state_json: Dict[str, Any] | None = None) -> float:
    if state_json and state_json.get("current_target_volume_ul") is not None:
        return float(state_json["current_target_volume_ul"])
    return normalize_targets(objective_config)[0]["target_volume_ul"]


def _metric_values(suggestion_detail: Dict[str, Any], metric: str) -> List[float]:
    values = []
    for item in suggestion_detail.get("analyzed_results", []):
        if item.get("accepted", True) and item.get("metric") == metric and item.get("value") is not None:
            values.append(float(item["value"]))
    return values


def _elapsed_values(suggestion_detail: Dict[str, Any]) -> List[float]:
    return _metric_values(suggestion_detail, "elapsed_s")


def summarize_suggestion(suggestion_detail: Dict[str, Any], target_ul: float, *, volume_weight: float = 0.9, time_weight: float = 0.1) -> Dict[str, Any]:
    volume_values = _metric_values(suggestion_detail, "volume_ul")
    elapsed_values = _elapsed_values(suggestion_detail)
    mean_volume = sum(volume_values) / len(volume_values) if volume_values else None
    mean_elapsed = sum(elapsed_values) / len(elapsed_values) if elapsed_values else None
    error_abs = abs(mean_volume - target_ul) if mean_volume is not None else float("inf")
    composite_score = (volume_weight * error_abs) + (time_weight * (mean_elapsed or 0.0))
    return {
        "suggestion_id": suggestion_detail["suggestion_id"],
        "params": suggestion_detail["params"],
        "fixed_context": suggestion_detail.get("fixed_context", {}),
        "target_volume_ul": suggestion_detail.get("target_volume_ul"),
        "target_index": suggestion_detail.get("target_index"),
        "mean_volume_ul": mean_volume,
        "mean_elapsed_s": mean_elapsed,
        "error_abs_ul": error_abs,
        "composite_score": composite_score,
        "is_complete": suggestion_detail["completion"]["is_complete"],
        "stage_name": suggestion_detail["stage_name"],
        "stage_round": suggestion_detail["stage_round"],
    }


def best_summary(suggestion_details: Iterable[Dict[str, Any]], target_ul: float, *, volume_weight: float = 0.9, time_weight: float = 0.1) -> Dict[str, Any]:
    summaries = [summarize_suggestion(item, target_ul, volume_weight=volume_weight, time_weight=time_weight) for item in suggestion_details]
    complete = [item for item in summaries if item["is_complete"] and item["mean_volume_ul"] is not None]
    if not complete:
        raise ValueError("No completed suggestions available for ranking")
    return sorted(complete, key=lambda item: (item["composite_score"], item["error_abs_ul"], item["mean_elapsed_s"] or float("inf")))[0]
