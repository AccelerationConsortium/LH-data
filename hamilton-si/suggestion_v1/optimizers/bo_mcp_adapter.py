from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import UTC, datetime
from typing import Any, Dict, List, Mapping
from urllib.parse import urlparse, urlunparse
from uuid import UUID

from suggestion_v1.history import CampaignHistory, HistoryObservation, ensure_campaign_history
from suggestion_v1.strategies.base import summarize_suggestion

from .base import OptimizerBase, OptimizerOutput

logger = logging.getLogger(__name__)

_BO_MCP_STATE_KEY = "bo_mcp_state"
_BO_MCP_TOOL_CREATE_CAMPAIGN = "bo_create_campaign"
_BO_MCP_TOOL_GENERATE_SUGGESTIONS = "bo_generate_suggestions"
_BO_MCP_TOOL_LIST_CAMPAIGNS = "bo_list_campaigns"
_BO_MCP_TOOL_SUBMIT_RESULTS = "bo_submit_results"


class BoMcpUnavailableError(RuntimeError):
    pass


class BoMcpProtocolError(RuntimeError):
    pass


class BoMcpOptimizer(OptimizerBase):
    key = "bo_mcp"
    label = "BO-MCP Optimizer"
    description = "Remote BO-MCP MCP adapter for initial design and Bayesian refinement."
    supported_objective_modes = ("multi", "single")
    supports_resume_state = False
    tags = ("mcp", "bo-mcp", "remote", "bayesian")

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
        del objective_config, history
        context = dict(context or {})
        optimizer_config = dict(optimizer_config or {})
        objective_mode = _normalize_objective_mode(
            optimizer_config.get("objective_mode") or context.get("objective_mode") or "multi"
        )
        remote_campaign_id = (
            optimizer_config.get("remote_campaign_id")
            or context.get("remote_campaign_id")
            or (state or {}).get("remote_campaign_id")
        )
        if not remote_campaign_id:
            raise ValueError("BO-MCP optimizer requires remote_campaign_id in optimizer_config or optimizer state")
        fixed_context = dict(fixed_context or {})
        target_volume_ul = optimizer_config.get("target_volume_ul", fixed_context.get("target_volume_ul"))
        if target_volume_ul is None:
            raise ValueError("BO-MCP optimizer requires target_volume_ul in fixed_context or optimizer_config")

        connection = resolve_bo_mcp_connection(
            override_config=override_config,
            campaign_metadata=optimizer_config.get("campaign_metadata"),
            optimizer_config=optimizer_config,
        )
        response = call_bo_mcp_tool(
            _BO_MCP_TOOL_GENERATE_SUGGESTIONS,
            {
                "campaign_id": str(remote_campaign_id),
                "batch_size": int(batch_size),
                "verbosity": "standard",
            },
            connection=connection,
        )
        _ensure_bo_mcp_success(_BO_MCP_TOOL_GENERATE_SUGGESTIONS, response)

        warnings = list(((response.get("method_selection") or {}).get("warnings")) or [])
        suggestions = [
            _map_remote_suggestion(
                item,
                remote_campaign_id=str(remote_campaign_id),
                objective_mode=objective_mode,
                fixed_context=fixed_context,
                result_requirements=dict(optimizer_config.get("result_requirements") or {}),
            )
            for item in response.get("suggestions") or []
        ]
        progress = {
            "remote_campaign_id": str(remote_campaign_id),
            "iteration": response.get("iteration"),
            "objective_mode": objective_mode,
            "target_volume_ul": float(target_volume_ul),
            "suggestion_count": len(suggestions),
            "method_selection": dict(response.get("method_selection") or {}),
            "batch_diversity": dict(response.get("batch_diversity") or {}),
            "pending_points": dict(response.get("pending_points") or {}),
        }
        telemetry = {
            "remote_campaign_id": str(remote_campaign_id),
            "remote_transport": "mcp_sse",
            "objective_mode": objective_mode,
            "connection": {"sse_url": connection["sse_url"]},
        }
        return OptimizerOutput(
            suggestions=suggestions,
            state={"remote_campaign_id": str(remote_campaign_id)},
            progress=progress,
            telemetry=telemetry,
            warnings=warnings,
        )


def _normalize_objective_mode(value: Any) -> str:
    objective_mode = str(value or "multi").strip().lower()
    if objective_mode not in {"single", "multi"}:
        raise ValueError(f"Unsupported BO-MCP objective_mode: {value!r}")
    return objective_mode


def _coerce_observation(item: HistoryObservation | Mapping[str, Any]) -> HistoryObservation:
    if isinstance(item, HistoryObservation):
        return item
    return HistoryObservation.from_mapping(item)


def _target_volume_from_observation(
    item: HistoryObservation | Mapping[str, Any],
    fallback_target_volume_ul: float,
) -> float:
    observation = _coerce_observation(item)
    if observation.fixed_context.get("target_volume_ul") is not None:
        return float(observation.fixed_context["target_volume_ul"])
    if observation.target_volume_ul is not None:
        return float(observation.target_volume_ul)
    return float(fallback_target_volume_ul)


def _history_objectives(
    item: HistoryObservation | Mapping[str, Any],
    target_volume_ul: float,
    objective_mode: str = "multi",
) -> Dict[str, float] | None:
    observation = _coerce_observation(item)
    detail_target_volume_ul = _target_volume_from_observation(observation, target_volume_ul)
    summary = summarize_suggestion(
        observation.to_detail_dict(),
        detail_target_volume_ul,
        volume_weight=0.9,
        time_weight=0.1,
    )
    if summary["mean_volume_ul"] is None:
        return None
    objectives = {
        "volume_error_abs_ul": float(summary["error_abs_ul"]),
    }
    if objective_mode == "multi":
        if summary["mean_elapsed_s"] is None:
            return None
        objectives["elapsed_s"] = float(summary["mean_elapsed_s"])
    return objectives


def parameter_schema_to_bo_mcp(parameter_schema: Dict[str, Any]) -> List[Dict[str, Any]]:
    parameters: List[Dict[str, Any]] = []
    for name, spec in parameter_schema.items():
        param_type = str(spec.get("type", "float")).strip().lower()
        if param_type == "choice":
            choices = list(spec.get("choices") or [])
            if len(choices) < 2:
                raise ValueError(f"Choice parameter {name} requires at least 2 choices for BO-MCP")
            parameters.append(
                {
                    "name": name,
                    "type": "categorical",
                    "categories": choices,
                    "description": str(spec.get("description") or ""),
                }
            )
            continue
        if spec.get("min") is None or spec.get("max") is None:
            raise ValueError(f"Numeric parameter {name} requires min/max bounds for BO-MCP")
        item: Dict[str, Any] = {
            "name": name,
            "type": "discrete" if param_type == "int" else "continuous",
            "bounds": [float(spec["min"]), float(spec["max"])],
            "description": str(spec.get("description") or ""),
        }
        if param_type == "int" and spec.get("values"):
            item["values"] = [int(value) for value in spec["values"]]
        parameters.append(item)
    return parameters


def _normalize_owner_id(value: Any) -> str | None:
    if value in (None, ""):
        return None
    try:
        return str(UUID(str(value)))
    except (TypeError, ValueError):
        return None


def _derive_bo_mcp_api_url(sse_url: str) -> str | None:
    parsed = urlparse(sse_url)
    if not parsed.scheme or not parsed.netloc:
        return None

    path = parsed.path.rstrip("/")
    if path.endswith("/sse"):
        path = path[:-4]

    hostname = parsed.hostname or ""
    if not hostname:
        return None
    if ":" in hostname and not hostname.startswith("["):
        hostname = f"[{hostname}]"
    port = parsed.port
    if port == 8001:
        port = 8000

    netloc = hostname
    if port:
        netloc = f"{netloc}:{port}"

    return urlunparse((parsed.scheme, netloc, path, "", "", "")).rstrip("/")


def resolve_bo_mcp_connection(
    *,
    override_config: Mapping[str, Any] | None,
    campaign_metadata: Mapping[str, Any] | None = None,
    optimizer_config: Mapping[str, Any] | None = None,
) -> Dict[str, Any]:
    override = dict(override_config or {})
    optimizer = dict(optimizer_config or {})
    bo_metadata = dict((campaign_metadata or {}).get("bo_mcp") or {})

    sse_url = (
        optimizer.get("sse_url")
        or override.get("bo_mcp.sse_url")
        or bo_metadata.get("sse_url")
        or os.getenv("SUGGESTION_V1_BO_MCP_SSE_URL")
        or os.getenv("BO_MCP_SSE_URL")
    )
    if not sse_url:
        raise BoMcpUnavailableError(
            "BO-MCP SSE URL is not configured. "
            "Set SUGGESTION_V1_BO_MCP_SSE_URL or override_config['bo_mcp.sse_url']."
        )

    raw_owner_id = (
        optimizer.get("owner_id")
        or override.get("bo_mcp.owner_id")
        or bo_metadata.get("owner_id")
        or os.getenv("SUGGESTION_V1_BO_MCP_OWNER_ID")
    )
    api_key = (
        optimizer.get("api_key")
        or override.get("bo_mcp.api_key")
        or os.getenv("SUGGESTION_V1_BO_MCP_API_KEY")
        or os.getenv("BO_MCP_API_KEY")
    )
    owner_id = _normalize_owner_id(raw_owner_id)
    if owner_id is None and raw_owner_id and not api_key:
        api_key = str(raw_owner_id)

    api_url = (
        optimizer.get("api_url")
        or override.get("bo_mcp.api_url")
        or bo_metadata.get("api_url")
        or os.getenv("SUGGESTION_V1_BO_MCP_API_URL")
        or os.getenv("BO_MCP_API_URL")
        or _derive_bo_mcp_api_url(str(sse_url))
    )

    if not owner_id and not api_key:
        raise BoMcpUnavailableError(
            "BO-MCP identity is not configured. "
            "Set SUGGESTION_V1_BO_MCP_OWNER_ID to a BO-MCP user UUID, or set "
            "SUGGESTION_V1_BO_MCP_API_KEY so suggestion_v1 can bootstrap the owner automatically."
        )

    return {
        "sse_url": str(sse_url),
        "owner_id": owner_id,
        "api_key": str(api_key) if api_key else None,
        "api_url": str(api_url) if api_url else None,
    }


def build_bo_mcp_campaign_metadata(
    *,
    campaign: Mapping[str, Any],
    parameter_schema: Mapping[str, Any],
    objective_mode: str,
    batch_size: int,
    target_volume_ul: float,
) -> Dict[str, Any]:
    metadata = dict(campaign.get("metadata_json") or {})
    bo_metadata = dict(metadata.get("bo_mcp") or {})
    if bo_metadata.get("remote_campaign_id"):
        return metadata

    override_config = dict(campaign.get("override_config") or {})
    connection = resolve_bo_mcp_connection(
        override_config=override_config,
        campaign_metadata=metadata,
    )
    random_seed = _resolve_random_seed(
        override_config=override_config,
        campaign_id=int(campaign["campaign_id"]),
    )
    intake_data = {
        "name": f"{campaign['name']} [suggestion_v1:{campaign['campaign_id']}]",
        "description": (
            f"Local campaign {campaign['campaign_id']} for device {campaign['device_id']} "
            f"and liquid {campaign['liquid_id']} targeting {float(target_volume_ul):.4f} uL"
        ),
        "parameters": parameter_schema_to_bo_mcp(dict(parameter_schema)),
        "objectives": _bo_mcp_objectives(
            objective_mode=objective_mode,
            target_volume_ul=float(target_volume_ul),
        ),
        "batch_size": int(batch_size),
        "random_seed": random_seed,
    }
    initial_design_size = override_config.get("bo_mcp.initial_design_size")
    if initial_design_size is not None:
        intake_data["initial_design_size"] = int(initial_design_size)

    create_transport = "mcp_sse"
    if connection.get("owner_id"):
        response = call_bo_mcp_tool(
            _BO_MCP_TOOL_CREATE_CAMPAIGN,
            {
                "intake_data": intake_data,
                "owner_id": connection["owner_id"],
                "verbosity": "standard",
            },
            connection=connection,
        )
        _ensure_bo_mcp_success(_BO_MCP_TOOL_CREATE_CAMPAIGN, response)
        owner_id = str(connection["owner_id"])
    else:
        response, owner_id = _create_bo_mcp_campaign_via_api_bootstrap(
            intake_data=intake_data,
            connection=connection,
        )
        create_transport = "bo_mcp_api_bootstrap"

    metadata["bo_mcp"] = {
        **bo_metadata,
        "transport": "mcp_sse",
        "sse_url": connection["sse_url"],
        "api_url": connection.get("api_url"),
        "owner_id": owner_id,
        "remote_campaign_id": str(response["campaign_id"]),
        "remote_spec_id": str(response.get("spec_id")) if response.get("spec_id") else None,
        "objective_mode": objective_mode,
        "target_volume_ul": float(target_volume_ul),
        "batch_size": int(batch_size),
        "create_transport": create_transport,
        "parameter_names": sorted(parameter_schema.keys()),
        "objective_names": [item["name"] for item in intake_data["objectives"]],
        "created_at": datetime.now(UTC).isoformat(),
        "last_create_response": {
            "campaign_id": str(response["campaign_id"]),
            "spec_id": str(response.get("spec_id")) if response.get("spec_id") else None,
        },
    }
    return metadata


def _create_bo_mcp_campaign_via_api_bootstrap(
    *,
    intake_data: Mapping[str, Any],
    connection: Mapping[str, Any],
) -> tuple[Dict[str, Any], str]:
    response = _call_bo_mcp_api(
        "POST",
        "/api/campaigns",
        json_body={"intake": dict(intake_data)},
        connection=connection,
    )
    _ensure_bo_mcp_success("create_campaign_api_bootstrap", response)
    remote_campaign_id = str(response.get("campaign_id") or "")
    if not remote_campaign_id:
        raise BoMcpProtocolError("BO-MCP API campaign bootstrap did not return a campaign_id")
    owner_id = _resolve_remote_campaign_owner_id(
        remote_campaign_id=remote_campaign_id,
        connection=connection,
    )
    return response, owner_id


def _resolve_remote_campaign_owner_id(
    *,
    remote_campaign_id: str,
    connection: Mapping[str, Any],
) -> str:
    response = call_bo_mcp_tool(
        _BO_MCP_TOOL_LIST_CAMPAIGNS,
        {
            "verbosity": "detailed",
            "limit": 100,
        },
        connection=connection,
    )
    _ensure_bo_mcp_success(_BO_MCP_TOOL_LIST_CAMPAIGNS, response)
    for campaign in response.get("campaigns") or []:
        if str(campaign.get("campaign_id")) != str(remote_campaign_id):
            continue
        owner_id = _normalize_owner_id(campaign.get("owner_id"))
        if owner_id:
            return owner_id
        break
    raise BoMcpProtocolError(
        "Unable to resolve BO-MCP owner_id from the running service. "
        "Set SUGGESTION_V1_BO_MCP_OWNER_ID to the BO-MCP user UUID to bypass API bootstrap."
    )


def submit_bo_mcp_result(
    *,
    campaign: Mapping[str, Any],
    suggestion_detail: Mapping[str, Any],
) -> tuple[Dict[str, Any], Dict[str, Any]]:
    campaign_metadata = dict(campaign.get("metadata_json") or {})
    bo_campaign = dict(campaign_metadata.get("bo_mcp") or {})
    remote_campaign_id = bo_campaign.get("remote_campaign_id")
    if not remote_campaign_id:
        raise ValueError("BO-MCP remote campaign has not been created for this local campaign")

    suggestion_metadata = dict(suggestion_detail.get("metadata_json") or {})
    bo_suggestion = dict(suggestion_metadata.get("bo_mcp") or {})
    result_submission = dict(bo_suggestion.get("result_submission") or {})
    if result_submission.get("submitted_at"):
        return suggestion_metadata, {
            "success": True,
            "skipped": True,
            "reason": "already_submitted",
        }

    objective_mode = _normalize_objective_mode(
        bo_campaign.get("objective_mode")
        or ("multi" if "elapsed_s" in ((suggestion_detail.get("result_requirements") or {}).get("required_metrics") or []) else "single")
    )
    target_volume_ul = _target_volume_for_detail(suggestion_detail, campaign)
    objective_values = _history_objectives(
        suggestion_detail,
        float(target_volume_ul),
        objective_mode=objective_mode,
    )
    if not objective_values:
        raise ValueError(
            f"Suggestion {suggestion_detail['suggestion_id']} does not have the analyzed metrics required for BO-MCP submission"
        )

    summary = summarize_suggestion(suggestion_detail, float(target_volume_ul))
    connection = resolve_bo_mcp_connection(
        override_config=campaign.get("override_config"),
        campaign_metadata=campaign_metadata,
    )
    response = call_bo_mcp_tool(
        _BO_MCP_TOOL_SUBMIT_RESULTS,
        {
            "campaign_id": str(remote_campaign_id),
            "results": [
                {
                    "parameter_values": dict(suggestion_detail["params"]),
                    "objective_values": objective_values,
                    "suggestion_id": bo_suggestion.get("remote_suggestion_id"),
                    "metadata": {
                        "local_campaign_id": campaign["campaign_id"],
                        "local_suggestion_id": suggestion_detail["suggestion_id"],
                        "target_volume_ul": float(target_volume_ul),
                        "analyzed_results": {
                            "mean_volume_ul": summary["mean_volume_ul"],
                            "mean_elapsed_s": summary["mean_elapsed_s"],
                            "error_abs_ul": summary["error_abs_ul"],
                        },
                    },
                }
            ],
            "submitted_by": connection["owner_id"],
            "source": "api",
            "verbosity": "standard",
        },
        connection=connection,
    )
    _ensure_bo_mcp_success(_BO_MCP_TOOL_SUBMIT_RESULTS, response)

    bo_suggestion["result_submission"] = {
        "submitted_at": datetime.now(UTC).isoformat(),
        "objective_values": objective_values,
        "result_ids": list(response.get("result_ids") or []),
        "warnings": list(response.get("warnings") or []),
    }
    suggestion_metadata["bo_mcp"] = bo_suggestion
    return suggestion_metadata, response


def _resolve_random_seed(*, override_config: Mapping[str, Any], campaign_id: int) -> int:
    explicit = override_config.get("bo_mcp.random_seed")
    if explicit is not None:
        return int(explicit)
    return int(campaign_id)


def _bo_mcp_objectives(*, objective_mode: str, target_volume_ul: float) -> List[Dict[str, Any]]:
    objectives = [
        {
            "name": "volume_error_abs_ul",
            "direction": "minimize",
            "unit": "uL",
            "target": 0.0,
        }
    ]
    if objective_mode == "multi":
        objectives.append(
            {
                "name": "elapsed_s",
                "direction": "minimize",
                "unit": "s",
            }
        )
    del target_volume_ul
    return objectives


def _target_volume_for_detail(
    suggestion_detail: Mapping[str, Any],
    campaign: Mapping[str, Any],
) -> float:
    fixed_context = dict(suggestion_detail.get("fixed_context") or {})
    if fixed_context.get("target_volume_ul") is not None:
        return float(fixed_context["target_volume_ul"])
    if suggestion_detail.get("target_volume_ul") is not None:
        return float(suggestion_detail["target_volume_ul"])
    state_json = dict(campaign.get("state_json") or {})
    if state_json.get("current_target_volume_ul") is not None:
        return float(state_json["current_target_volume_ul"])
    objective_config = dict(campaign.get("objective_config") or {})
    if objective_config.get("target_volume_ul") is not None:
        return float(objective_config["target_volume_ul"])
    raise ValueError("Unable to resolve target_volume_ul for BO-MCP submission")


def _map_remote_suggestion(
    remote_suggestion: Mapping[str, Any],
    *,
    remote_campaign_id: str,
    objective_mode: str,
    fixed_context: Mapping[str, Any],
    result_requirements: Mapping[str, Any],
) -> Dict[str, Any]:
    provenance = dict(remote_suggestion.get("provenance") or {})
    metadata_json = {
        "bo_mcp": {
            "remote_campaign_id": remote_campaign_id,
            "remote_suggestion_id": str(remote_suggestion.get("id")) if remote_suggestion.get("id") else None,
            "created_at": remote_suggestion.get("created_at"),
            "iteration": provenance.get("iteration"),
            "batch_index": provenance.get("batch_index"),
            "generation_method": provenance.get("generation_method"),
            "acquisition_value": provenance.get("acquisition_value"),
            "model_uncertainty": provenance.get("model_uncertainty"),
            "acquisition_function": provenance.get("acquisition_function"),
            "model_type": provenance.get("model_type"),
            "model_version": provenance.get("model_version"),
            "confidence_level": provenance.get("confidence_level"),
            "explanation": provenance.get("explanation"),
        }
    }
    return {
        "params": dict(remote_suggestion.get("parameter_values") or {}),
        "fixed_context": dict(fixed_context),
        "metadata_json": metadata_json,
        "suggestor_type": "bo_mcp_multi_objective" if objective_mode == "multi" else "bo_mcp_single_objective",
        "result_requirements": dict(result_requirements),
    }


def _ensure_bo_mcp_success(tool_name: str, response: Mapping[str, Any]) -> None:
    if response.get("success"):
        return
    errors = list(response.get("errors") or [])
    error = response.get("error")
    if isinstance(error, Mapping):
        message = error.get("message")
        if message:
            errors.append(str(message))
    joined = "; ".join(dict.fromkeys(str(item) for item in errors if item))
    raise BoMcpProtocolError(f"BO-MCP tool {tool_name} failed: {joined or 'unknown error'}")


def _call_bo_mcp_api(
    method: str,
    path: str,
    *,
    connection: Mapping[str, Any],
    json_body: Mapping[str, Any] | None = None,
) -> Dict[str, Any]:
    try:
        import httpx
    except Exception as exc:  # pragma: no cover
        raise BoMcpUnavailableError("The Python http client is unavailable for BO-MCP API bootstrap.") from exc

    api_url = connection.get("api_url")
    api_key = connection.get("api_key")
    if not api_url or not api_key:
        raise BoMcpUnavailableError(
            "BO-MCP API bootstrap requires both api_url and api_key. "
            "Set SUGGESTION_V1_BO_MCP_API_URL and SUGGESTION_V1_BO_MCP_API_KEY, "
            "or configure SUGGESTION_V1_BO_MCP_OWNER_ID with a BO-MCP user UUID."
        )

    url = f"{str(api_url).rstrip('/')}/{path.lstrip('/')}"
    try:
        response = httpx.request(
            method=method.upper(),
            url=url,
            headers={"x-api-key": str(api_key)},
            json=dict(json_body or {}),
            timeout=10.0,
        )
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise BoMcpUnavailableError(f"Unable to reach BO-MCP API bootstrap endpoint {url}: {exc}") from exc

    try:
        payload = response.json()
    except ValueError as exc:
        raise BoMcpProtocolError(f"BO-MCP API bootstrap response from {url} was not valid JSON") from exc
    if not isinstance(payload, Mapping):
        raise BoMcpProtocolError(f"BO-MCP API bootstrap response from {url} was not a JSON object")
    return dict(payload)


def call_bo_mcp_tool(
    tool_name: str,
    arguments: Mapping[str, Any],
    *,
    connection: Mapping[str, Any],
) -> Dict[str, Any]:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(
            _call_bo_mcp_tool_async(
                tool_name,
                arguments,
                connection=connection,
            )
        )
    raise BoMcpProtocolError(
        "BO-MCP tool calls require a synchronous context in suggestion_v1. "
        "Call from the existing sync service flow instead of an active event loop."
    )


async def _call_bo_mcp_tool_async(
    tool_name: str,
    arguments: Mapping[str, Any],
    *,
    connection: Mapping[str, Any],
) -> Dict[str, Any]:
    try:
        from mcp import ClientSession
        from mcp.client.sse import sse_client
    except Exception as exc:  # pragma: no cover
        raise BoMcpUnavailableError(
            "The Python MCP client is unavailable. Install the `mcp` package to use remote BO-MCP."
        ) from exc

    logger.info("bo_mcp_call tool=%s sse_url=%s", tool_name, connection["sse_url"])
    async with sse_client(connection["sse_url"]) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            result = await session.call_tool(tool_name, dict(arguments))
    return _parse_tool_result(result)


def _parse_tool_result(result: Any) -> Dict[str, Any]:
    if isinstance(result, dict):
        return dict(result)

    structured = getattr(result, "structuredContent", None)
    if structured is None:
        structured = getattr(result, "structured_content", None)
    if structured is not None:
        if isinstance(structured, Mapping):
            return dict(structured)
        if hasattr(structured, "model_dump"):
            return dict(structured.model_dump())

    content = getattr(result, "content", None) or []
    text_payloads: List[str] = []
    for item in content:
        text = getattr(item, "text", None)
        if text is None and isinstance(item, Mapping):
            text = item.get("text")
        if not text:
            continue
        text_payloads.append(str(text))
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, Mapping):
            return dict(parsed)

    is_error = bool(getattr(result, "isError", False) or getattr(result, "is_error", False))
    if is_error:
        message = " ".join(dict.fromkeys(item.strip() for item in text_payloads if item and item.strip()))
        return {
            "success": False,
            "errors": [message or "BO-MCP returned an unspecified MCP tool error"],
        }

    raise BoMcpProtocolError("Unable to parse BO-MCP tool result payload")


def generate_bo_mcp_suggestions(
    *,
    parameter_schema: Dict[str, Any],
    target_volume_ul: float,
    suggestion_details: CampaignHistory | List[Mapping[str, Any]],
    round_size: int,
    fixed_context: Dict[str, Any],
    result_requirements: Dict[str, Any],
    override_config: Dict[str, Any],
    objective_mode: str = "multi",
    state_json: Dict[str, Any] | None = None,
    optimizer_config: Dict[str, Any] | None = None,
) -> List[Dict[str, Any]]:
    del target_volume_ul, suggestion_details
    optimizer = BoMcpOptimizer()
    state_key = _BO_MCP_STATE_KEY
    prior_state = dict((state_json or {}).get(state_key) or {})
    output = optimizer.generate_candidates(
        parameter_schema=parameter_schema,
        fixed_context=fixed_context,
        objective_config={},
        override_config=override_config,
        history=ensure_campaign_history([]),
        batch_size=round_size,
        state=prior_state,
        context=optimizer_config or {},
        optimizer_config={
            "target_volume_ul": fixed_context.get("target_volume_ul"),
            "objective_mode": objective_mode,
            "result_requirements": result_requirements,
            **dict(optimizer_config or {}),
        },
    )
    if state_json is not None:
        state_json[state_key] = dict(output.state or {})
        progress_map = dict(state_json.get("bo_mcp_progress") or {})
        progress_map[state_key] = dict(output.progress or {})
        state_json["bo_mcp_progress"] = progress_map
    return output.suggestions
