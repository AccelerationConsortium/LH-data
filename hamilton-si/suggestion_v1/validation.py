from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict


class ValidationError(ValueError):
    pass


def _round_numeric(value: float, spec: Dict[str, Any]) -> float:
    if "round_to" in spec:
        step = Decimal(str(spec["round_to"]))
        rounded = (Decimal(str(value)) / step).quantize(Decimal("1"), rounding=ROUND_HALF_UP) * step
        return float(rounded)
    if "decimals" in spec:
        return round(float(value), int(spec["decimals"]))
    return float(value)


def validate_params(params: Dict[str, Any], parameter_schema: Dict[str, Any]) -> Dict[str, Any]:
    cleaned: Dict[str, Any] = {}
    for name, spec in parameter_schema.items():
        if spec.get("required", True) and name not in params:
            raise ValidationError(f"Missing required parameter: {name}")
        if name not in params:
            continue
        value = params[name]
        param_type = spec.get("type", "float")
        if param_type in {"float", "int"}:
            if not isinstance(value, (int, float)):
                raise ValidationError(f"Parameter {name} must be numeric")
            numeric = float(value)
            if "min" in spec and numeric < spec["min"]:
                raise ValidationError(f"Parameter {name} below minimum")
            if "max" in spec and numeric > spec["max"]:
                raise ValidationError(f"Parameter {name} above maximum")
            numeric = _round_numeric(numeric, spec)
            cleaned[name] = int(numeric) if param_type == "int" else numeric
        elif param_type == "choice":
            choices = spec.get("choices", [])
            if value not in choices:
                raise ValidationError(f"Parameter {name} must be one of {choices}")
            cleaned[name] = value
        else:
            cleaned[name] = value

    extra = set(params) - set(parameter_schema)
    if extra:
        raise ValidationError(f"Unexpected parameters: {sorted(extra)}")
    return cleaned
