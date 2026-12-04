"""
Section 7 figure — Best APD by liquid and condition (Panel A)

S vs SB vs SBT grouped soft bars with replicate points, SD error bars,
and ±3% tolerance band. Liquids are ordered by viscosity and include ethanol.

Caption:
Best APD for six liquids transferred at 50 µL on N9 using Sobol screening (S),
Sobol search followed by Bayesian optimization (SB), and the tool-augmented
workflow (SBT). Bars show the mean absolute percentage deviation of the best
trial; points are the individual replicate transfers of that trial. Error bars,
SD (n = 3). Liquids are ordered by viscosity. The dashed line indicates the
3% APD criterion.

Data: data/n9/measurements (N9, 50 µL)
Glycerol uses the June campaigns with a 5 s post-retract wait.
Run: python generate_figure.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

FIGURE_ROOT = Path(__file__).resolve().parent
SHARED_ROOT = FIGURE_ROOT.parents[2] / "shared"
DATA_DIR = FIGURE_ROOT / "data"
OUTPUT_DIR = FIGURE_ROOT / "output"
FIGURE_NAME = "best_apd_by_condition"

CM_TO_IN = 1.0 / 2.54
FIG_W_CM = 16.0
FIG_H_CM = 6.5
FIGSIZE = (FIG_W_CM * CM_TO_IN, FIG_H_CM * CM_TO_IN)
DPI = 300

KEEP_OUTPUTS = {f"{FIGURE_NAME}.png", f"{FIGURE_NAME}.tiff"}
TOLERANCE_PCT = 3.0
BAR_FACE_ALPHA = 0.32
BAR_EDGE_LW = 1.0
BAR_WIDTH = 0.24
COND_COLORS = {"S": "gray", "SB": "blue", "SBT": "orange"}
COND_ORDER = ["S", "SB", "SBT"]

sys.path.insert(0, str(SHARED_ROOT))
from data_tables import n9_measurements  # noqa: E402

from algorithm_comparison import (  # noqa: E402
    CALIBRATION_LIQUIDS,
    build_best_apd_table,
    build_comparison_statistics,
    build_trials_to_tolerance_table,
)
from figure_style import LIQUID_LABELS, OI, add_sbt_condition_legend, save_data, setup_style  # noqa: E402


def _cleanup_output() -> None:
    for path in OUTPUT_DIR.iterdir():
        if path.is_file() and path.name not in KEEP_OUTPUTS:
            path.unlink()


def save_fixed_size(fig: plt.Figure) -> None:
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    fig.set_size_inches(FIGSIZE)
    for ext in ("png", "tiff"):
        path = OUTPUT_DIR / f"{FIGURE_NAME}.{ext}"
        fig.savefig(path, dpi=DPI, format=ext, bbox_inches=None, pad_inches=0)
        print(f"  saved output/{path.name}")
    print(f"  canvas: {FIG_W_CM:g} x {FIG_H_CM:g} cm")
    plt.close(fig)


def figure_liquids() -> list[dict]:
    """Shared calibration liquids plus ethanol, ordered by viscosity."""
    liquids = [dict(liq) for liq in CALIBRATION_LIQUIDS]
    for liquid in liquids:
        if liquid["key"] == "glycerol":
            liquid.pop("source_prefix", None)
    if any(liq["key"] == "ethanol" for liq in liquids):
        return liquids
    ethanol = {"key": "ethanol", "folder_prefix": "ethanol"}
    insert_at = next(i for i, liq in enumerate(liquids) if liq["key"] == "dmso")
    liquids.insert(insert_at, ethanol)
    return liquids


def attach_replicate_spread(best: pd.DataFrame, measurements: pd.DataFrame) -> pd.DataFrame:
    spread = (
        measurements.groupby(["liquid_key", "condition"], sort=False)["apd_pct"]
        .agg(n_replicates="size", apd_sd_pct="std")
        .reset_index()
    )
    out = best.merge(spread, on=["liquid_key", "condition"], how="left")
    out["apd_sd_pct"] = out["apd_sd_pct"].fillna(0.0)
    return out


def load_best_trial_replicates(best: pd.DataFrame) -> pd.DataFrame:
    raw = n9_measurements()
    raw["apd_pct"] = raw["deviation_individual_pct"].abs()
    rows = []
    for _, row in best.iterrows():
        folder = row["source_folder"]
        trial_id = row["trial_id"]
        reps = raw[(raw["campaign"] == folder) & (raw["trial_id"] == trial_id)]
        for _, r in reps.iterrows():
            rows.append(
                {
                    "liquid_key": row["liquid_key"],
                    "condition": row["condition"],
                    "source_folder": folder,
                    "trial_id": trial_id,
                    "apd_pct": float(r["apd_pct"]),
                    "volume_measured_ul": float(r["volume_measured_ul"]),
                    "duration_s": float(r["duration_s"]),
                }
            )
    return pd.DataFrame(rows)


PANEL_METRICS = {
    "apd": {"mean_col": "best_apd_pct", "rep_col": "apd_pct", "ylabel": "Best APD (%)"},
    "time": {"mean_col": "best_duration_s", "rep_col": "duration_s", "ylabel": "Cycle time (s)"},
}


def draw_panel(
    ax: plt.Axes,
    best: pd.DataFrame,
    measurements: pd.DataFrame,
    liquids_spec: list[dict],
    metric: str = "apd",
    show_legend: bool = True,
) -> None:
    """Grouped S / SB / SBT bars for one metric of the best trial of each campaign.

    ``metric="apd"`` draws the accuracy panel; ``metric="time"`` draws the cycle time
    of the same trials. Also used by the combined Figure 6 script.
    """
    spec = PANEL_METRICS[metric]

    liquids = [liq["key"] for liq in liquids_spec]
    x = np.arange(len(liquids))
    offsets = {cond: (i - 1) * BAR_WIDTH for i, cond in enumerate(COND_ORDER)}

    if metric == "apd":
        ax.axhline(TOLERANCE_PCT, color=OI["bluish_green"], linewidth=0.85, linestyle="--", alpha=0.85, zorder=1)
        ax.text(
            len(liquids) - 0.35,
            TOLERANCE_PCT * 0.88,
            "±3%",
            ha="right",
            va="top",
            fontsize=7.0,
            color=OI["black"],
        )

    bar_x: dict[tuple[str, str], float] = {}
    means: dict[tuple[str, str], float] = {}

    for cond in COND_ORDER:
        color = OI[COND_COLORS[cond]]
        xpos = [x[li] + offsets[cond] for li in range(len(liquids))]
        heights = []
        for li, key in enumerate(liquids):
            mean = float(
                best[(best["liquid_key"] == key) & (best["condition"] == cond)].iloc[0][spec["mean_col"]]
            )
            heights.append(mean)
            bar_x[(key, cond)] = x[li] + offsets[cond]
            means[(key, cond)] = mean

        ax.bar(
            xpos,
            heights,
            width=BAR_WIDTH * 0.90,
            color=color,
            alpha=BAR_FACE_ALPHA,
            edgecolor=color,
            linewidth=BAR_EDGE_LW,
            label=cond,
            zorder=3,
        )

        for key in liquids:
            xi = bar_x[(key, cond)]
            mean = means[(key, cond)]
            vals = measurements.loc[
                (measurements["liquid_key"] == key) & (measurements["condition"] == cond),
                spec["rep_col"],
            ].to_numpy(dtype=float)
            if len(vals):
                sd = float(np.std(vals, ddof=1)) if len(vals) > 1 else 0.0
                ax.errorbar(
                    xi,
                    mean,
                    yerr=sd,
                    fmt="none",
                    ecolor=color,
                    elinewidth=0.8,
                    capsize=2.0,
                    capthick=0.7,
                    zorder=4,
                )
                jitter = np.zeros(len(vals)) if len(vals) == 1 else np.linspace(-0.05, 0.05, len(vals))
                ax.scatter(
                    np.full(len(vals), xi) + jitter,
                    vals,
                    s=16,
                    color=color,
                    edgecolors=OI["black"],
                    linewidths=0.4,
                    zorder=5,
                    alpha=0.95,
                )

    ax.set_xticks(x)
    ax.set_xticklabels([LIQUID_LABELS[k] for k in liquids], fontsize=7.0, color=OI["black"])
    ax.set_ylabel(spec["ylabel"], fontsize=7.0)
    if metric == "apd":
        spread_top = float((best["best_apd_pct"] + best["apd_sd_pct"]).max())
        data_top = max(float(measurements["apd_pct"].max()), spread_top)
        ax.set_ylim(0, max(6.5, data_top * 1.18))
    else:
        ax.set_ylim(0, float(measurements[spec["rep_col"]].max()) * 1.15)
    ax.tick_params(axis="y", labelsize=6.5)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    if show_legend:
        add_sbt_condition_legend(ax, ncol=1, loc="upper right")


def generate() -> None:
    setup_style()
    plt.rcParams["savefig.bbox"] = None
    plt.rcParams["hatch.linewidth"] = 0.85
    print("Section 7 — Best APD by condition (Panel A)")

    liquids_spec = figure_liquids()
    best = build_best_apd_table(liquids_spec)
    trials_to_tol = build_trials_to_tolerance_table(liquids_spec)
    liq_stats, pooled = build_comparison_statistics(best, trials_to_tol, liquids_spec)
    measurements = load_best_trial_replicates(best)
    best = attach_replicate_spread(best, measurements)

    save_data(
        {
            "best_apd": best,
            "measurements": measurements,
            "trials_to_tolerance": trials_to_tol,
            "liquid_statistics": liq_stats,
            "pooled_statistics": pooled,
        },
        DATA_DIR,
        FIGURE_NAME,
    )

    fig, ax = plt.subplots(figsize=FIGSIZE, dpi=DPI)
    fig.subplots_adjust(top=0.92, bottom=0.18, left=0.09, right=0.98)

    draw_panel(ax, best, measurements, liquids_spec, metric="apd")

    n_liq = int(pooled.loc[pooled["metric"] == "n_liquids", "value"].iloc[0])
    wt_s = int(pooled.loc[pooled["metric"] == "liquids_within_tol_S", "value"].iloc[0])
    wt_sb = int(pooled.loc[pooled["metric"] == "liquids_within_tol_SB", "value"].iloc[0])
    wt_sbt = int(pooled.loc[pooled["metric"] == "liquids_within_tol_SBT", "value"].iloc[0])
    sbt_wins = int(pooled.loc[pooled["metric"] == "liquids_best_apd_SBT_wins", "value"].iloc[0])
    print(
        f"  SBT lowest APD on {sbt_wins}/{n_liq} liquids · "
        f"dual-target: S {wt_s}/{n_liq}, SB {wt_sb}/{n_liq}, SBT {wt_sbt}/{n_liq}"
    )

    save_fixed_size(fig)
    _cleanup_output()
    print("Done.")


if __name__ == "__main__":
    generate()
