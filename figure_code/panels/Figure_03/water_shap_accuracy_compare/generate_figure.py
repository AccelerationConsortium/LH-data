"""
Section 4 figure — Water accuracy SHAP comparison (N9 vs Hamilton)

Side-by-side Accuracy beeswarms for water on North Robotics N9 (50 µL)
and Hamilton STARlet (100 µL). RandomForest + SHAP on *raw measurements*
(each replicate), not trial_results summaries — same style of input used for
Hamilton product campaigns (ethanol / glycerol).

Data:
  N9: data/n9/measurements/water__{sobol_screening,sobol_bayesian,tool_augmented_bayesian}.csv
  Hamilton:
    - data/starlet/measurements/undated_water_sobol_screening.csv
      (multi-parameter screening; all LH params vary)
    - data/starlet/measurements/2026_06_02_water_calibration_70_100ul.csv
      (100 µL BO rows)

Run: python generate_figure.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import shap
from matplotlib.cm import ScalarMappable
from matplotlib.colors import LinearSegmentedColormap, Normalize
from sklearn.ensemble import RandomForestRegressor

FIGURE_ROOT = Path(__file__).resolve().parent
CODE_ROOT = FIGURE_ROOT.parents[2]
SHARED_ROOT = CODE_ROOT / "shared"
DATA_DIR = FIGURE_ROOT / "data"
OUTPUT_DIR = FIGURE_ROOT / "output"
FIGURE_NAME = "water_shap_accuracy_compare"

N9_CAMPAIGNS = ["water_S", "water_SB", "water_SBT"]
HAMILTON_SCREENING = "undated_water_sobol_screening.csv"
HAMILTON_CAL = "2026_06_02_water_calibration_70_100ul.csv"

CM_TO_IN = 1.0 / 2.54
PAGE_W_CM = 16.0
FIG_W_CM = PAGE_W_CM * (2.0 / 3.0)  # match existing SHAP panel width
FIG_H_CM = 5.0
FIGSIZE = (FIG_W_CM * CM_TO_IN, FIG_H_CM * CM_TO_IN)
DPI = 300

sys.path.insert(0, str(SHARED_ROOT))
from data_tables import n9_campaign_measurements, starlet_measurements  # noqa: E402

from figure_style import OI, save_data, setup_style  # noqa: E402

# Okabe–Ito Low → High colormap (matches the other panels).
FEATURE_CMAP = LinearSegmentedColormap.from_list(
    "oi_feature",
    [OI["sky_blue"], "#F7F7F7", OI["vermillion"]],
)

N9_PARAMS = [
    "calibration_overaspirate_vol",
    "hardware_parameters_dispense_speed",
    "hardware_parameters_pre_asp_air_vol",
    "hardware_parameters_aspirate_speed",
    "hardware_parameters_aspirate_wait_time",
    "hardware_parameters_blowout_vol",
]

N9_LABELS = {
    "calibration_overaspirate_vol": "Overaspirate",
    "hardware_parameters_dispense_speed": "Dispense speed",
    "hardware_parameters_pre_asp_air_vol": "Pre-asp air",
    "hardware_parameters_aspirate_speed": "Aspirate speed",
    "hardware_parameters_aspirate_wait_time": "Aspirate wait",
    "hardware_parameters_blowout_vol": "Blowout vol",
}

HAMILTON_PARAMS = [
    "calibration_overaspirate_vol",
    "hardware_parameters_flow_rate_aspirate",
    "hardware_parameters_flow_rate_dispense",
    "hardware_parameters_swap_speed",
    "hardware_parameters_settling_time_aspirate",
    "hardware_parameters_settling_time_dispense",
    "hardware_parameters_blow_out_air_volume",
    "hardware_parameters_transport_air_volume",
]

HAMILTON_LABELS = {
    "calibration_overaspirate_vol": "Overaspirate",
    "hardware_parameters_flow_rate_aspirate": "Aspirate flow",
    "hardware_parameters_flow_rate_dispense": "Dispense flow",
    "hardware_parameters_swap_speed": "Swap speed",
    "hardware_parameters_settling_time_aspirate": "Settle aspirate",
    "hardware_parameters_settling_time_dispense": "Settle dispense",
    "hardware_parameters_blow_out_air_volume": "Blowout air",
    "hardware_parameters_transport_air_volume": "Transport air",
}

def load_n9() -> pd.DataFrame:
    """All N9 water campaign raw replicates (S / SB / SBT), not trial summaries."""
    frames: list[pd.DataFrame] = []
    for folder in N9_CAMPAIGNS:
        raw = n9_campaign_measurements(folder)
        out = raw[N9_PARAMS + ["deviation_individual_pct", "trial_id"]].copy()
        out["apd_pct"] = out["deviation_individual_pct"].abs()
        out["source"] = folder
        out["campaign_trial"] = folder + "::" + out["trial_id"].astype(str)
        frames.append(out)
    pooled = pd.concat(frames, ignore_index=True)
    print(
        f"  N9 raw: {len(pooled)} measurements across "
        f"{pooled['campaign_trial'].nunique()} trials "
        f"({', '.join(N9_CAMPAIGNS)})"
    )
    return pooled


def _hamilton_from_screening(name: str) -> pd.DataFrame:
    raw = starlet_measurements(name)
    renamed = raw
    missing = [c for c in HAMILTON_PARAMS if c not in renamed.columns]
    if missing:
        raise KeyError(f"Missing Hamilton screening columns: {missing}")
    out = renamed[HAMILTON_PARAMS + ["deviation_individual_pct", "trial_id"]].copy()
    out["apd_pct"] = out["deviation_individual_pct"].abs()
    out["source"] = "water_S_screening"
    out["campaign_trial"] = "screening::" + out["trial_id"].astype(str)
    return out


def _hamilton_from_calibration(name: str) -> pd.DataFrame:
    raw = starlet_measurements(name)
    h100 = raw[raw["volume_target_ul"] == 100.0].copy()
    param_cols = [c for c in HAMILTON_PARAMS if c in h100.columns]
    out = h100[param_cols + ["deviation_individual_pct", "trial_id"]].copy()
    for c in HAMILTON_PARAMS:
        if c not in out.columns:
            out[c] = np.nan
    out["apd_pct"] = out["deviation_individual_pct"].abs()
    out["source"] = "calibration_100ul"
    out["campaign_trial"] = "calibration::" + out["trial_id"].astype(str)
    return out[HAMILTON_PARAMS + ["apd_pct", "trial_id", "source", "campaign_trial"]]


def load_hamilton() -> pd.DataFrame:
    """Hamilton water raw measurements: multi-param screening + 100 µL calibration."""
    frames = [
        _hamilton_from_screening(HAMILTON_SCREENING),
        _hamilton_from_calibration(HAMILTON_CAL),
    ]
    pooled = pd.concat(frames, ignore_index=True)
    print(
        f"  Hamilton raw: {len(pooled)} measurements across "
        f"{pooled['campaign_trial'].nunique()} trials "
        f"(screening={frames[0]['campaign_trial'].nunique()}, "
        f"calibration_100uL={frames[1]['campaign_trial'].nunique()})"
    )
    n_var = {c: int(pooled[c].nunique(dropna=True)) for c in HAMILTON_PARAMS}
    print(f"  Hamilton param nunique: {n_var}")
    return pooled


def compute_shap(df: pd.DataFrame, param_cols: list[str]) -> tuple[np.ndarray, pd.DataFrame]:
    X = df[param_cols].copy()
    # Drop constant / all-NaN columns so RF/SHAP stay numerically stable; reinsert zeros later.
    varying = [
        c for c in param_cols
        if X[c].nunique(dropna=True) > 1 and X[c].notna().any()
    ]
    y = df["apd_pct"].to_numpy(dtype=float)
    model = RandomForestRegressor(n_estimators=500, random_state=0, n_jobs=-1)
    if not varying:
        return np.zeros((len(df), len(param_cols))), X
    X_fit = X[varying].copy()
    # Median-impute any residual NaNs (should be rare after column filter).
    for c in varying:
        if X_fit[c].isna().any():
            X_fit[c] = X_fit[c].fillna(X_fit[c].median())
    model.fit(X_fit, y)
    masker = shap.maskers.Independent(X_fit, max_samples=len(X_fit))
    explanation = shap.Explainer(model.predict, masker)(X_fit)
    sv_var = np.asarray(explanation.values)
    sv = np.zeros((len(df), len(param_cols)), dtype=float)
    for j, col in enumerate(varying):
        sv[:, param_cols.index(col)] = sv_var[:, j]
    print(f"  SHAP fit on {len(df)} rows, {len(varying)}/{len(param_cols)} varying params")
    return sv, X


def beeswarm_panel(
    ax: plt.Axes,
    shap_values: np.ndarray,
    X: pd.DataFrame,
    labels: dict[str, str],
    title: str,
    *,
    label_fontsize: float = 5.5,
    xlabel_x: float = 0.5,
) -> None:
    cmap = FEATURE_CMAP
    params = list(X.columns)
    mean_abs = np.abs(shap_values).mean(axis=0)
    order = np.argsort(mean_abs)  # ascending → top = most important
    rng = np.random.default_rng(0)

    for row_i, feat_i in enumerate(order):
        vals = shap_values[:, feat_i]
        feat = X.iloc[:, feat_i].to_numpy(dtype=float)
        if np.nanmax(feat) == np.nanmin(feat):
            colors = np.full((len(feat), 4), cmap(0.5))
        else:
            ranks = pd.Series(feat).rank(method="average").to_numpy()
            colors = cmap((ranks - ranks.min()) / max(ranks.max() - ranks.min(), 1.0))

        y_base = float(row_i)
        n_bins = max(8, int(np.sqrt(len(vals))))
        edges = np.linspace(vals.min(), vals.max(), n_bins + 1) if vals.max() > vals.min() else np.array([vals.min() - 1e-6, vals.max() + 1e-6])
        y = np.full_like(vals, y_base, dtype=float)
        for b in range(len(edges) - 1):
            hi = edges[b + 1] if b == len(edges) - 2 else edges[b + 1]
            mask = (vals >= edges[b]) & (vals <= hi if b == len(edges) - 2 else vals < hi)
            idx = np.where(mask)[0]
            if len(idx) <= 1:
                continue
            spread = 0.28 * min(1.0, (len(idx) - 1) / 8.0)
            y[idx] = y_base + rng.uniform(-spread, spread, size=len(idx))

        ax.scatter(
            vals, y,
            c=colors, s=10, alpha=0.85,
            edgecolors="none", zorder=3, rasterized=True,
        )
        ax.axhline(y_base, color=OI["light_gray"], lw=0.4, ls=":", zorder=1)

    ax.axvline(0.0, color=OI["gray"], lw=0.6, zorder=2)
    ax.set_yticks(np.arange(len(order)))
    ax.set_yticklabels([])
    ax.tick_params(axis="y", length=0, pad=0)
    for row_i, feat_i in enumerate(order):
        ax.text(
            -0.02, row_i, labels[params[feat_i]],
            transform=ax.get_yaxis_transform(),
            ha="right", va="center", fontsize=label_fontsize, clip_on=False,
        )
    ax.set_xlabel("SHAP value", fontsize=6.5)
    ax.xaxis.set_label_coords(xlabel_x, -0.12)
    ax.tick_params(axis="x", labelsize=6.0, pad=0.8)
    ax.set_title(title, fontsize=7.0, fontweight="bold", pad=3.0)
    ax.set_ylim(-0.55, len(order) - 0.45)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)


def save_fixed_size(fig: plt.Figure) -> None:
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    fig.set_size_inches(FIGSIZE)
    for ext in ("png", "tiff"):
        path = OUTPUT_DIR / f"{FIGURE_NAME}.{ext}"
        fig.savefig(path, dpi=DPI, format=ext, bbox_inches=None, pad_inches=0)
        print(f"  saved output/{path.name}")
    print(f"  canvas: {FIG_W_CM:g} x {FIG_H_CM:g} cm")
    plt.close(fig)


def generate() -> None:
    print("Section 4 — Water accuracy SHAP (N9 vs Hamilton)")

    n9 = load_n9()
    ham = load_hamilton()
    n9_sv, n9_X = compute_shap(n9, N9_PARAMS)
    ham_sv, ham_X = compute_shap(ham, [c for c in HAMILTON_PARAMS if c in ham.columns])

    summary_rows = []
    for device, params, labels, sv, X, src in (
        ("N9", N9_PARAMS, N9_LABELS, n9_sv, n9_X, n9),
        ("Hamilton", list(ham_X.columns), HAMILTON_LABELS, ham_sv, ham_X, ham),
    ):
        mean_abs = np.abs(sv).mean(axis=0)
        for i, param in enumerate(params):
            summary_rows.append(
                {
                    "device": device,
                    "parameter": param,
                    "label": labels[param],
                    "mean_abs_shap": float(mean_abs[i]),
                    "n_measurements": int(len(src)),
                    "n_trials": int(src["campaign_trial"].nunique()),
                    "param_nunique": int(X[param].nunique(dropna=True)),
                }
            )
    save_data(pd.DataFrame(summary_rows), DATA_DIR, FIGURE_NAME)

    setup_style()
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["savefig.bbox"] = None

    fig = plt.figure(figsize=FIGSIZE, dpi=DPI)
    # Extra wspace so the shared Feature-value colorbar sits cleanly between panels.
    gs = fig.add_gridspec(
        1, 2,
        width_ratios=[1.0, 1.0],
        left=0.18, right=0.98, top=0.90, bottom=0.24,
        wspace=0.70,
    )
    ax_n9 = fig.add_subplot(gs[0, 0])
    ax_ham = fig.add_subplot(gs[0, 1])

    beeswarm_panel(
        ax_n9, n9_sv, n9_X, N9_LABELS,
        "SHAP analysis (N9, 50 µL)",
        xlabel_x=0.32,
    )
    beeswarm_panel(
        ax_ham, ham_sv, ham_X, HAMILTON_LABELS,
        "SHAP analysis (STARlet, 100 µL)",
        xlabel_x=0.68,
    )
    ax_ham.title.set_x(0.42)

    cbar_w = 0.20
    cbar_x = 0.575 - cbar_w / 2
    cax = fig.add_axes([cbar_x, 0.065, cbar_w, 0.028])
    sm = ScalarMappable(norm=Normalize(0, 1), cmap=FEATURE_CMAP)
    sm.set_array([])
    cbar = fig.colorbar(sm, cax=cax, orientation="horizontal")
    cbar.set_ticks([])
    cbar.outline.set_linewidth(0.4)
    fig.text(cbar_x - 0.014, 0.079, "Low", ha="right", va="center", fontsize=5.5)
    fig.text(cbar_x + cbar_w + 0.014, 0.079, "High", ha="left", va="center", fontsize=5.5)
    fig.text(0.575, 0.022, "Feature value", ha="center", va="center", fontsize=6.0)

    save_fixed_size(fig)
    print("Done.")
    print(pd.DataFrame(summary_rows).to_string(index=False, float_format=lambda v: f"{v:.3g}"))


if __name__ == "__main__":
    generate()
