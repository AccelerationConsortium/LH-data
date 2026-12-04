"""Trial-level evaluations of the N9 glycerol campaigns."""

from __future__ import annotations

import pandas as pd

from data_tables import n9_measurements

VOLUME_UL = 50.0
TOLERANCE_APD_PCT = 3.0
TOLERANCE_CV_PCT = 3.0


def load_campaign_evaluations(campaign: str = "five_second_wait") -> pd.DataFrame:
    """Keep each evaluation at the time its own transfers were completed.

    Repeated settings remain separate events so later measurements cannot alter
    an earlier point on the convergence curve.
    """
    raw = n9_measurements()
    rows = []
    for condition in ("S", "SB", "SBT"):
        folder = f"glycerol_{condition}"
        measurements = raw[
            (raw["liquid"].str.lower() == "glycerol")
            & (raw["volume_target_ul"] == VOLUME_UL)
            & (raw["campaign"] == folder)
        ].copy()
        measurements["trial_num"] = (
            measurements["trial_id"].str.removeprefix("trial_").astype(int)
        )
        for trial_num, group in measurements.groupby("trial_num", sort=True):
            volumes = group["volume_measured_ul"]
            mean_volume = float(volumes.mean())
            cv = float("nan")
            if len(group) >= 2 and mean_volume > 0:
                cv = float(volumes.std(ddof=1) / mean_volume * 100.0)
            apd = float(((volumes - VOLUME_UL).abs() / VOLUME_UL * 100.0).mean())
            rows.append(
                {
                    "campaign": campaign,
                    "condition": condition,
                    "source_folder": folder,
                    "trial_id": f"trial_{trial_num}",
                    "trial_num": int(trial_num),
                    "strategy": str(group["strategy"].iloc[0]),
                    "measurement_count": int(len(group)),
                    "volume_mean_ul": mean_volume,
                    "apd_pct": apd,
                    "signed_error_pct": (mean_volume - VOLUME_UL) / VOLUME_UL * 100.0,
                    "cv_pct": cv,
                    "cycle_time_s": float(group["duration_s"].mean()),
                    "within_tolerance": apd <= TOLERANCE_APD_PCT and cv <= TOLERANCE_CV_PCT,
                    "start_time": group["metadata_start_time"].min(),
                    "end_time": group["metadata_end_time"].max(),
                }
            )

    evaluations = pd.DataFrame(rows)
    groups = evaluations.groupby("condition", sort=False)
    evaluations["cumulative_measurements"] = groups["measurement_count"].cumsum()
    evaluations["best_apd_pct"] = groups["apd_pct"].cummin()
    evaluations["completed_within_96_transfers"] = evaluations["cumulative_measurements"] <= 96
    return evaluations
