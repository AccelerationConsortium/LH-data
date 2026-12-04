from __future__ import annotations

from typing import Any, Dict, List, Mapping


def parse_prior_oa_anchors(
    objective_config: Dict[str, Any],
    calibration_param: str = "overaspirate_vol",
) -> Dict[float, float]:
    """Parse historical (volume, OA) pairs from a prior calibration session.

    These anchors seed two-point center values but never skip calibration for
    volumes listed in ``target_volumes_ul``.
    """

    anchors: Dict[float, float] = {}

    direct = objective_config.get("prior_oa_by_volume") or {}
    for key, value in direct.items():
        anchors[float(key)] = float(value)

    for entry in objective_config.get("prior_calibration") or []:
        if not isinstance(entry, Mapping):
            continue
        volume = entry.get("volume_ul", entry.get("volume"))
        oa = entry.get(calibration_param, entry.get("oa", entry.get("overaspirate_vol")))
        if volume is None or oa is None:
            continue
        anchors[float(volume)] = float(oa)

    return anchors


def prior_calibration_entries(objective_config: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Normalized prior calibration records for metadata and UI display."""

    entries: List[Dict[str, Any]] = []
    for entry in objective_config.get("prior_calibration") or []:
        if isinstance(entry, Mapping):
            entries.append(dict(entry))
    for volume, oa in sorted(parse_prior_oa_anchors(objective_config).items()):
        if any(float(item.get("volume_ul", item.get("volume", -1))) == volume for item in entries):
            continue
        entries.append({"volume_ul": volume, "overaspirate_vol": oa})
    return entries


def scheduled_target_volumes(objective_config: Dict[str, Any]) -> List[float]:
    raw = objective_config.get("target_volumes_ul") or objective_config.get("output_volumes_ul") or []
    return [float(value) for value in raw]
