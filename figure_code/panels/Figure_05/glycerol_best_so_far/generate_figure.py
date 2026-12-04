"""
Section 6 figure — Glycerol best-so-far APD by condition (Panel A)

S vs SB vs SBT with a 3% tolerance line. Circles mark the first evaluation
meeting both APD and CV limits. The y-axis is linear through 10%, logarithmic
above 10%, and includes the initial June SB result.

Data: data/n9/measurements (glycerol campaigns)
      (June glycerol campaigns, 5 s post-retract wait, N9 50 µL)

Run: python generate_figure.py
"""

from __future__ import annotations

import sys
from pathlib import Path

FIGURE_ROOT = Path(__file__).resolve().parent
CODE_ROOT = FIGURE_ROOT.parents[2]
SHARED_ROOT = CODE_ROOT / "shared"
DATA_DIR = FIGURE_ROOT / "data"
OUTPUT_DIR = FIGURE_ROOT / "output"
FIGURE_NAME = "glycerol_best_so_far"

TOLERANCE_PCT = 3.0
Y_MAX = 80.0
COND_STYLES = {
    "S": {"color_key": "gray", "linestyle": "-", "marker": "o"},
    "SB": {"color_key": "blue", "linestyle": "-", "marker": "s"},
    "SBT": {"color_key": "orange", "linestyle": "-", "marker": "D"},
}

sys.path.insert(0, str(SHARED_ROOT))
from figure_style import EXTRA_WIDE_PANEL_FIGSIZE, OI, new_figure, save_data, save_figure  # noqa: E402
from glycerol_trials import load_campaign_evaluations  # noqa: E402


def generate() -> None:
    print("Section 6 — Glycerol best-so-far APD (Panel A, N9 env data)")
    data = load_campaign_evaluations("five_second_wait")
    save_data(data, DATA_DIR, FIGURE_NAME)

    fig, ax = new_figure(figsize=EXTRA_WIDE_PANEL_FIGSIZE)  # full page: 16 x 6 cm
    fig.subplots_adjust(top=0.90, bottom=0.14, left=0.10, right=0.96)
    fig.text(0.10, 0.96, "Y-axis linear from 0 to 10%, logarithmic above 10%", fontsize=6)

    first_tol: dict[str, tuple[int, float]] = {}
    x_col = "trial_num"
    for cond, sub in data.groupby("condition"):
        style = COND_STYLES[cond]
        color = OI[style["color_key"]]
        ax.plot(
            sub[x_col],
            sub["best_apd_pct"],
            color=color,
            linewidth=1.5,
            linestyle=style["linestyle"],
            marker=style["marker"],
            markersize=3.2,
            markerfacecolor=color,
            markeredgecolor=OI["black"],
            markeredgewidth=0.3,
            label=cond,
            zorder=3,
        )
        tol_rows = sub[sub["within_tolerance"]]
        if not tol_rows.empty:
            first = tol_rows.iloc[0]
            first_tol[cond] = (int(first[x_col]), float(first["best_apd_pct"]))

    ax.axhline(
        TOLERANCE_PCT,
        color=OI["bluish_green"],
        linewidth=0.9,
        linestyle="--",
        alpha=0.85,
        label="3% APD tolerance",
        zorder=1,
    )

    # First evaluation meeting both APD and CV limits, labeled by original trial.
    for cond, (tx, ty) in first_tol.items():
        color = OI[COND_STYLES[cond]["color_key"]]
        ax.axvline(tx, color=color, linewidth=0.85, linestyle=":", alpha=0.75, zorder=2)
        ax.scatter(
            [tx],
            [ty],
            s=28,
            facecolors="none",
            edgecolors=OI["bluish_green"],
            linewidths=1.1,
            zorder=5,
        )
        ax.text(
            tx,
            Y_MAX * 0.92,
            f"trial {tx}",
            rotation=90,
            ha="right",
            va="top",
            fontsize=5.5,
            color=color,
            zorder=6,
        )

    ax.set_xlabel("Trial number", fontsize=6)
    ax.set_ylabel("Best APD so far (%)", fontsize=7)
    ax.set_xlim(0.5, float(data[x_col].max()) + 0.5)
    ax.set_yscale("symlog", base=10, linthresh=10, linscale=1.7)
    ticks = [0, 1, 2, 3, 5, 10, 20, 40, 80]
    ax.set_yticks(ticks, labels=[str(value) for value in ticks])
    ax.set_ylim(0, Y_MAX)
    ax.tick_params(labelsize=6)
    ax.legend(fontsize=6, frameon=False, loc="upper right")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUTPUT_DIR / f"{FIGURE_NAME}.pdf", format="pdf")
    save_figure(fig, OUTPUT_DIR, FIGURE_NAME)
    for cond, (tx, _) in first_tol.items():
        print(f"  {cond} first within APD/CV limits at trial {tx}")
    print("Done.")


if __name__ == "__main__":
    generate()
