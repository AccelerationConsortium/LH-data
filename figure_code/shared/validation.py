"""Loaders for the N9 volume-validation figures (Figure 7)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from data_tables import N9_TWO_POINT_SESSION, two_point_session

# Display order and labels for the 50 µL re-test of stored liquid classes (Figure 7B).
SESSION_DRIFT_LIQUIDS = [
    ("water", "Water"),
    ("dmso", "DMSO"),
    ("ethanol", "Ethanol"),
    ("pva_dmso", "PVA–DMSO"),
]

TOLERANCE_PCT = 3.0

_LIQUID_KEY = {
    "water": "water",
    "Water": "water",
    "ethanol": "ethanol",
    "Ethanol": "ethanol",
    "DMSO": "dmso",
    "dmso": "dmso",
    "PVA_DMSO": "pva_dmso",
    "PVA–DMSO": "pva_dmso",
    "PVA-DMSO": "pva_dmso",
}


def _liquid_key(name: str) -> str:
    return _LIQUID_KEY.get(str(name), str(name).lower().replace("-", "_"))


def load_cross_volume_validation() -> pd.DataFrame:
    """N9 two-point Point-3 validation across 25–100 µL (four liquids)."""
    details = two_point_session()
    val = details[details["point"] == "point_3_validation"].copy()
    val["liquid_key"] = val["liquid"].map(_liquid_key)
    val["target_ul"] = val["volume_target_ul"].astype(float)
    val["measured_ul"] = val["volume_measured_ul"].astype(float)
    val["apd_pct"] = (val["measured_ul"] - val["target_ul"]).abs() / val["target_ul"] * 100.0

    agg = (
        val.groupby(["liquid_key", "target_ul"], as_index=False)
        .agg(
            measured_mean_ul=("measured_ul", "mean"),
            measured_std_ul=("measured_ul", "std"),
            apd_mean_pct=("apd_pct", "mean"),
            n_replicates=("measured_ul", "count"),
        )
        .sort_values(["liquid_key", "target_ul"])
    )
    r2_rows = []
    for key, sub in agg.groupby("liquid_key"):
        if len(sub) < 2:
            r2 = np.nan
        else:
            corr = np.corrcoef(sub["target_ul"], sub["measured_mean_ul"])[0, 1]
            r2 = float(corr**2)
        r2_rows.append(
            {
                "liquid_key": key,
                "r2": r2,
                "worst_apd_pct": float(sub["apd_mean_pct"].max()),
            }
        )
    agg = agg.merge(pd.DataFrame(r2_rows), on="liquid_key", how="left")
    agg["source"] = N9_TWO_POINT_SESSION.name
    return agg


def load_cross_volume_replicates() -> pd.DataFrame:
    """Per-replicate Point-3 validation points for scatter plots."""
    details = two_point_session()
    val = details[details["point"] == "point_3_validation"].copy()
    val["liquid_key"] = val["liquid"].map(_liquid_key)
    val["target_ul"] = val["volume_target_ul"].astype(float)
    val["measured_ul"] = val["volume_measured_ul"].astype(float)
    val["apd_pct"] = (val["measured_ul"] - val["target_ul"]).abs() / val["target_ul"] * 100.0
    val["source"] = N9_TWO_POINT_SESSION.name
    return val[
        ["liquid_key", "target_ul", "measured_ul", "apd_pct", "replicate", "overaspirate_uL", "source"]
    ].reset_index(drop=True)


def load_session_drift_without_correction() -> pd.DataFrame:
    """Stored liquid classes re-tested at 50 µL without overaspirate correction.

    Signed mean error of the Point-1 transfers (stored overaspirate volume) in the
    2 June 2026 two-point session, computed from the measurement records.
    """
    target_ul = 50.0
    details = two_point_session()
    p1 = details[
        (details["point"] == "point_1")
        & (details["volume_target_ul"].astype(float) == target_ul)
    ].copy()
    p1["liquid_key"] = p1["liquid"].map(_liquid_key)
    p1["measured_ul"] = p1["volume_measured_ul"].astype(float)
    rows = []
    for key, label in SESSION_DRIFT_LIQUIDS:
        vals = p1.loc[p1["liquid_key"] == key, "measured_ul"]
        apd = (float(vals.mean()) - target_ul) / target_ul * 100.0
        rows.append(
            {
                "liquid_key": key,
                "liquid": label,
                "apd_pct": apd,
                "within_tolerance": abs(apd) <= TOLERANCE_PCT,
                "n_replicates": int(vals.count()),
            }
        )
    df = pd.DataFrame(rows)
    df["abs_apd_pct"] = df["apd_pct"].abs()
    df["source"] = N9_TWO_POINT_SESSION.name
    return df
