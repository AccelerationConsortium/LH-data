from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict

from .prior import scheduled_target_volumes
from .store import CalibrationStore


@dataclass(frozen=True)
class VolumeCalibrationPlan:
    target_volume_ul: float
    entry_stage: str
    confidence: str
    predicted_oa: float
    skip_two_point: bool
    seeded_from_prior: bool

    def as_dict(self) -> Dict[str, Any]:
        return {
            "target_volume_ul": self.target_volume_ul,
            "entry_stage": self.entry_stage,
            "confidence": self.confidence,
            "predicted_oa": self.predicted_oa,
            "skip_two_point": self.skip_two_point,
            "seeded_from_prior": self.seeded_from_prior,
        }


def plan_volume(
    store: CalibrationStore,
    target_volume_ul: float,
    override_config: Dict[str, Any],
    *,
    objective_config: Dict[str, Any] | None = None,
) -> VolumeCalibrationPlan:
    confidence = store.confidence(target_volume_ul, override_config)
    predicted_oa = store.predict_oa(target_volume_ul)
    verify_only = bool(override_config.get("volume_oa_calibrate.verify_only", False))
    allow_skip = bool(override_config.get("volume_oa_calibrate.allow_skip_two_point", False))
    always_recalibrate_targets = bool(
        override_config.get(
            "volume_oa_calibrate.always_recalibrate_targets",
            True,
        )
    )

    objective_config = objective_config or store.objective_config
    scheduled = scheduled_target_volumes(objective_config)
    is_scheduled_target = float(target_volume_ul) in {float(value) for value in scheduled}
    prior_anchors = store.prior_oa_anchors()
    seeded_from_prior = float(target_volume_ul) in prior_anchors

    if always_recalibrate_targets and is_scheduled_target:
        entry_stage = "two_point"
        skip_two_point = False
    elif verify_only:
        entry_stage = "verify"
        skip_two_point = True
    elif allow_skip and confidence == "high":
        entry_stage = "verify"
        skip_two_point = True
    else:
        entry_stage = "two_point"
        skip_two_point = False

    return VolumeCalibrationPlan(
        target_volume_ul=float(target_volume_ul),
        entry_stage=entry_stage,
        confidence=confidence,
        predicted_oa=float(predicted_oa),
        skip_two_point=skip_two_point,
        seeded_from_prior=seeded_from_prior,
    )
