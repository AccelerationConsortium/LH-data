from __future__ import annotations

from typing import Any, Dict

from .volume_oa_calibrate import VolumeOaCalibrateStrategy


class VolumeOaCalibrateConditionalVerifyStrategy(VolumeOaCalibrateStrategy):
    """OA-only calibration with conditional confirmation on verify/adapt reads.

    Same locked-recipe two-point -> verify -> adapt flow as ``volume_oa_calibrate``,
    but when a verify or adapt measurement is within ``conditional.confirm_tolerance_pct``
    of the target, a second confirmation run with identical parameters is appended
    before the stage advances.
    """

    name = "volume_oa_calibrate_conditional_verify"
    label = "Volume OA Calibrate (Conditional Verify)"
    description = (
        "Multi-target OA calibration with locked shared params. Two-point interpolation, "
        "verification, and adapt rounds; a confirmation measurement is taken only when "
        "the first verify/adapt reading is within tolerance of the target."
    )

    def _conditional_verify_enabled(self, override_config: Dict[str, Any]) -> bool:
        if override_config.get("volume_oa_calibrate.conditional_verify") is False:
            return False
        return True

    def _override_config_defaults(self) -> Dict[str, Any]:
        defaults = super()._override_config_defaults()
        defaults.update(
            {
                "volume_oa_calibrate.conditional_verify": True,
                "conditional.confirm_tolerance_pct": 3.0,
            }
        )
        return defaults
