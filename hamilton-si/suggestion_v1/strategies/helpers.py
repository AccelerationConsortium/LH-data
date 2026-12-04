from __future__ import annotations

import random
from typing import Any, Dict, List

from ..validation import validate_params


def evenly_spaced_suggestions(
    *,
    parameter_schema: Dict[str, Any],
    round_size: int,
    fixed_params: Dict[str, Any] | None = None,
    fixed_context: Dict[str, Any] | None = None,
    suggestor_type: str = "grid",
    result_requirements: Dict[str, Any],
) -> List[Dict[str, Any]]:
    fixed_params = fixed_params or {}
    fixed_context = fixed_context or {}
    items = list(parameter_schema.items())
    suggestions: List[Dict[str, Any]] = []
    for idx in range(round_size):
        params: Dict[str, Any] = {}
        for offset, (name, spec) in enumerate(items):
            if name in fixed_params:
                params[name] = fixed_params[name]
                continue
            param_type = spec.get("type", "float")
            if param_type == "choice":
                choices = spec.get("choices", [])
                params[name] = choices[idx % len(choices)] if choices else None
                continue
            minimum = float(spec.get("min", 0))
            maximum = float(spec.get("max", minimum))
            if round_size == 1 or maximum == minimum:
                params[name] = minimum
            else:
                fraction = (idx + offset) % round_size / max(round_size - 1, 1)
                params[name] = minimum + ((maximum - minimum) * fraction)
        suggestions.append(
            {
                "params": validate_params(params, parameter_schema),
                "fixed_context": dict(fixed_context),
                "suggestor_type": suggestor_type,
                "result_requirements": result_requirements,
            }
        )
    return suggestions


def local_refinement_suggestions(
    *,
    parameter_schema: Dict[str, Any],
    center_params: Dict[str, Any],
    round_size: int,
    search_fraction: float,
    fixed_context: Dict[str, Any] | None = None,
    result_requirements: Dict[str, Any],
    suggestor_type: str = "local_refine",
) -> List[Dict[str, Any]]:
    fixed_context = fixed_context or {}
    items = list(parameter_schema.items())
    suggestions: List[Dict[str, Any]] = []
    for idx in range(round_size):
        params: Dict[str, Any] = {}
        for offset, (name, spec) in enumerate(items):
            base = center_params.get(name)
            param_type = spec.get("type", "float")
            if param_type == "choice":
                params[name] = base if base is not None else (spec.get("choices") or [None])[0]
                continue
            minimum = float(spec.get("min", 0))
            maximum = float(spec.get("max", minimum))
            center = float(base if base is not None else (minimum + maximum) / 2)
            span = max((maximum - minimum) * search_fraction, spec.get("round_to", 0.1))
            local_min = max(minimum, center - span)
            local_max = min(maximum, center + span)
            if round_size == 1 or local_min == local_max:
                params[name] = center
            else:
                fraction = (idx + offset) % round_size / max(round_size - 1, 1)
                params[name] = local_min + ((local_max - local_min) * fraction)
        suggestions.append(
            {
                "params": validate_params(params, parameter_schema),
                "fixed_context": dict(fixed_context),
                "suggestor_type": suggestor_type,
                "result_requirements": result_requirements,
            }
        )
    return suggestions


def random_suggestions(
    *,
    parameter_schema: Dict[str, Any],
    round_size: int,
    fixed_params: Dict[str, Any] | None = None,
    fixed_context: Dict[str, Any] | None = None,
    result_requirements: Dict[str, Any],
    suggestor_type: str = "random",
    rng: random.Random | None = None,
) -> List[Dict[str, Any]]:
    fixed_params = fixed_params or {}
    fixed_context = fixed_context or {}
    rng = rng or random.Random()
    suggestions: List[Dict[str, Any]] = []
    for _ in range(round_size):
        params: Dict[str, Any] = {}
        for name, spec in parameter_schema.items():
            if name in fixed_params:
                params[name] = fixed_params[name]
                continue
            param_type = spec.get("type", "float")
            if param_type == "choice":
                choices = spec.get("choices", [])
                params[name] = rng.choice(choices) if choices else None
                continue
            minimum = float(spec.get("min", 0))
            maximum = float(spec.get("max", minimum))
            if minimum == maximum:
                value = minimum
            elif param_type == "int":
                value = rng.randint(int(minimum), int(maximum))
            else:
                value = rng.uniform(minimum, maximum)
            params[name] = value
        suggestions.append(
            {
                "params": validate_params(params, parameter_schema),
                "fixed_context": dict(fixed_context),
                "suggestor_type": suggestor_type,
                "result_requirements": result_requirements,
            }
        )
    return suggestions
