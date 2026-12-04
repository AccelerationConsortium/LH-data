"""
Section 6 figure — Glycerol APD vs CV (Panel B)

Failed trials tend to miss both accuracy and precision targets.
Points colored by trial number (continuous) to show search dynamics.
APD tolerance line green; CV tolerance line blue; labels in black; CV axis starts at −3.

Data: data/n9/measurements (glycerol campaigns)
      (June glycerol_SBT, 5 s post-retract wait, N9 50 µL)

Run: python generate_figure.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib.pyplot as plt
from scipy.stats import spearmanr

FIGURE_ROOT = Path(__file__).resolve().parent
CODE_ROOT = FIGURE_ROOT.parents[2]
SHARED_ROOT = CODE_ROOT / "shared"
DATA_DIR = FIGURE_ROOT / "data"
OUTPUT_DIR = FIGURE_ROOT / "output"
FIGURE_NAME = "glycerol_apd_vs_cv"

TOLERANCE_PCT = 3.0
CV_YMIN = -3.0

sys.path.insert(0, str(SHARED_ROOT))
from figure_style import OI, PANEL_FIGSIZE, new_figure, save_data, save_figure  # noqa: E402
from glycerol_trials import load_campaign_evaluations  # noqa: E402


def generate() -> None:
    print("Section 6 — Glycerol APD vs CV (Panel B, N9 env data)")
    df = load_campaign_evaluations("five_second_wait")
    df = df[df["condition"] == "SBT"].copy()
    x_col = "trial_num"
    df["status"] = df["within_tolerance"].map({True: "within_tolerance", False: "outside_tolerance"})
    df["cv_estimable"] = df["measurement_count"] >= 2
    save_data(
        df[
            [
                "trial_id",
                "campaign",
                "source_folder",
                x_col,
                "apd_pct",
                "cv_pct",
                "measurement_count",
                "cv_estimable",
                "strategy",
                "cycle_time_s",
                "cumulative_measurements",
                "status",
                "within_tolerance",
            ]
        ],
        DATA_DIR,
        FIGURE_NAME,
    )

    multi = df[df["cv_estimable"]]
    single = df[~df["cv_estimable"]]
    rho, p = spearmanr(multi["apd_pct"], multi["cv_pct"])

    ymax = max(10.0, float(df["cv_pct"].max()) * 1.08)
    xmax = max(10.0, float(df["apd_pct"].max()) * 1.05)

    plt.rcParams["axes.unicode_minus"] = False
    fig, ax = new_figure(figsize=PANEL_FIGSIZE)  # half page: 8 x 6 cm
    # Leave a band above the axes for the legend.
    fig.subplots_adjust(top=0.86, bottom=0.16, left=0.18, right=0.82)

    # Continuous trial-number color (CV estimable from ≥2 replicates).
    sc = ax.scatter(
        multi["apd_pct"],
        multi["cv_pct"],
        c=multi[x_col],
        s=36,
        cmap=plt.cm.viridis,
        alpha=0.88,
        edgecolors=OI["black"],
        linewidths=0.35,
        zorder=3,
    )
    # Single-replicate protocols: CV undefined (plotted as 0); ring to flag.
    if not single.empty:
        ax.scatter(
            single["apd_pct"],
            [0.0] * len(single),
            s=52,
            facecolors="none",
            edgecolors=OI["gray"],
            linewidths=1.0,
            linestyle="--",
            label=f"1 replicate (CV not estimated, n = {len(single)})",
            zorder=4,
        )

    ax.set_xlim(0, xmax)
    ax.set_ylim(CV_YMIN, ymax)

    # Green = APD tolerance; blue = CV tolerance; labels in black.
    ax.axvline(TOLERANCE_PCT, color=OI["bluish_green"], linewidth=0.95, linestyle="--", alpha=0.9, zorder=1)
    ax.axhline(TOLERANCE_PCT, color=OI["blue"], linewidth=0.95, linestyle="--", alpha=0.9, zorder=1)
    ax.text(
        TOLERANCE_PCT + xmax * 0.01,
        ymax * 0.98,
        "±3% APD",
        color=OI["black"],
        fontsize=5.5,
        ha="left",
        va="top",
        rotation=90,
        zorder=5,
    )
    ax.text(
        xmax * 0.98,
        TOLERANCE_PCT + ymax * 0.02,
        "±3% CV",
        color=OI["black"],
        fontsize=5.5,
        ha="right",
        va="bottom",
        zorder=5,
    )

    cbar = fig.colorbar(sc, ax=ax, fraction=0.05, pad=0.02)
    cbar.set_label("Trial number", fontsize=6)
    cbar.ax.tick_params(labelsize=5.5)

    ax.set_xlabel("APD (%)", fontsize=7)
    ax.set_ylabel("CV (%)", fontsize=7)
    ax.tick_params(labelsize=6)
    if not single.empty:
        ax.legend(
            fontsize=5.5,
            frameon=False,
            loc="lower right",
            bbox_to_anchor=(0.98, 1.02),
            handlelength=1.2,
            borderaxespad=0.0,
        )

    n_within = int(df["within_tolerance"].sum())
    print(
        f"  source: data/n9/measurements (glycerol campaigns) "
        f"(June glycerol_SBT, 5 s post-retract wait, N9 50 µL)"
    )
    print(f"  evaluation events (points): {len(df)}")
    print(
        f"  replicates per point (gravimetric measurements): "
        f"min={int(df['measurement_count'].min())}, "
        f"median={int(df['measurement_count'].median())}, "
        f"max={int(df['measurement_count'].max())} "
        f"({df['measurement_count'].value_counts().sort_index().to_dict()})"
    )
    print(
        f"  within ±3% APD and CV: {n_within}/{len(df)}; "
        f"Spearman r = {rho:.2f}" + (f" (P = {p:.3g})" if p == p else "")
    )

    plt.rcParams["savefig.bbox"] = None
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUTPUT_DIR / f"{FIGURE_NAME}.pdf", format="pdf")
    save_figure(fig, OUTPUT_DIR, FIGURE_NAME)
    print("Done.")


if __name__ == "__main__":
    generate()
