from __future__ import annotations

from typing import Any, Dict, Mapping

from ..strategies.volume_param_extrapolation import (
    build_oa_anchors,
    linear_scalar_at_volume,
    parse_seed_params_by_volume,
    resolve_params_for_volume,
)
from .prior import parse_prior_oa_anchors


class CalibrationStore:
    """Campaign-scoped OA anchors, shared recipe, and volume predictions."""

    def __init__(
        self,
        *,
        objective_config: Dict[str, Any],
        tuned_params_by_volume: Mapping[float, Mapping[str, Any]] | None = None,
        calibration_param: str = "overaspirate_vol",
    ) -> None:
        self.objective_config = objective_config
        self.calibration_param = calibration_param
        self.tuned_params_by_volume = {
            float(volume): dict(params)
            for volume, params in (tuned_params_by_volume or {}).items()
        }

    def prior_oa_anchors(self) -> Dict[float, float]:
        return parse_prior_oa_anchors(self.objective_config, self.calibration_param)

    def shared_params(self) -> Dict[str, Any]:
        shared = dict(self.objective_config.get("shared_params") or {})
        if shared:
            return shared
        seed = self.objective_config.get("seed_params") or {}
        if seed:
            return dict(seed)
        by_volume = parse_seed_params_by_volume(self.objective_config)
        if by_volume:
            nearest = min(by_volume.keys(), key=lambda item: abs(item - self._default_volume()))
            return dict(by_volume[nearest])
        return {}

    def oa_anchors(self) -> Dict[float, float]:
        """Merged anchors for OA prediction (prior < seeds < this-campaign tuned)."""

        anchors = dict(self.prior_oa_anchors())
        anchors.update(
            build_oa_anchors(
                objective_config=self.objective_config,
                tuned_params_by_volume={},
                calibration_param=self.calibration_param,
            )
        )
        for volume, params in self.tuned_params_by_volume.items():
            if self.calibration_param in params:
                anchors[float(volume)] = float(params[self.calibration_param])
        return anchors

    def measured_anchor_volumes(self) -> list[float]:
        """Volumes with committed tuned params from this campaign."""

        return sorted(self.tuned_params_by_volume.keys())

    def predict_oa(self, volume_ul: float, *, allow_extrapolate: bool = True) -> float:
        anchors = self.oa_anchors()
        if not anchors:
            shared = self.shared_params()
            if self.calibration_param in shared:
                return float(shared[self.calibration_param])
            return 0.0
        return linear_scalar_at_volume(
            float(volume_ul),
            anchors,
            allow_extrapolate=allow_extrapolate,
        )

    def resolve_params(
        self,
        volume_ul: float,
        *,
        parameter_schema: Dict[str, Any],
        override_config: Dict[str, Any],
        oa_override: float | None = None,
    ) -> Dict[str, Any]:
        params = resolve_params_for_volume(
            volume_ul,
            objective_config=self.objective_config,
            parameter_schema=parameter_schema,
            override_config=override_config,
            tuned_params_by_volume=self.tuned_params_by_volume,
        )
        if oa_override is not None:
            params[self.calibration_param] = float(oa_override)
        return params

    def confidence(self, volume_ul: float, override_config: Dict[str, Any]) -> str:
        """Return high, medium, or low confidence for skipping two-point.

        Prior-calibration anchors never confer high confidence. Scheduled target
        volumes are always recalibrated unless verify-only mode is enabled.
        """

        volume_ul = float(volume_ul)
        anchors = self.oa_anchors()
        measured = self.measured_anchor_volumes()
        min_measured = int(override_config.get("volume_oa_calibrate.min_measured_anchors_for_verify_only", 2))
        max_extrapolate = float(
            override_config.get("volume_oa_calibrate.max_extrapolation_ul_for_verify_only", 0.0)
        )

        if volume_ul in self.tuned_params_by_volume:
            return "high"

        if volume_ul in anchors and not measured:
            if override_config.get("volume_oa_calibrate.verify_only_on_seed_anchors", False):
                return "high"
            return "medium"

        if len(measured) >= min_measured and anchors:
            anchor_volumes = sorted(anchors.keys())
            if anchor_volumes[0] <= volume_ul <= anchor_volumes[-1]:
                return "high"
            gap = min(abs(volume_ul - anchor_volumes[0]), abs(volume_ul - anchor_volumes[-1]))
            if max_extrapolate > 0 and gap <= max_extrapolate:
                return "high"

        return "medium"

    def _default_volume(self) -> float:
        targets = self.objective_config.get("target_volumes_ul") or [100.0]
        return float(targets[0])
