"""
Section 6 figure — Glycerol multi-objective Pareto (Panel C)

APD vs cycle time with CV as color; Pareto front as a dotted background line; tolerance label in black.
Point size is uniform (CV is not double-encoded).
Data: data/n9/measurements (glycerol campaigns)
      (June glycerol_SBT, 5 s post-retract wait, N9 50 µL)

Run: python generate_figure.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

FIGURE_ROOT = Path(__file__).resolve().parent
CODE_ROOT = FIGURE_ROOT.parents[2]
SHARED_ROOT = CODE_ROOT / "shared"
DATA_DIR = FIGURE_ROOT / "data"
OUTPUT_DIR = FIGURE_ROOT / "output"
FIGURE_NAME = "glycerol_multi_objective_pareto"

TOLERANCE_PCT = 3.0

sys.path.insert(0, str(SHARED_ROOT))
from figure_style import LIQUID_COLORS, OI, PANEL_FIGSIZE, new_figure, save_data, save_figure  # noqa: E402
from glycerol_trials import load_campaign_evaluations  # noqa: E402


def compute_pareto_front(df: pd.DataFrame) -> pd.DataFrame:
    ordered = df.sort_values(["apd_pct", "cycle_time_s"])
    front_rows = []
    best_time = float("inf")
    for _, row in ordered.iterrows():
        if row["cycle_time_s"] < best_time:
            front_rows.append(row)
            best_time = row["cycle_time_s"]
    return pd.DataFrame(front_rows)


def build_export(df, front) -> dict:
    trials = df[["campaign", "source_folder", "trial_id", "trial_num", "strategy", "measurement_count", "cumulative_measurements", "apd_pct", "cv_pct", "cycle_time_s", "within_tolerance"]].copy()
    trials["on_pareto_front"] = trials["trial_id"].isin(front["trial_id"])
    return {"trials": trials, "pareto_front": front[["trial_id", "apd_pct", "cv_pct", "cycle_time_s"]]}


def generate() -> None:
    print("Section 6 — Glycerol multi-objective Pareto (Panel C, N9 env data)")
    df = load_campaign_evaluations("five_second_wait")
    df = df[df["condition"] == "SBT"].copy()
    front = compute_pareto_front(df)
    save_data(build_export(df, front), DATA_DIR, FIGURE_NAME)

    fig, ax = new_figure(figsize=PANEL_FIGSIZE)  # half page: 8 x 6 cm
    fig.subplots_adjust(top=0.82, bottom=0.16, left=0.16, right=0.82)

    # Pareto front as a dotted background line (under the trial points).
    front_sorted = front.sort_values("cycle_time_s")
    ax.plot(
        front_sorted["cycle_time_s"],
        front_sorted["apd_pct"],
        color=OI["vermillion"],
        linewidth=1.2,
        linestyle=":",
        marker="None",
        label="Pareto front",
        zorder=1,
    )

    # Point size is uniform; CV is encoded only by color (colorbar).
    measured = df[df["cv_pct"].notna()]
    single = df[df["cv_pct"].isna()]
    sc = ax.scatter(
        measured["cycle_time_s"],
        measured["apd_pct"],
        c=measured["cv_pct"],
        s=36,
        cmap=plt.cm.YlGnBu,
        alpha=0.78,
        edgecolors=OI["black"],
        linewidths=0.3,
        vmin=0,
        vmax=max(50, df["cv_pct"].quantile(0.95)),
        zorder=3,
    )

    if not single.empty:
        ax.scatter(
            single["cycle_time_s"],
            single["apd_pct"],
            s=36,
            facecolors="none",
            edgecolors=OI["gray"],
            linewidths=0.8,
            label=f"1 replicate (CV not estimated, n = {len(single)})",
            zorder=3,
        )

    feasible = df[df["within_tolerance"]]
    if not feasible.empty:
        ax.scatter(
            feasible["cycle_time_s"],
            feasible["apd_pct"],
            s=90,
            facecolors="none",
            edgecolors=LIQUID_COLORS["glycerol"],
            linewidths=1.2,
            label=f"within tolerance (n = {len(feasible)})",
            zorder=4,
        )

    cbar = fig.colorbar(sc, ax=ax, fraction=0.05, pad=0.02)
    cbar.set_label("CV (%)", fontsize=6)
    cbar.ax.tick_params(labelsize=5.5)

    ax.axhline(TOLERANCE_PCT, color=OI["bluish_green"], linewidth=0.9, linestyle="--", alpha=0.75)
    xmax = ax.get_xlim()[1]
    ymax = ax.get_ylim()[1]
    ax.text(
        xmax * 0.98,
        TOLERANCE_PCT + ymax * 0.02,
        "±3% APD",
        color=OI["black"],
        fontsize=5.5,
        ha="right",
        va="bottom",
        zorder=5,
    )
    ax.set_xlabel("Cycle time (s)", fontsize=7)
    ax.set_ylabel("APD (%)", fontsize=7)
    ax.tick_params(labelsize=6)
    ax.legend(fontsize=5.5, frameon=False, loc="lower right", bbox_to_anchor=(0.98, 1.02), borderaxespad=0.0)

    best = feasible.sort_values(["apd_pct", "cycle_time_s"]).iloc[0] if not feasible.empty else None
    if best is not None:
        print(
            f"  evaluation events: {len(df)}; within tolerance: {len(feasible)}; "
            f"best feasible APD {best['apd_pct']:.2f}%, CV {best['cv_pct']:.2f}%, "
            f"{best['cycle_time_s']:.0f} s ({best['trial_id']})"
        )
    else:
        print(f"  evaluation events: {len(df)}; within tolerance: 0")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUTPUT_DIR / f"{FIGURE_NAME}.pdf", format="pdf")
    save_figure(fig, OUTPUT_DIR, FIGURE_NAME)
    print("Done.")


if __name__ == "__main__":
    generate()
