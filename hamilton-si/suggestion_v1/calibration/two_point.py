from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class TwoPointResult:
    target_volume_ul: float
    optimal_oa: float
    slope_ul_per_ul: float
    slope_trusted: bool
    reference_oa: float
    reference_volume_ul: float


def slope_from_points(
    oa_a: float,
    volume_a: float,
    oa_b: float,
    volume_b: float,
) -> float:
    delta_oa = float(oa_b) - float(oa_a)
    if math.isclose(delta_oa, 0.0):
        raise ValueError("Two-point calibration requires different overaspirate values")
    return (float(volume_b) - float(volume_a)) / delta_oa


def _order_points(
    oa_a: float,
    volume_a: float,
    oa_b: float,
    volume_b: float,
) -> Tuple[float, float, float, float]:
    if oa_a <= oa_b:
        return oa_a, volume_a, oa_b, volume_b
    return oa_b, volume_b, oa_a, volume_a


def interpolate_oa_for_target(
    *,
    target_volume_ul: float,
    reference_oa: float,
    reference_volume_ul: float,
    slope_ul_per_ul: float,
) -> float:
    if math.isclose(slope_ul_per_ul, 0.0):
        raise ValueError("Cannot interpolate OA with zero delivery slope")
    return float(reference_oa) + (float(target_volume_ul) - float(reference_volume_ul)) / float(
        slope_ul_per_ul
    )


def interpolate_oa_from_points(
    *,
    target_volume_ul: float,
    oa_a: float,
    volume_a: float,
    oa_b: float,
    volume_b: float,
    min_slope: float = 0.1,
    max_slope: float = 1.5,
) -> TwoPointResult:
    """Interpolate optimal OA from two measured (OA, volume) points."""

    low_oa, low_volume, high_oa, high_volume = _order_points(oa_a, volume_a, oa_b, volume_b)
    slope = slope_from_points(low_oa, low_volume, high_oa, high_volume)
    slope_trusted = min_slope <= slope <= max_slope

    if slope_trusted:
        optimal_oa = interpolate_oa_for_target(
            target_volume_ul=target_volume_ul,
            reference_oa=low_oa,
            reference_volume_ul=low_volume,
            slope_ul_per_ul=slope,
        )
    else:
        # Conservative fallback: midpoint OA when slope is unreliable.
        optimal_oa = (float(oa_a) + float(oa_b)) / 2.0
        slope = max(min_slope, min(max_slope, slope))

    return TwoPointResult(
        target_volume_ul=float(target_volume_ul),
        optimal_oa=float(optimal_oa),
        slope_ul_per_ul=float(slope),
        slope_trusted=slope_trusted,
        reference_oa=float(low_oa),
        reference_volume_ul=float(low_volume),
    )


def two_point_oa_values(
    center_oa: float,
    *,
    minimum: float,
    maximum: float,
    delta_fraction: float = 0.1,
    min_spread: float = 2.0,
) -> Tuple[float, float]:
    """Return low/high OA for a two-point calibration round."""

    span = max(float(maximum) - float(minimum), 0.1)
    delta = max(float(delta_fraction) * span, float(min_spread))
    low = max(float(minimum), float(center_oa) - delta)
    high = min(float(maximum), float(center_oa) + delta)
    if math.isclose(low, high):
        if high < maximum:
            high = min(maximum, high + min_spread)
        elif low > minimum:
            low = max(minimum, low - min_spread)
    return low, high


def clamp_and_round_oa(value: float, spec: Dict[str, Any] | None) -> float:
    if spec is None:
        return float(value)
    minimum = float(spec.get("min", value))
    maximum = float(spec.get("max", value))
    clamped = max(minimum, min(maximum, float(value)))
    round_to = spec.get("round_to")
    if round_to is not None and float(round_to) > 0:
        return round(clamped / float(round_to)) * float(round_to)
    return clamped
