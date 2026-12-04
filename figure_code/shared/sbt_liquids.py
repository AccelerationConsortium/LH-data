"""Selected N9 protocols of the tool-augmented (SBT) campaigns for six liquids."""

from __future__ import annotations

import pandas as pd

from data_tables import n9_optimized_settings, n9_trial_summary

SBT_LIQUIDS = [
    {"key": "water", "folder": "water_SBT", "regime": "Offset-controlled"},
    {"key": "ethanol", "folder": "ethanol_SBT", "regime": "Offset-controlled"},
    {"key": "dmso", "folder": "dmso_SBT", "regime": "Offset-controlled"},
    {"key": "pva_dmso", "folder": "pva_dmso_SBT", "regime": "Flow-controlled"},
    {"key": "alginate", "folder": "alginate_SBT", "regime": "Viscosity-state"},
    {"key": "glycerol", "folder": "glycerol_SBT", "regime": "Relaxation/retention"},
]

PARAM_COLUMNS = {
    "overaspirate": "calibration_overaspirate_vol",
    "aspirate_speed": "hardware_parameters_aspirate_speed",
    "aspirate_wait": "hardware_parameters_aspirate_wait_time",
    "blowout": "hardware_parameters_blowout_vol",
    "dispense_speed": "hardware_parameters_dispense_speed",
    "pre_asp_air": "hardware_parameters_pre_asp_air_vol",
}

PARAM_BOUNDS = {
    "overaspirate": (0.0, 0.025),
    "aspirate_speed": (2.0, 30.0),
    "aspirate_wait": (0.0, 30.0),
    "blowout": (0.0, 0.5),
    "dispense_speed": (2.0, 30.0),
    "pre_asp_air": (0.0, 0.5),
}


def load_optimal_row(folder: str) -> pd.Series:
    """Selected parameter set of one campaign (``<liquid>_SBT``)."""
    return n9_optimized_settings(folder)


def load_best_trial(folder: str) -> pd.Series:
    df = n9_trial_summary(folder)
    return df.loc[df["deviation_pct"].idxmin()]


def build_performance_table() -> pd.DataFrame:
    rows = []
    for liq in SBT_LIQUIDS:
        best = load_best_trial(liq["folder"])
        rows.append(
            {
                "liquid_key": liq["key"],
                "liquid": liq["key"],
                "regime": liq["regime"],
                "best_apd_pct": best["deviation_pct"],
                "best_cv_pct": best["precision_cv_pct"],
                "best_duration_s": best["duration_mean_s"],
                "trial_id": best["trial_id"],
            }
        )
    return pd.DataFrame(rows)


def build_normalized_optimal_params() -> pd.DataFrame:
    rows = []
    for liq in SBT_LIQUIDS:
        opt = load_optimal_row(liq["folder"])
        for param, col in PARAM_COLUMNS.items():
            lo, hi = PARAM_BOUNDS[param]
            raw = float(opt[col])
            norm = (raw - lo) / (hi - lo) if hi > lo else 0.0
            rows.append(
                {
                    "liquid_key": liq["key"],
                    "parameter": param,
                    "raw_value": raw,
                    "normalized": min(max(norm, 0.0), 1.0),
                }
            )
    return pd.DataFrame(rows)
