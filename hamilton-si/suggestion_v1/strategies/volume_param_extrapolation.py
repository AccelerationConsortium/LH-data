from __future__ import annotations

import math
from typing import Any, Dict, Mapping


def _float_key_mapping(raw: Mapping[Any, Any] | None) -> Dict[float, float]:
    if not raw:
        return {}
    return {float(key): float(value) for key, value in raw.items()}


def _round_param(value: float, spec: Dict[str, Any] | None) -> float:
    if spec is None:
        return float(value)
    round_to = spec.get("round_to")
    if round_to is not None and float(round_to) > 0:
        return round(float(value) / float(round_to)) * float(round_to)
    return float(value)


def _clamp_param(value: float, spec: Dict[str, Any] | None) -> float:
    if spec is None:
        return float(value)
    minimum = float(spec.get("min", value))
    maximum = float(spec.get("max", value))
    return max(minimum, min(maximum, float(value)))


def linear_scalar_at_volume(
    volume_ul: float,
    anchors: Mapping[float, float],
    *,
    allow_extrapolate: bool = True,
) -> float:
    """Linear interpolation or extrapolation on (volume, scalar) anchor points."""

    if not anchors:
        raise ValueError("At least one anchor point is required for volume extrapolation")
    volume_ul = float(volume_ul)
    if volume_ul in anchors:
        return float(anchors[volume_ul])
    points = sorted((float(volume), float(value)) for volume, value in anchors.items())
    if len(points) == 1:
        return points[0][1]
    for index in range(len(points) - 1):
        left_volume, left_value = points[index]
        right_volume, right_value = points[index + 1]
        if left_volume <= volume_ul <= right_volume:
            if math.isclose(left_volume, right_volume):
                return left_value
            fraction = (volume_ul - left_volume) / (right_volume - left_volume)
            return left_value + fraction * (right_value - left_value)
    if not allow_extrapolate:
        return min(points, key=lambda item: abs(item[0] - volume_ul))[1]
    if volume_ul < points[0][0]:
        left_volume, left_value = points[0]
        right_volume, right_value = points[1]
    else:
        left_volume, left_value = points[-2]
        right_volume, right_value = points[-1]
    if math.isclose(left_volume, right_volume):
        return left_value
    fraction = (volume_ul - left_volume) / (right_volume - left_volume)
    return left_value + fraction * (right_value - left_value)


def parse_seed_params_by_volume(objective_config: Dict[str, Any]) -> Dict[float, Dict[str, Any]]:
    raw = objective_config.get("seed_params_by_volume") or {}
    parsed: Dict[float, Dict[str, Any]] = {}
    for key, value in raw.items():
        parsed[float(key)] = dict(value or {})
    return parsed


def parse_overaspirate_by_volume(objective_config: Dict[str, Any]) -> Dict[float, float]:
    direct = _float_key_mapping(objective_config.get("overaspirate_by_volume"))
    if direct:
        return direct
    extracted: Dict[float, float] = {}
    for volume, params in parse_seed_params_by_volume(objective_config).items():
        if "overaspirate_vol" in params:
            extracted[volume] = float(params["overaspirate_vol"])
    return extracted


def nearest_seed_params(
    volume_ul: float,
    seed_params_by_volume: Mapping[float, Mapping[str, Any]],
) -> Dict[str, Any]:
    if not seed_params_by_volume:
        return {}
    nearest_volume = min(seed_params_by_volume.keys(), key=lambda item: abs(item - volume_ul))
    return dict(seed_params_by_volume[nearest_volume])


def build_oa_anchors(
    *,
    objective_config: Dict[str, Any],
    tuned_params_by_volume: Mapping[float, Mapping[str, Any]] | None,
    calibration_param: str,
) -> Dict[float, float]:
    anchors = parse_overaspirate_by_volume(objective_config)
    for volume, params in parse_seed_params_by_volume(objective_config).items():
        if calibration_param in params:
            anchors[volume] = float(params[calibration_param])
    for volume, params in (tuned_params_by_volume or {}).items():
        if calibration_param in params:
            anchors[float(volume)] = float(params[calibration_param])
    return anchors


def resolve_params_for_volume(
    volume_ul: float,
    *,
    objective_config: Dict[str, Any],
    parameter_schema: Dict[str, Any],
    override_config: Dict[str, Any],
    tuned_params_by_volume: Mapping[float, Mapping[str, Any]] | None = None,
) -> Dict[str, Any]:
    """Resolve full parameter set for a target volume using seeds, tuning, and extrapolation."""

    volume_ul = float(volume_ul)
    seed_params_by_volume = parse_seed_params_by_volume(objective_config)
    calibration_param = str(override_config.get("calibrate.parameter_name", "overaspirate_vol"))
    volume_dependent = list(
        override_config.get("transfer.volume_dependent_params", [calibration_param])
    )
    allow_extrapolate = bool(override_config.get("calibrate.allow_extrapolation", True))

    if volume_ul in seed_params_by_volume and seed_params_by_volume[volume_ul]:
        return dict(seed_params_by_volume[volume_ul])

    params = dict(objective_config.get("shared_params") or {})
    if not params:
        params = nearest_seed_params(volume_ul, seed_params_by_volume)

    oa_anchors = build_oa_anchors(
        objective_config=objective_config,
        tuned_params_by_volume=tuned_params_by_volume,
        calibration_param=calibration_param,
    )
    if calibration_param in oa_anchors or oa_anchors:
        interpolated = linear_scalar_at_volume(
            volume_ul,
            oa_anchors,
            allow_extrapolate=allow_extrapolate,
        )
        spec = parameter_schema.get(calibration_param)
        params[calibration_param] = _round_param(
            _clamp_param(interpolated, spec),
            spec,
        )

    for param_name in volume_dependent:
        if param_name == calibration_param:
            continue
        anchors: Dict[float, float] = {}
        for seed_volume, seed_params in seed_params_by_volume.items():
            if param_name in seed_params:
                anchors[seed_volume] = float(seed_params[param_name])
        for tuned_volume, tuned_params in (tuned_params_by_volume or {}).items():
            if param_name in tuned_params:
                anchors[float(tuned_volume)] = float(tuned_params[param_name])
        if not anchors:
            continue
        spec = parameter_schema.get(param_name)
        interpolated = linear_scalar_at_volume(
            volume_ul,
            anchors,
            allow_extrapolate=allow_extrapolate,
        )
        params[param_name] = _round_param(_clamp_param(interpolated, spec), spec)

    return params


def propose_calibration_adjustment(
    current_value: float,
    *,
    measured_volume_ul: float,
    target_volume_ul: float,
    parameter_schema: Dict[str, Any],
    override_config: Dict[str, Any],
    calibration_param: str,
) -> float:
    """Adjust a volume-dependent scalar based on measured vs target volume error."""

    error_ul = float(measured_volume_ul) - float(target_volume_ul)
    gain = float(override_config.get("calibrate.oa_error_gain", 0.67))
    min_step = float(override_config.get("calibrate.oa_min_step", 0.5))
    delta = -error_ul * gain
    if abs(delta) < min_step and abs(error_ul) > 0:
        delta = -min_step if error_ul > 0 else min_step
    spec = parameter_schema.get(calibration_param)
    adjusted = _clamp_param(float(current_value) + delta, spec)
    return _round_param(adjusted, spec)


def volume_tolerance_ul(target_volume_ul: float, override_config: Dict[str, Any]) -> float:
    absolute = override_config.get("calibrate.tolerance_abs_ul")
    if absolute is not None:
        return float(absolute)
    pct = float(override_config.get("calibrate.tolerance_pct", 1.0))
    floor = float(override_config.get("calibrate.tolerance_abs_floor", 1.0))
    return max(floor, float(target_volume_ul) * pct / 100.0)
