"""
Section 4 figure — Water optimization trajectory (Panel B)

N9 @ 50 µL: every replicate measurement of every water_SBT trial, with the
best-so-far curve (running minimum of the per-trial mean APD) drawn on top.
Trials are kept separate, so verification re-runs of an earlier parameter set
appear as their own trial rather than being pooled into it.
Sized to 1/3 page width (≈5.33 cm) to sit right of the SHAP beeswarm (2/3).

Data: data/n9/measurements
Run: python generate_figure.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.ticker import NullLocator

FIGURE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = FIGURE_ROOT.parents[3]
SHARED_ROOT = FIGURE_ROOT.parents[2] / "shared"
DATA_DIR = FIGURE_ROOT / "data"
OUTPUT_DIR = FIGURE_ROOT / "output"
FIGURE_NAME = "water_best_so_far"

TOLERANCE_PCT = 3.0
VOLUME_UL = 50.0
SOURCE_FOLDER = "water_SBT"

# Half-width of the tick marking each trial's mean APD, in trial units.
MEAN_TICK_HALFWIDTH = 0.32

CM_TO_IN = 1.0 / 2.54
# Full page row = 16 cm; this panel is the right 1/3 (matches SHAP left 2/3).
PAGE_W_CM = 16.0
FIG_W_CM = PAGE_W_CM * (1.0 / 3.0)  # ≈ 5.33 cm
FIG_H_CM = 5
FIGSIZE = (FIG_W_CM * CM_TO_IN, FIG_H_CM * CM_TO_IN)
DPI = 300

sys.path.insert(0, str(SHARED_ROOT))
from data_tables import N9_MEASUREMENTS, n9_measurements  # noqa: E402

from figure_style import LIQUID_COLORS, OI, save_data, setup_style  # noqa: E402

PARAM_COLS = [
    "calibration_overaspirate_vol",
    "hardware_parameters_aspirate_speed",
    "hardware_parameters_aspirate_wait_time",
    "hardware_parameters_blowout_vol",
    "hardware_parameters_dispense_speed",
    "hardware_parameters_pre_asp_air_vol",
    "hardware_parameters_asp_disp_cycles",
    "hardware_parameters_post_asp_air_vol",
    "hardware_parameters_post_retract_wait_time",
    "hardware_parameters_retract_speed",
    "hardware_parameters_dispense_wait_time",
]

DATA_SUFFIXES = ("replicates", "trials", "repeated_parameter_sets", "summary")


def _param_key(row: pd.Series) -> tuple:
    return tuple(round(float(row[c]), 6) for c in PARAM_COLS)


def _repeated_parameter_sets(sbt: pd.DataFrame) -> pd.DataFrame:
    """Trials sharing identical parameters, kept as separate points on the plot."""
    rows = []
    for _pk, group in sbt.groupby("param_key", sort=False):
        trial_nums = sorted(int(n) for n in group["trial_num"].unique())
        if len(trial_nums) < 2:
            continue
        per_trial = group.groupby("trial_num")["apd_pct"].mean()
        rows.append(
            {
                "trial_nums": ",".join(str(n) for n in trial_nums),
                "n_trials": len(trial_nums),
                "n_measurements": int(len(group)),
                "apd_mean_pct_by_trial": "; ".join(
                    f"trial {int(n)}: {per_trial.loc[n]:.3f}%" for n in trial_nums
                ),
                "pooled_apd_mean_pct": float(group["apd_pct"].mean()),
            }
        )
    return pd.DataFrame(rows)


def load_n9_trials() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, float | int | str]]:
    raw = n9_measurements()
    water = raw[
        (raw["liquid"].str.lower() == "water")
        & (raw["volume_target_ul"] == VOLUME_UL)
    ].copy()
    water["apd_pct"] = water["deviation_individual_pct"].abs()

    baseline = water[water["strategy"] == "baseline"]
    default_apd = float(baseline["apd_pct"].mean())

    sbt = water[water["campaign"] == SOURCE_FOLDER].copy()
    sbt["trial_num"] = sbt["trial_id"].str.replace("trial_", "", regex=False).astype(int)
    sbt["param_key"] = sbt.apply(_param_key, axis=1)
    sbt = sbt.sort_values("trial_num").reset_index(drop=True)

    replicates = sbt[["trial_num", "trial_id", "strategy", "apd_pct", "duration_s"]].copy()
    replicates["replicate_index"] = replicates.groupby("trial_num").cumcount() + 1
    replicates = replicates.reset_index(drop=True)

    trials = (
        sbt.groupby("trial_num")
        .agg(
            trial_id=("trial_id", "first"),
            strategy=("strategy", "first"),
            n_replicates=("apd_pct", "size"),
            apd_mean_pct=("apd_pct", "mean"),
            apd_min_pct=("apd_pct", "min"),
            apd_max_pct=("apd_pct", "max"),
            duration_mean_s=("duration_s", "mean"),
        )
        .reset_index()
        .sort_values("trial_num")
        .reset_index(drop=True)
    )
    trials["apd_sem_pct"] = trials["trial_num"].map(sbt.groupby("trial_num")["apd_pct"].sem())
    trials["best_apd_pct"] = trials["apd_mean_pct"].cummin()
    trials["within_tolerance"] = trials["best_apd_pct"] <= TOLERANCE_PCT

    repeats = _repeated_parameter_sets(sbt)

    first_tol = trials[trials["within_tolerance"]].iloc[0]
    best = trials.loc[int(trials["apd_mean_pct"].idxmin())]
    meta = {
        "factory_default_apd_pct": default_apd,
        "first_within_tolerance_trial": int(first_tol["trial_num"]),
        "first_within_tolerance_apd_pct": float(first_tol["best_apd_pct"]),
        "final_best_apd_pct": float(best["apd_mean_pct"]),
        "final_best_trial": int(best["trial_num"]),
        "n_trials": int(len(trials)),
        "n_measurements": int(len(replicates)),
        "repeated_parameter_sets": (
            "; ".join(f"trials {r.trial_nums}" for r in repeats.itertuples())
            if len(repeats)
            else "none"
        ),
    }
    return replicates, trials, repeats, meta


def _format_fold(value: float) -> str:
    if value >= 10:
        return f"{value:.0f}× lower"
    return f"{value:.1f}× lower"


def _cleanup_data() -> None:
    """Drop CSVs left behind by earlier versions of this panel."""
    if not DATA_DIR.exists():
        return
    keep = {f"{FIGURE_NAME}_{suffix}.csv" for suffix in DATA_SUFFIXES}
    for path in sorted(DATA_DIR.iterdir()):
        if path.is_file() and path.suffix == ".csv" and path.name not in keep:
            path.unlink()
            print(f"  removed data/{path.name}")


def generate() -> None:
    print("Section 4 — Water optimization trajectory (N9, 50 µL)")
    print(f"  source: {N9_MEASUREMENTS.relative_to(REPO_ROOT).as_posix()}")
    replicates, trials, repeats, meta = load_n9_trials()
    default_apd = float(meta["factory_default_apd_pct"])

    summary = pd.DataFrame(
        [
            {
                "device": "N9",
                "volume_ul": VOLUME_UL,
                "data_source": N9_MEASUREMENTS.relative_to(REPO_ROOT).as_posix(),
                **meta,
                "improvement_vs_default_fold": default_apd / float(meta["final_best_apd_pct"]),
            }
        ]
    )
    save_data(
        {
            "replicates": replicates,
            "trials": trials,
            "repeated_parameter_sets": repeats,
            "summary": summary,
        },
        DATA_DIR,
        FIGURE_NAME,
    )
    _cleanup_data()

    print(f"  {meta['n_measurements']} replicates across {meta['n_trials']} trials")
    if len(repeats):
        print("  trials sharing identical parameters (plotted separately):")
        for row in repeats.itertuples():
            print(f"    trials {row.trial_nums} -> {row.apd_mean_pct_by_trial}")

    setup_style()
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["savefig.bbox"] = None

    fig, ax = plt.subplots(figsize=FIGSIZE, dpi=DPI)
    fig.subplots_adjust(top=0.9, bottom=0.16, left=0.17, right=0.96)

    # Floor tiny APD for log scale (should already be > 0).
    rep_y = np.clip(replicates["apd_pct"].to_numpy(dtype=float), 1e-3, None)
    best = np.clip(trials["best_apd_pct"].to_numpy(dtype=float), 1e-3, None)
    trial_x = trials["trial_num"].to_numpy(dtype=float)
    water = LIQUID_COLORS["water"]

    # One column per trial: a hairline spanning the replicate range, the
    # replicates themselves, and a wider tick at the mean the optimizer saw.
    # Raw measurements stay neutral so the water-blue trajectory reads on top.
    ax.vlines(
        trial_x,
        np.clip(trials["apd_min_pct"].to_numpy(dtype=float), 1e-3, None),
        np.clip(trials["apd_max_pct"].to_numpy(dtype=float), 1e-3, None),
        color=OI["gray"], linewidth=0.6, alpha=0.6, zorder=3,
    )
    ax.scatter(
        replicates["trial_num"].to_numpy(dtype=float), rep_y,
        s=2.4, color=OI["gray"], alpha=0.95, linewidths=0.0, zorder=4,
    )
    ax.hlines(
        trials["apd_mean_pct"].to_numpy(dtype=float),
        trial_x - MEAN_TICK_HALFWIDTH, trial_x + MEAN_TICK_HALFWIDTH,
        color=OI["black"], linewidth=0.75, alpha=0.8, zorder=5,
    )

    # Running minimum of the per-trial mean; a step function by construction.
    ax.plot(
        trial_x, best,
        drawstyle="steps-post",
        color=water, linewidth=1.4,
        solid_capstyle="butt",
        zorder=6,
    )

    ax.axhline(TOLERANCE_PCT, color=OI["bluish_green"], linewidth=0.8, linestyle="--", alpha=0.85)
    ax.axhline(default_apd, color=OI["gray"], linewidth=0.7, linestyle=":", alpha=0.9)

    first_x = int(meta["first_within_tolerance_trial"])
    first_apd = float(meta["first_within_tolerance_apd_pct"])
    ax.scatter(
        [first_x], [first_apd], s=30, facecolors="none",
        edgecolors=OI["bluish_green"], linewidths=1.1, zorder=9,
    )

    final_x = int(meta["final_best_trial"])
    final_apd = float(meta["final_best_apd_pct"])
    fold = default_apd / final_apd
    ax.scatter(
        [final_x], [final_apd], s=11, color=water,
        edgecolors="white", linewidths=0.5, zorder=7,
    )
    # Callout left of the final plateau so it sits in open plot space.
    ax.annotate(
        f"{final_apd:.2f}%\n{_format_fold(fold)}",
        xy=(final_x, final_apd),
        xytext=(6.0, 0.95),
        fontsize=7.0, color=water,
        ha="left", va="center",
        arrowprops=dict(arrowstyle="-", color=water, lw=0.55, shrinkB=2.5),
        zorder=8,
    )

    y_min = max(0.1, float(rep_y.min()) * 0.6)
    y_max = max(default_apd, float(rep_y.max())) * 1.18
    ax.set_yscale("log")
    ax.set_ylim(y_min, y_max)
    yticks = [0.2, 0.5, 1, 2, 5, 10, 20, 40]
    yticks = [t for t in yticks if y_min <= t <= y_max]
    ax.set_yticks(yticks)
    ax.set_yticklabels([f"{t:g}" for t in yticks])
    ax.yaxis.set_minor_locator(NullLocator())

    label_bbox = dict(facecolor="white", edgecolor="none", alpha=0.8, pad=0.8)
    ax.text(
        0.98, TOLERANCE_PCT * 0.88, "±3%",
        transform=ax.get_yaxis_transform(),
        ha="right", va="top", fontsize=7.0, color=OI["bluish_green"],
        bbox=label_bbox, zorder=8,
    )
    ax.text(
        0.98, default_apd * 0.88, f"default {default_apd:.1f}%",
        transform=ax.get_yaxis_transform(),
        ha="right", va="top", fontsize=7.0, color=OI["gray"],
        bbox=label_bbox, zorder=8,
    )

    ax.set_xlabel("Trials", fontsize=7.0, labelpad=1)
    ax.set_ylabel("APD (%)", fontsize=7.0, labelpad=1)
    ax.set_xlim(0.5, float(trial_x.max()) + 0.5)
    ax.tick_params(labelsize=7.0)

    handles = [
        Line2D(
            [0], [0], color=OI["gray"], linewidth=0.6, alpha=0.8,
            marker="o", markersize=1.6, markerfacecolor=OI["gray"], markeredgewidth=0.0,
            label="Replicates",
        ),
        Line2D([0], [0], color=OI["black"], linewidth=0.75, alpha=0.8, label="Trial mean"),
        Line2D([0], [0], color=water, linewidth=1.4, label="Best so far"),
    ]
    ax.legend(
        handles=handles,
        loc="lower left", fontsize=5.8, frameon=False,
        handlelength=1.0, handletextpad=0.4, borderpad=0.0,
        labelspacing=0.22, borderaxespad=0.2,
    )

    fig.text(
        0.5, 0.97,
        "Optimized best so far (N9, 50 µL)",
        ha="center", va="top", fontsize=7.0, fontweight="bold",
    )

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    path = OUTPUT_DIR / f"{FIGURE_NAME}.png"
    fig.set_size_inches(FIGSIZE)
    fig.savefig(path, bbox_inches=None, pad_inches=0, dpi=DPI, format="png")
    plt.close(fig)
    print(f"  saved output/{path.name}")
    print(f"  canvas: {FIG_W_CM:g} x {FIG_H_CM:g} cm")
    print(f"  best {final_apd:.3f}% at trial {final_x} ({fold:.1f}x below default {default_apd:.2f}%)")
    print("Done.")


if __name__ == "__main__":
    generate()
