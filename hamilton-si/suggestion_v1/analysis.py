from __future__ import annotations

from typing import Any, Dict, List


class AnalysisError(ValueError):
    pass


ANALYSIS_METHOD_DESCRIPTORS: Dict[str, Dict[str, Any]] = {
    "identity": {
        "key": "identity",
        "label": "Identity",
        "description": "Passes the observed value through unchanged, optionally renaming the output metric.",
        "config_hints": [
            {
                "key": "input_metric",
                "label": "Input metric",
                "description": "Metric name to read from the raw result.",
                "kind": "string",
                "default": "value",
            },
            {
                "key": "output_metric",
                "label": "Output metric",
                "description": "Metric name to emit after analysis.",
                "kind": "string",
                "default": "value",
            },
        ],
        "config_defaults": {},
    },
    "absorbance_to_volume_ul": {
        "key": "absorbance_to_volume_ul",
        "label": "Absorbance to Volume",
        "description": "Converts absorbance readings into microliters using a linear slope/intercept model.",
        "config_hints": [
            {
                "key": "slope",
                "label": "Slope",
                "description": "Linear slope used to convert absorbance into volume.",
                "kind": "number",
                "default": 1.0,
            },
            {
                "key": "intercept",
                "label": "Intercept",
                "description": "Linear intercept used to convert absorbance into volume.",
                "kind": "number",
                "default": 0.0,
            },
            {
                "key": "output_metric",
                "label": "Output metric",
                "description": "Metric name to emit after analysis.",
                "kind": "string",
                "default": "volume_ul",
            },
            {
                "key": "output_unit",
                "label": "Output unit",
                "description": "Unit label for the converted value.",
                "kind": "string",
                "default": "ul",
            },
        ],
        "config_defaults": {
            "slope": 1.0,
            "intercept": 0.0,
            "output_metric": "volume_ul",
            "output_unit": "ul",
        },
    },
    "absorbance_to_volume_ul_v2": {
        "key": "absorbance_to_volume_ul_v2",
        "label": "Absorbance to Volume v2",
        "description": "Converts absorbance readings into microliters using the v2 linear model.",
        "config_hints": [
            {
                "key": "slope",
                "label": "Slope",
                "description": "Linear slope used to convert absorbance into volume.",
                "kind": "number",
                "default": 1.0,
            },
            {
                "key": "intercept",
                "label": "Intercept",
                "description": "Linear intercept used to convert absorbance into volume.",
                "kind": "number",
                "default": 0.0,
            },
            {
                "key": "output_metric",
                "label": "Output metric",
                "description": "Metric name to emit after analysis.",
                "kind": "string",
                "default": "volume_ul",
            },
            {
                "key": "output_unit",
                "label": "Output unit",
                "description": "Unit label for the converted value.",
                "kind": "string",
                "default": "ul",
            },
        ],
        "config_defaults": {
            "slope": 1.0,
            "intercept": 0.0,
            "output_metric": "volume_ul",
            "output_unit": "ul",
        },
    },
    "scale_delta_g_to_volume_ul": {
        "key": "scale_delta_g_to_volume_ul",
        "label": "Scale Delta to Volume",
        "description": "Converts a scale delta in grams into microliters using density and an optional gram offset.",
        "config_hints": [
            {
                "key": "density_g_per_ml",
                "label": "Density (g/mL)",
                "description": "Liquid density used to convert grams into milliliters.",
                "kind": "number",
                "default": 1.0,
            },
            {
                "key": "offset_g",
                "label": "Offset (g)",
                "description": "Optional gram offset subtracted from the observed scale delta before conversion.",
                "kind": "number",
                "default": 0.0,
            },
            {
                "key": "output_metric",
                "label": "Output metric",
                "description": "Metric name to emit after analysis.",
                "kind": "string",
                "default": "volume_ul",
            },
            {
                "key": "output_unit",
                "label": "Output unit",
                "description": "Unit label for the converted value.",
                "kind": "string",
                "default": "ul",
            },
        ],
        "config_defaults": {
            "density_g_per_ml": 1.0,
            "offset_g": 0.0,
            "output_metric": "volume_ul",
            "output_unit": "ul",
        },
    },
}


def identity(*, value: float | None, unit: str | None, config: Dict[str, Any]) -> List[Dict[str, Any]]:
    if value is None:
        raise AnalysisError("Identity analysis requires a value")
    return [{"metric": config.get("output_metric", config.get("input_metric", "value")), "value": float(value), "unit": unit}]


def absorbance_to_volume_ul(*, value: float | None, unit: str | None, config: Dict[str, Any]) -> List[Dict[str, Any]]:
    if value is None:
        raise AnalysisError("Absorbance analysis requires a value")
    slope = float(config.get("slope", 1.0))
    intercept = float(config.get("intercept", 0.0))
    converted = (float(value) - intercept) / slope if slope != 0 else 0
    converted = max(0.0, converted)
    return [{"metric": config.get("output_metric", "volume_ul"), "value": converted, "unit": config.get("output_unit", "ul")}]


def absorbance_to_volume_ul_v2(*, value: float | None, unit: str | None, config: Dict[str, Any]) -> List[Dict[str, Any]]:
    if value is None:
        raise AnalysisError("Absorbance analysis requires a value")
    slope = float(config.get("slope", 1.0))
    intercept = float(config.get("intercept", 0.0))
    converted = (slope * float(value)) + intercept
    converted = max(0.0, converted)
    return [{"metric": config.get("output_metric", "volume_ul"), "value": converted, "unit": config.get("output_unit", "ul")}]


def scale_delta_g_to_volume_ul(*, value: float | None, unit: str | None, config: Dict[str, Any]) -> List[Dict[str, Any]]:
    if value is None:
        raise AnalysisError("Scale analysis requires a value")
    density_g_per_ml = float(config.get("density_g_per_ml", 1.0))
    if density_g_per_ml <= 0:
        raise AnalysisError("Scale analysis requires density_g_per_ml > 0")
    offset_g = float(config.get("offset_g", 0.0))
    corrected_g = float(value) - offset_g
    converted = max(0.0, (corrected_g / density_g_per_ml) * 1000.0)
    return [{"metric": config.get("output_metric", "volume_ul"), "value": converted, "unit": config.get("output_unit", "ul")}]


METHODS = {
    "identity": identity,
    "absorbance_to_volume_ul": absorbance_to_volume_ul,
    "absorbance_to_volume_ul_v2": absorbance_to_volume_ul_v2,
    "scale_delta_g_to_volume_ul": scale_delta_g_to_volume_ul,
}


def list_analysis_method_descriptors() -> List[Dict[str, Any]]:
    return [dict(ANALYSIS_METHOD_DESCRIPTORS[key]) for key in METHODS]


def run_analysis(method_name: str, *, value: float | None, unit: str | None, config: Dict[str, Any]) -> List[Dict[str, Any]]:
    if method_name not in METHODS:
        raise AnalysisError(f"Unknown analysis method: {method_name}")
    return METHODS[method_name](value=value, unit=unit, config=config)
