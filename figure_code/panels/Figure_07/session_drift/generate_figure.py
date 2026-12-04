"""
Section 9 figure — Cross-day drift without correction (Panel B)

Signed APD when SBT params are reapplied on a new day without two-point
session correction (50 µL). Soft liquid-coloured bars with black text and
dashed ±3% guides, matching the Section 1/5/7 panel style.

Data: Point-1 transfers (stored overaspirate) of the 2 June 2026 two-point session,
      read through figure_code/shared/validation.py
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
FIGURE_NAME = "session_drift"

CM_TO_IN = 1.0 / 2.54
FIG_W_CM = 8.0
FIG_H_CM = 6.0
FIGSIZE = (FIG_W_CM * CM_TO_IN, FIG_H_CM * CM_TO_IN)
DPI = 300
TOLERANCE_PCT = 3.0
BAR_FACE_ALPHA = 0.32
BAR_EDGE_LW = 1.0
BAR_WIDTH = 0.62
ANNOT_FONTSIZE = 6.5
TICK_FONTSIZE = 6.5
LABEL_FONTSIZE = 7.0
KEEP_OUTPUTS = {f"{FIGURE_NAME}.png", f"{FIGURE_NAME}.tiff"}

sys.path.insert(0, str(SHARED_ROOT))
from figure_style import LIQUID_COLORS, LIQUID_LABELS, OI, save_data, setup_style  # noqa: E402
from validation import load_session_drift_without_correction  # noqa: E402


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


def draw_panel(ax: plt.Axes, data) -> None:
    """Draw the stored-class re-test panel on ``ax`` (also used by the combined Figure 7 script)."""
    for sign in (1, -1):
        ax.axhline(
            sign * TOLERANCE_PCT,
            color=OI["bluish_green"],
            linewidth=0.85,
            linestyle="--",
            alpha=0.85,
            zorder=1,
        )
    ax.axhline(0, color=OI["black"], linewidth=0.6, alpha=0.45, zorder=1)

    x = np.arange(len(data))
    colors = [LIQUID_COLORS[k] for k in data["liquid_key"]]
    bars = ax.bar(
        x,
        data["apd_pct"],
        width=BAR_WIDTH,
        color=colors,
        alpha=BAR_FACE_ALPHA,
        edgecolor=colors,
        linewidth=BAR_EDGE_LW,
        zorder=3,
    )

    outside = ~data["within_tolerance"].astype(bool)
    for bar, val, is_outside in zip(bars, data["apd_pct"], outside, strict=True):
        val = float(val)
        y = val + (0.22 if val >= 0 else -0.22)
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            y,
            f"{val:+.1f}%",
            ha="center",
            va="bottom" if val >= 0 else "top",
            fontsize=ANNOT_FONTSIZE,
            color=OI["black"],
            fontweight="bold" if is_outside else "normal",
            zorder=5,
        )

    # Lower-right corner is the only region clear of bars and value labels.
    ax.text(
        len(data) - 0.55,
        -TOLERANCE_PCT * 1.12,
        "±3%",
        ha="right",
        va="top",
        fontsize=LABEL_FONTSIZE,
        color=OI["black"],
        zorder=5,
    )

    ax.set_xticks(x)
    ax.set_xticklabels(
        [LIQUID_LABELS[k] for k in data["liquid_key"]],
        fontsize=LABEL_FONTSIZE,
        color=OI["black"],
    )
    ax.set_ylabel("Signed Percentage Error (%)", fontsize=LABEL_FONTSIZE)
    ymax = max(5.5, float(data["apd_pct"].abs().max()) + 1.2)
    ax.set_ylim(-ymax, ymax)
    ax.set_xlim(-0.7, len(data) - 0.3)
    ax.tick_params(axis="both", labelsize=TICK_FONTSIZE, colors=OI["black"], labelcolor=OI["black"])
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)


def generate() -> None:
    setup_style()
    plt.rcParams["savefig.bbox"] = None
    plt.rcParams["axes.unicode_minus"] = False
    print("Section 9 — Session drift without correction (Panel B)")

    data = load_session_drift_without_correction()
    save_data(data, DATA_DIR, FIGURE_NAME)

    fig, ax = plt.subplots(figsize=FIGSIZE, dpi=DPI)
    # Margins match the paired cross_volume_validation panel.
    fig.subplots_adjust(top=0.94, bottom=0.16, left=0.18, right=0.96)

    draw_panel(ax, data)

    outside = ~data["within_tolerance"].astype(bool)
    n_out = int(outside.sum())
    print(f"  outside +/-{TOLERANCE_PCT:g}%: {n_out}/{len(data)}")
    # Warn if the tolerance flag disagrees with the drawn band.
    mismatch = data[outside != (data["apd_pct"].abs() > TOLERANCE_PCT)]
    for _, row in mismatch.iterrows():
        print(
            f"  WARNING: {row['liquid']} {row['apd_pct']:+.1f}% flagged "
            f"within_tolerance={bool(row['within_tolerance'])} but |APD| > {TOLERANCE_PCT:g}%"
        )
    save_fixed_size(fig)
    _cleanup_output()
    print("Done.")


if __name__ == "__main__":
    generate()
