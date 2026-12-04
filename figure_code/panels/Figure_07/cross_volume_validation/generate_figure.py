"""
Section 9 figure — Cross-volume validation (Panel A)

Target vs measured volume after two-point correction (N9, 25–100 µL).
Identity line with ±3% band; liquids coloured Okabe–Ito.

Data: data/n9/measurements/two_point_session_calibration.csv (2 June 2026 run)
Run: python generate_figure.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

FIGURE_ROOT = Path(__file__).resolve().parent
SHARED_ROOT = FIGURE_ROOT.parents[2] / "shared"
DATA_DIR = FIGURE_ROOT / "data"
OUTPUT_DIR = FIGURE_ROOT / "output"
FIGURE_NAME = "cross_volume_validation"

CM_TO_IN = 1.0 / 2.54
# Half-page width (pairs with session_drift).
FIG_W_CM = 8.0
FIG_H_CM = 6.0
FIGSIZE = (FIG_W_CM * CM_TO_IN, FIG_H_CM * CM_TO_IN)
DPI = 300
TOLERANCE_PCT = 3.0
KEEP_OUTPUTS = {f"{FIGURE_NAME}.png", f"{FIGURE_NAME}.tiff"}
LIQUID_ORDER = ["water", "ethanol", "dmso", "pva_dmso"]

sys.path.insert(0, str(SHARED_ROOT))
from figure_style import LIQUID_COLORS, LIQUID_LABELS, OI, save_data, setup_style  # noqa: E402
from validation import load_cross_volume_replicates, load_cross_volume_validation  # noqa: E402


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


def draw_panel(ax: plt.Axes, summary, reps) -> None:
    """Draw the cross-volume panel on ``ax`` (also used by the combined Figure 7 script)."""
    lo, hi = 20.0, 110.0
    x_line = np.linspace(lo, hi, 200)
    ax.fill_between(
        x_line,
        x_line * (1 - TOLERANCE_PCT / 100),
        x_line * (1 + TOLERANCE_PCT / 100),
        color=OI["bluish_green"],
        alpha=0.12,
        zorder=0,
        label=f"+/-{TOLERANCE_PCT:g}%",
    )
    ax.plot(x_line, x_line, color=OI["gray"], linewidth=0.9, linestyle="--", zorder=1, label="Identity")

    markers = {"water": "o", "ethanol": "s", "dmso": "D", "pva_dmso": "^"}
    for key in LIQUID_ORDER:
        sub = reps[reps["liquid_key"] == key]
        if sub.empty:
            continue
        color = LIQUID_COLORS[key]
        jitter = np.linspace(-1.0, 1.0, len(sub))
        ax.scatter(
            sub["target_ul"].to_numpy() + jitter,
            sub["measured_ul"],
            s=18,
            color=color,
            edgecolors=OI["black"],
            linewidths=0.30,
            marker=markers.get(key, "o"),
            alpha=0.9,
            zorder=3,
            label=LIQUID_LABELS[key],
        )
        means = summary[summary["liquid_key"] == key]
        # SEM = SD / sqrt(n); keep caps small so they don't dominate the scatter.
        n = means["n_replicates"].to_numpy(dtype=float)
        sem = means["measured_std_ul"].fillna(0).to_numpy(dtype=float) / np.sqrt(np.maximum(n, 1.0))
        ax.errorbar(
            means["target_ul"],
            means["measured_mean_ul"],
            yerr=sem,
            fmt="none",
            ecolor=color,
            elinewidth=0.55,
            capsize=1.2,
            capthick=0.55,
            zorder=4,
        )

    ax.set_xlim(lo, hi)
    ax.set_ylim(lo, hi)
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel("Target volume (uL)", fontsize=7.0)
    ax.set_ylabel("Measured volume (uL)", fontsize=7.0)
    ax.tick_params(labelsize=6.5)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    ax.legend(
        fontsize=5.5,
        frameon=False,
        loc="lower right",
        handlelength=1.2,
        borderpad=0.20,
        labelspacing=0.25,
    )


def generate() -> None:
    setup_style()
    plt.rcParams["savefig.bbox"] = None
    print("Section 9 — Cross-volume validation (Panel A)")

    summary = load_cross_volume_validation()
    reps = load_cross_volume_replicates()
    save_data({"summary": summary, "replicates": reps}, DATA_DIR, FIGURE_NAME)

    fig, ax = plt.subplots(figsize=FIGSIZE, dpi=DPI)
    fig.subplots_adjust(top=0.92, bottom=0.16, left=0.18, right=0.96)

    draw_panel(ax, summary, reps)

    print("  liquids:", ", ".join(LIQUID_ORDER))
    print(summary.groupby("liquid_key")[["r2", "worst_apd_pct"]].first().to_string())
    save_fixed_size(fig)
    _cleanup_output()
    print("Done.")


if __name__ == "__main__":
    generate()
