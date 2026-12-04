"""Load S / SB / SBT trial results across calibration liquids from the N9 measurements."""

from __future__ import annotations

import numpy as np
import pandas as pd

from data_tables import n9_measurements


CALIBRATION_LIQUIDS = [
    {"key": "water", "folder_prefix": "water"},
    {"key": "dmso", "folder_prefix": "dmso"},
    {"key": "pva_dmso", "folder_prefix": "pva_dmso"},
    {"key": "alginate", "folder_prefix": "alginate"},
    {"key": "glycerol", "folder_prefix": "glycerol"},
]

CONDITIONS = ["S", "SB", "SBT"]
TOLERANCE_APD_PCT = 3.0
TOLERANCE_CV_PCT = 3.0
VOLUME_UL = 50.0


def source_folder(liquid: dict, condition: str) -> str:
    prefix = liquid.get("source_prefix", "")
    return f"{prefix}{liquid['folder_prefix']}_{condition}"


def _trial_cv(volumes_ul: np.ndarray) -> float:
    if len(volumes_ul) <= 1:
        return 0.0
    mean_vol = float(np.mean(volumes_ul))
    if mean_vol == 0:
        return 0.0
    return float(np.std(volumes_ul, ddof=1) / mean_vol * 100.0)



def load_condition_trials(liquid: dict, condition: str) -> pd.DataFrame:
    folder = source_folder(liquid, condition)
    raw = n9_measurements()
    sub = raw[
        (raw["campaign"] == folder)
        & (raw["volume_target_ul"] == VOLUME_UL)
    ].copy()
    if sub.empty:
        sub = raw[raw["campaign"] == folder].copy()
    if sub.empty:
        raise FileNotFoundError(f"No measurements for {folder} @ {VOLUME_UL} µL")

    sub["apd_pct"] = sub["deviation_individual_pct"].abs()
    rows = []
    for trial_id, group in sub.groupby("trial_id", sort=False):
        trial_num = int(str(trial_id).replace("trial_", ""))
        apd_pct = float(group["apd_pct"].mean())
        cv_pct = _trial_cv(group["volume_measured_ul"].to_numpy())
        rows.append(
            {
                "liquid_key": liquid["key"],
                "condition": condition,
                "source_folder": folder,
                "trial_id": trial_id,
                "trial_num": trial_num,
                "strategy": group["strategy"].iloc[0],
                "deviation_pct": apd_pct,
                "apd_pct": apd_pct,
                "precision_cv_pct": cv_pct,
                "cv_pct": cv_pct,
                "duration_mean_s": float(group["duration_s"].mean()),
                "meets_accuracy_threshold": apd_pct <= TOLERANCE_APD_PCT,
                "meets_precision_threshold": cv_pct <= TOLERANCE_CV_PCT,
            }
        )

    df = pd.DataFrame(rows).sort_values("trial_num").reset_index(drop=True)
    df["within_tolerance"] = df["meets_accuracy_threshold"] & df["meets_precision_threshold"]
    df["best_apd_pct"] = df["apd_pct"].cummin()
    return df


def build_best_apd_table(liquids: list[dict] | None = None) -> pd.DataFrame:
    rows = []
    for liq in CALIBRATION_LIQUIDS if liquids is None else liquids:
        for condition in CONDITIONS:
            try:
                df = load_condition_trials(liq, condition)
            except FileNotFoundError:
                continue
            best_idx = df["apd_pct"].idxmin()
            best = df.loc[best_idx]
            rows.append(
                {
                    "liquid_key": liq["key"],
                    "condition": condition,
                    "source_folder": source_folder(liq, condition),
                    "best_apd_pct": best["apd_pct"],
                    "best_cv_pct": best["cv_pct"],
                    "best_duration_s": best["duration_mean_s"],
                    "trial_id": best["trial_id"],
                    "within_tolerance": bool(best["within_tolerance"]),
                    "n_trials": len(df),
                }
            )
    return pd.DataFrame(rows)


def build_best_so_far_table() -> pd.DataFrame:
    frames = []
    for liq in CALIBRATION_LIQUIDS:
        for condition in CONDITIONS:
            try:
                df = load_condition_trials(liq, condition)
            except FileNotFoundError:
                continue
            frames.append(
                df[
                    [
                        "liquid_key",
                        "condition",
                        "source_folder",
                        "trial_id",
                        "trial_num",
                        "deviation_pct",
                        "apd_pct",
                        "best_apd_pct",
                        "precision_cv_pct",
                        "cv_pct",
                        "duration_mean_s",
                        "within_tolerance",
                    ]
                ]
            )
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


def _first_trial_to_dual(df: pd.DataFrame) -> int | None:
    hits = df[df["within_tolerance"]]
    if hits.empty:
        return None
    return int(hits.iloc[0]["trial_num"])


def _first_trial_best_apd_leq(df: pd.DataFrame, threshold: float) -> int | None:
    for _, row in df.iterrows():
        if row["best_apd_pct"] <= threshold:
            return int(row["trial_num"])
    return None


def build_trials_to_tolerance_table(liquids: list[dict] | None = None) -> pd.DataFrame:
    rows = []
    for liq in CALIBRATION_LIQUIDS if liquids is None else liquids:
        for condition in CONDITIONS:
            try:
                df = load_condition_trials(liq, condition)
            except FileNotFoundError:
                continue
            rows.append(
                {
                    "liquid_key": liq["key"],
                    "condition": condition,
                    "n_trials": len(df),
                    "first_dual_tolerance_trial": _first_trial_to_dual(df),
                    "first_apd_tolerance_trial": _first_trial_best_apd_leq(df, TOLERANCE_APD_PCT),
                    "reached_dual_tolerance": _first_trial_to_dual(df) is not None,
                    "reached_apd_tolerance": _first_trial_best_apd_leq(df, TOLERANCE_APD_PCT) is not None,
                }
            )
    return pd.DataFrame(rows)


def build_comparison_statistics(
    best: pd.DataFrame,
    trials_to_tol: pd.DataFrame,
    liquids: list[dict] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Per-liquid method comparison and pooled counts."""
    rows = []
    for liq in CALIBRATION_LIQUIDS if liquids is None else liquids:
        key = liq["key"]
        sub = best[best["liquid_key"] == key].set_index("condition")
        s_apd = float(sub.loc["S", "best_apd_pct"]) if "S" in sub.index else np.nan
        sb_apd = float(sub.loc["SB", "best_apd_pct"]) if "SB" in sub.index else np.nan
        sbt_apd = float(sub.loc["SBT", "best_apd_pct"]) if "SBT" in sub.index else np.nan

        tsub = trials_to_tol[trials_to_tol["liquid_key"] == key].set_index("condition")

        rows.append(
            {
                "liquid_key": key,
                "best_apd_S": s_apd,
                "best_apd_SB": sb_apd,
                "best_apd_SBT": sbt_apd,
                "sbt_vs_s_fold": s_apd / sbt_apd if s_apd > 0 and sbt_apd > 0 else np.nan,
                "within_tol_S": bool(sub.loc["S", "within_tolerance"]) if "S" in sub.index else False,
                "within_tol_SB": bool(sub.loc["SB", "within_tolerance"]) if "SB" in sub.index else False,
                "within_tol_SBT": bool(sub.loc["SBT", "within_tolerance"]) if "SBT" in sub.index else False,
                "first_dual_tol_S": (
                    int(tsub.loc["S", "first_dual_tolerance_trial"])
                    if "S" in tsub.index and pd.notna(tsub.loc["S", "first_dual_tolerance_trial"])
                    else None
                ),
                "first_dual_tol_SB": (
                    int(tsub.loc["SB", "first_dual_tolerance_trial"])
                    if "SB" in tsub.index and pd.notna(tsub.loc["SB", "first_dual_tolerance_trial"])
                    else None
                ),
                "first_dual_tol_SBT": (
                    int(tsub.loc["SBT", "first_dual_tolerance_trial"])
                    if "SBT" in tsub.index and pd.notna(tsub.loc["S", "first_dual_tolerance_trial"])
                    else None
                ),
                "best_method": min(
                    [(s_apd, "S"), (sb_apd, "SB"), (sbt_apd, "SBT")],
                    key=lambda x: x[0],
                )[1],
            }
        )

    summary = pd.DataFrame(rows)
    pooled = pd.DataFrame(
        [
            {"metric": "liquids_best_apd_SBT_wins", "value": int((summary["best_method"] == "SBT").sum())},
            {"metric": "liquids_within_tol_S", "value": int(summary["within_tol_S"].sum())},
            {"metric": "liquids_within_tol_SB", "value": int(summary["within_tol_SB"].sum())},
            {"metric": "liquids_within_tol_SBT", "value": int(summary["within_tol_SBT"].sum())},
            {"metric": "n_liquids", "value": len(summary)},
        ]
    )
    return summary, pooled
