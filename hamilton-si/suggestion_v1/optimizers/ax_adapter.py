from __future__ import annotations

import logging
from typing import Any, Dict, List, Mapping, Sequence

from suggestion_v1.history import CampaignHistory, HistoryObservation, ensure_campaign_history
from suggestion_v1.strategies.base import summarize_suggestion

from .base import OptimizerBase, OptimizerOutput

logger = logging.getLogger(__name__)
_AX_STATE_KEY = "ax_client_state"
# Tracking metrics are logged to Ax for analysis/plots but are not optimization objectives.
_SUPPORTED_AX_TRACKING_METRICS = frozenset({"mean_volume_ul"})


class AxUnavailableError(RuntimeError):
    pass


class AxOptimizer(OptimizerBase):
    key = "ax"
    label = "Ax Optimizer"
    description = "Ax 1.2.x: Sobol then modular BoTorch (multi-objective uses hypervolume-style acquisition by default)"
    supported_objective_modes = ("multi", "single")
    supports_resume_state = True
    tags = ("sobol", "bayesian")

    def generate_candidates(
        self,
        *,
        parameter_schema: dict[str, Any],
        fixed_context: dict[str, Any],
        objective_config: dict[str, Any],
        override_config: dict[str, Any],
        history: CampaignHistory,
        batch_size: int,
        state: dict[str, Any] | None,
        context: dict[str, Any] | None = None,
        optimizer_config: dict[str, Any] | None = None,
    ) -> OptimizerOutput:
        context = dict(context or {})
        optimizer_config = dict(optimizer_config or {})
        objective_mode = str(optimizer_config.get("objective_mode") or context.get("objective_mode") or "multi")
        target_volume_ul = optimizer_config.get("target_volume_ul", fixed_context.get("target_volume_ul"))
        if target_volume_ul is None:
            raise ValueError("Ax optimizer requires target_volume_ul in fixed_context or optimizer_config")
        suggestions, state_bundle, progress = _generate_ax_candidates(
            parameter_schema=parameter_schema,
            target_volume_ul=float(target_volume_ul),
            history=ensure_campaign_history(history),
            round_size=batch_size,
            fixed_context=fixed_context,
            result_requirements=dict(optimizer_config.get("result_requirements") or {}),
            override_config=override_config,
            objective_mode=objective_mode,
            state_bundle=dict(state or {}),
            modeled_context_schema=optimizer_config.get("modeled_context_schema"),
            fixed_generation_params=optimizer_config.get("fixed_generation_params"),
            hidden_param_names=optimizer_config.get("hidden_param_names"),
        )
        return OptimizerOutput(
            suggestions=suggestions,
            state=state_bundle,
            progress=progress,
            telemetry={"objective_mode": objective_mode},
        )


def _import_ax():
    try:
        from ax.service.ax_client import AxClient, ObjectiveProperties
        from ax.generation_strategy.generation_strategy import GenerationStrategy
        from ax.generation_strategy.generation_node import GenerationStep
        from ax.adapter.registry import Generators
        from ax.service.utils.instantiation import FixedFeatures
    except Exception as exc:  # pragma: no cover
        raise AxUnavailableError(f"Ax is unavailable: {exc}") from exc
    return AxClient, ObjectiveProperties, GenerationStrategy, GenerationStep, Generators, FixedFeatures


def parameter_schema_to_ax(parameter_schema: Dict[str, Any]) -> List[Dict[str, Any]]:
    parameters: List[Dict[str, Any]] = []
    for name, spec in parameter_schema.items():
        param_type = spec.get("type", "float")
        if param_type == "choice":
            parameters.append({"name": name, "type": "choice", "values": spec.get("choices", [])})
            continue
        value_type = "int" if param_type == "int" else "float"
        parameters.append(
            {
                "name": name,
                "type": "range",
                "bounds": [spec.get("min", 0), spec.get("max", 1)],
                "value_type": value_type,
            }
        )
    return parameters


def _merged_ax_schema(
    parameter_schema: Dict[str, Any],
    modeled_context_schema: Mapping[str, Any] | None,
) -> Dict[str, Any]:
    merged = dict(parameter_schema)
    for name, spec in (modeled_context_schema or {}).items():
        merged[name] = spec
    return merged


def _coerce_observation(item: HistoryObservation | Mapping[str, Any]) -> HistoryObservation:
    if isinstance(item, HistoryObservation):
        return item
    return HistoryObservation.from_mapping(item)


def _target_volume_from_observation(item: HistoryObservation | Mapping[str, Any], fallback_target_volume_ul: float) -> float:
    observation = _coerce_observation(item)
    if observation.fixed_context.get("target_volume_ul") is not None:
        return float(observation.fixed_context["target_volume_ul"])
    if observation.target_volume_ul is not None:
        return float(observation.target_volume_ul)
    return float(fallback_target_volume_ul)


def _tracking_metric_names_for_config(override_config: Mapping[str, Any]) -> tuple[str, ...]:
    """Resolve tracking metric names from override_config (Ax 1.2+ tracking_metric_names).

    - Omitted / None: default ``mean_volume_ul`` for post-hoc volume analysis across liquids.
    - ``[]`` or ``False``: disable tracking metrics.
    - Otherwise: a sequence of names; unknown names are ignored with a warning.
    """
    raw = override_config.get("ax.tracking_metric_names", None)
    if raw is False:
        return ()
    if raw is None:
        requested: Sequence[str] = ("mean_volume_ul",)
    elif isinstance(raw, (list, tuple)):
        requested = [str(x) for x in raw]
    else:
        raise ValueError("ax.tracking_metric_names must be False, a list of strings, or omitted")
    if len(requested) == 0:
        return ()
    filtered = [name for name in requested if name in _SUPPORTED_AX_TRACKING_METRICS]
    ignored = [name for name in requested if name not in _SUPPORTED_AX_TRACKING_METRICS]
    if ignored:
        logger.warning("ax_tracking_metric_ignored unsupported_names=%s", ignored)
    return tuple(filtered)


def _history_trial_raw_data(
    item: HistoryObservation | Mapping[str, Any],
    target_volume_ul: float,
    objective_mode: str,
    tracking_metric_names: Sequence[str],
) -> Dict[str, float] | None:
    observation = _coerce_observation(item)
    detail_target_volume_ul = _target_volume_from_observation(observation, target_volume_ul)
    summary = summarize_suggestion(observation.to_detail_dict(), detail_target_volume_ul, volume_weight=0.9, time_weight=0.1)
    if summary["mean_volume_ul"] is None:
        return None
    raw: Dict[str, float] = {
        "volume_error_abs_ul": float(summary["error_abs_ul"]),
    }
    if objective_mode == "multi":
        if summary["mean_elapsed_s"] is None:
            return None
        raw["elapsed_s"] = float(summary["mean_elapsed_s"])
    for name in tracking_metric_names:
        if name == "mean_volume_ul" and summary["mean_volume_ul"] is not None:
            raw["mean_volume_ul"] = float(summary["mean_volume_ul"])
    return raw


def _history_objectives(
    item: HistoryObservation | Mapping[str, Any],
    target_volume_ul: float,
    objective_mode: str = "multi",
) -> Dict[str, float] | None:
    raw = _history_trial_raw_data(item, target_volume_ul, objective_mode, ())
    if raw is None:
        return None
    return {key: raw[key] for key in ("volume_error_abs_ul", "elapsed_s") if key in raw}


def _snapshot_context(
    *,
    parameter_schema: Dict[str, Any],
    modeled_context_schema: Mapping[str, Any] | None,
    objective_mode: str,
    sobol_trials: int,
    tracking_metric_names: tuple[str, ...],
) -> Dict[str, Any]:
    return {
        "objective_mode": objective_mode,
        "parameter_names": sorted(parameter_schema.keys()),
        "modeled_context_names": sorted((modeled_context_schema or {}).keys()),
        "sobol_trials": sobol_trials,
        "tracking_metric_names": list(tracking_metric_names),
    }


def _load_or_create_ax_client(
    *,
    parameter_schema: Dict[str, Any],
    modeled_context_schema: Mapping[str, Any] | None,
    override_config: Dict[str, Any],
    objective_mode: str,
    state_bundle: Dict[str, Any] | None,
):
    AxClient, ObjectiveProperties, GenerationStrategy, GenerationStep, Generators, _ = _import_ax()
    merged_schema = _merged_ax_schema(parameter_schema, modeled_context_schema)
    parameters = parameter_schema_to_ax(merged_schema)
    sobol_trials = max(int(override_config.get("ax.sobol_trials", 5)), 1)
    tracking_metric_names = _tracking_metric_names_for_config(override_config)
    snapshot_context = _snapshot_context(
        parameter_schema=merged_schema,
        modeled_context_schema=modeled_context_schema,
        objective_mode=objective_mode,
        sobol_trials=sobol_trials,
        tracking_metric_names=tracking_metric_names,
    )
    snapshot_state = state_bundle or {}
    if snapshot_state and snapshot_state.get("context") == snapshot_context and snapshot_state.get("snapshot"):
        logger.info("ax_restore_snapshot objective_mode=%s", objective_mode)
        ax_client = AxClient.from_json_snapshot(snapshot_state["snapshot"], verbose_logging=True)
        return ax_client, parameters, snapshot_context

    sobol_generator_kwargs: Dict[str, Any] = {}
    if "ax.random_seed" in override_config:
        sobol_generator_kwargs["seed"] = int(override_config["ax.random_seed"])

    bo_deduplicate = bool(override_config.get("ax.bo_should_deduplicate", True))

    gs = GenerationStrategy(
        nodes=[
            GenerationStep(
                generator=Generators.SOBOL,
                num_trials=sobol_trials,
                generator_kwargs=sobol_generator_kwargs,
            ),
            GenerationStep(
                generator=Generators.BOTORCH_MODULAR,
                num_trials=-1,
                should_deduplicate=bo_deduplicate,
            ),
        ]
    )
    ax_client = AxClient(generation_strategy=gs, verbose_logging=True)
    objectives = {
        "volume_error_abs_ul": ObjectiveProperties(
            minimize=True,
            threshold=float(override_config.get("objective.volume_error_threshold_ul", 50.0)),
        ),
    }
    if objective_mode == "multi":
        objectives["elapsed_s"] = ObjectiveProperties(
            minimize=True,
            threshold=float(override_config.get("objective.elapsed_threshold_s", 120.0)),
        )
    tracking_kw = {"tracking_metric_names": list(tracking_metric_names)} if tracking_metric_names else {}
    ax_client.create_experiment(
        name="suggestion_v1_multi_objective" if objective_mode == "multi" else "suggestion_v1_single_objective",
        parameters=parameters,
        objectives=objectives,
        **tracking_kw,
    )
    logger.info(
        "ax_experiment_created objective_mode=%s objective_names=%s thresholds=%s tracking=%s",
        objective_mode,
        list(objectives.keys()),
        {name: getattr(config, "threshold", None) for name, config in objectives.items()},
        list(tracking_metric_names),
    )
    return ax_client, parameters, snapshot_context


def _trial_index_for_params(ax_client, params: Dict[str, Any]) -> int | None:
    for trial_index, trial in ax_client.experiment.trials.items():
        if trial.arm and trial.arm.parameters == params:
            return int(trial_index)
    return None


def _history_trial_parameters(
    item: HistoryObservation | Mapping[str, Any],
    modeled_context_schema: Mapping[str, Any] | None,
    *,
    search_parameter_names: set[str] | None = None,
) -> Dict[str, Any]:
    observation = _coerce_observation(item)
    params = dict(observation.params or {})
    for name in (modeled_context_schema or {}).keys():
        if name in params:
            continue
        if observation.fixed_context.get(name) is not None:
            params[name] = observation.fixed_context[name]
            continue
        if observation.metadata.get(name) is not None:
            params[name] = observation.metadata[name]
    if search_parameter_names is not None:
        params = {key: value for key, value in params.items() if key in search_parameter_names}
    return params


def _reconcile_history(
    *,
    ax_client,
    history: CampaignHistory,
    fallback_target_volume_ul: float,
    objective_mode: str,
    modeled_context_schema: Mapping[str, Any] | None,
    tracking_metric_names: Sequence[str],
    search_parameter_names: set[str] | None = None,
) -> int:
    reconciled = 0
    for observation in history:
        if not observation.is_complete():
            logger.info("ax_history_skip suggestion_id=%s reason=incomplete", observation.suggestion_id)
            continue
        raw_data = _history_trial_raw_data(
            observation,
            fallback_target_volume_ul,
            objective_mode,
            tracking_metric_names,
        )
        if not raw_data:
            logger.info("ax_history_skip suggestion_id=%s reason=missing_objectives", observation.suggestion_id)
            continue
        params = _history_trial_parameters(
            observation,
            modeled_context_schema,
            search_parameter_names=search_parameter_names,
        )
        if not params:
            logger.info("ax_history_skip suggestion_id=%s reason=no_search_space_params", observation.suggestion_id)
            continue
        trial_index = _trial_index_for_params(ax_client, params)
        if trial_index is None:
            _, trial_index = ax_client.attach_trial(parameters=params)
            logger.info(
                "ax_history_attached_external suggestion_id=%s trial_index=%s params=%s",
                observation.suggestion_id,
                trial_index,
                params,
            )
        trial = ax_client.experiment.trials[trial_index]
        if trial.status.is_completed:
            logger.info(
                "ax_history_skip suggestion_id=%s reason=already_completed trial_index=%s",
                observation.suggestion_id,
                trial_index,
            )
            continue
        ax_client.complete_trial(trial_index=trial_index, raw_data=raw_data)
        reconciled += 1
        logger.info(
            "ax_history_completed suggestion_id=%s trial_index=%s params=%s raw_data=%s",
            observation.suggestion_id,
            trial_index,
            params,
            raw_data,
        )
    return reconciled


def _sanitize_generated_params(params: Dict[str, Any], hidden_param_names: List[str]) -> Dict[str, Any]:
    return {key: value for key, value in params.items() if key not in set(hidden_param_names)}


def _generate_ax_candidates(
    *,
    parameter_schema: Dict[str, Any],
    target_volume_ul: float,
    history: CampaignHistory,
    round_size: int,
    fixed_context: Dict[str, Any],
    result_requirements: Dict[str, Any],
    override_config: Dict[str, Any],
    objective_mode: str = "multi",
    state_bundle: Dict[str, Any] | None = None,
    modeled_context_schema: Mapping[str, Any] | None = None,
    fixed_generation_params: Dict[str, Any] | None = None,
    hidden_param_names: List[str] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    _, _, _, _, _, FixedFeatures = _import_ax()
    ax_client, parameters, snapshot_context = _load_or_create_ax_client(
        parameter_schema=parameter_schema,
        modeled_context_schema=modeled_context_schema,
        override_config=override_config,
        objective_mode=objective_mode,
        state_bundle=state_bundle,
    )
    hidden_param_names = list(hidden_param_names or [])
    fixed_generation_params = dict(fixed_generation_params or {})
    fixed_features = FixedFeatures(parameters=fixed_generation_params) if fixed_generation_params else None
    logger.info(
        "ax_generate_start objective_mode=%s target_ul=%s target_index=%s round_size=%s history_items=%s parameter_names=%s fixed_generation_params=%s modeled_context=%s",
        objective_mode,
        target_volume_ul,
        fixed_context.get("target_index"),
        round_size,
        len(history),
        [item["name"] for item in parameters],
        fixed_generation_params,
        sorted((modeled_context_schema or {}).keys()),
    )

    search_parameter_names = set(parameter_schema.keys())
    reconciled_trials = _reconcile_history(
        ax_client=ax_client,
        history=history,
        fallback_target_volume_ul=target_volume_ul,
        objective_mode=objective_mode,
        modeled_context_schema=modeled_context_schema,
        tracking_metric_names=tuple(snapshot_context.get("tracking_metric_names") or ()),
        search_parameter_names=search_parameter_names,
    )

    logger.info(
        "ax_history_summary reconciled_trials=%s current_target_index=%s current_node=%s total_trials=%s",
        reconciled_trials,
        fixed_context.get("target_index"),
        getattr(ax_client.generation_strategy, "current_node_name", None),
        len(ax_client.experiment.trials),
    )

    suggestions: List[Dict[str, Any]] = []
    for _ in range(round_size):
        params, _ = ax_client.get_next_trial(fixed_features=fixed_features)
        device_params = _sanitize_generated_params(params, hidden_param_names)
        logger.info(
            "ax_generated_suggestion objective_mode=%s params=%s device_params=%s fixed_context=%s",
            objective_mode,
            params,
            device_params,
            fixed_context,
        )
        suggestions.append(
            {
                "params": device_params,
                "fixed_context": dict(fixed_context),
                "suggestor_type": "ax_multi_objective" if objective_mode == "multi" else "ax_single_objective",
                "result_requirements": result_requirements,
            }
        )
    logger.info("ax_generate_complete objective_mode=%s generated_count=%s", objective_mode, len(suggestions))

    progress = {
        "objective_mode": objective_mode,
        "current_node": getattr(ax_client.generation_strategy, "current_node_name", None),
        "trial_count": len(ax_client.experiment.trials),
        "sobol_trials": snapshot_context["sobol_trials"],
        "tracking_metric_names": snapshot_context.get("tracking_metric_names") or [],
    }
    updated_state = {
        "context": snapshot_context,
        "snapshot": ax_client.to_json_snapshot(),
    }
    return suggestions, updated_state, progress


def generate_ax_suggestions(
    *,
    parameter_schema: Dict[str, Any],
    target_volume_ul: float,
    suggestion_details: List[Dict[str, Any]] | None = None,
    history: CampaignHistory | None = None,
    round_size: int,
    fixed_context: Dict[str, Any],
    result_requirements: Dict[str, Any],
    override_config: Dict[str, Any],
    objective_mode: str = "multi",
    state_json: Dict[str, Any] | None = None,
    modeled_context_schema: Mapping[str, Any] | None = None,
    fixed_generation_params: Dict[str, Any] | None = None,
    hidden_param_names: List[str] | None = None,
    state_key: str = _AX_STATE_KEY,
) -> List[Dict[str, Any]]:
    normalized_history = history or ensure_campaign_history(suggestion_details or [])
    prior_state = dict((state_json or {}).get(state_key) or {})
    suggestions, updated_state, progress = _generate_ax_candidates(
        parameter_schema=parameter_schema,
        target_volume_ul=target_volume_ul,
        history=normalized_history,
        round_size=round_size,
        fixed_context=fixed_context,
        result_requirements=result_requirements,
        override_config=override_config,
        objective_mode=objective_mode,
        state_bundle=prior_state,
        modeled_context_schema=modeled_context_schema,
        fixed_generation_params=fixed_generation_params,
        hidden_param_names=hidden_param_names,
    )
    if state_json is not None:
        state_json[state_key] = updated_state
        progress_map = dict(state_json.get("ax_progress") or {})
        progress_map[state_key] = progress
        state_json["ax_progress"] = progress_map
    return suggestions
