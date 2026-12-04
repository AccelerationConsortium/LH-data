"""
Section 5 figure — Optimal parameters radar (Panel E)

Small-multiple radar plots: one normalized optimal-parameter web per liquid.
Radial tick values are omitted; caption should note that each parameter is
normalized to [0, 1]. No default-parameter overlay.

Data: data/n9/protocols/optimized_settings_by_campaign.csv (the six SBT campaigns)

Run: python generate_figure.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

FIGURE_ROOT = Path(__file__).resolve().parent
CODE_ROOT = FIGURE_ROOT.parents[2]
SHARED_ROOT = CODE_ROOT / "shared"
DATA_DIR = FIGURE_ROOT / "data"
OUTPUT_DIR = FIGURE_ROOT / "output"
FIGURE_NAME = "optimal_parameters_radar"

CM_TO_IN = 1.0 / 2.54
# Full page row = 16 cm.
PAGE_W_CM = 16.0
FIG_W_CM = PAGE_W_CM
FIG_H_CM = 8.0  # title bands + modest spacer under top-row Blowout labels
FIGSIZE = (FIG_W_CM * CM_TO_IN, FIG_H_CM * CM_TO_IN)
MIN_FONT = 7.0
DPI = 300

KEEP_OUTPUTS = {f"{FIGURE_NAME}.png", f"{FIGURE_NAME}.tiff"}

sys.path.insert(0, str(SHARED_ROOT))
from figure_style import LIQUID_COLORS, LIQUID_LABELS, OI, save_data, setup_style  # noqa: E402
from sbt_liquids import PARAM_BOUNDS, SBT_LIQUIDS, build_normalized_optimal_params  # noqa: E402

# Panel order matches the N9 APD panel (liquid_performance LIQUID_DISPLAY_ORDER).
LIQUID_DISPLAY_ORDER = [
    "water",
    "alginate",
    "glycerol",
    "dmso",
    "pva_dmso",
    "ethanol",
]

PARAM_DISPLAY = {
    "overaspirate": "Overaspirate",
    "aspirate_speed": "Asp. speed",
    "aspirate_wait": "Asp. wait",
    "blowout": "Blowout",
    "dispense_speed": "Disp. speed",
    "pre_asp_air": "Pre-asp air",
}


def radar_polygon(values: np.ndarray, angles: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    closed_vals = np.concatenate([values, values[:1]])
    closed_angles = np.concatenate([angles, angles[:1]])
    return closed_angles, closed_vals


def configure_polar_axis(
    ax: plt.Axes,
    angles: np.ndarray,
    labels: list[str],
) -> None:
    ax.set_theta_offset(np.pi / 2)
    ax.set_theta_direction(-1)
    ax.set_xticks(angles)
    ax.set_xticklabels([])
    # Draw labels explicitly so the vertical Overaspirate/Blowout pair can sit
    # closer to the web without crowding the four diagonal labels.
    alignments = [
        ("center", "bottom"),
        ("left", "center"),
        ("left", "center"),
        ("center", "top"),
        ("right", "center"),
        ("right", "center"),
    ]
    for idx, (angle, label) in enumerate(zip(angles, labels)):
        radius = 1.06 if idx in (0, 3) else 1.12
        horizontal, vertical = alignments[idx]
        ax.text(
            angle,
            radius,
            label,
            ha=horizontal,
            va=vertical,
            fontsize=MIN_FONT,
            color=OI["black"],
            clip_on=False,
        )
    ax.set_ylim(0, 1.0)
    ax.set_yticks([0.25, 0.5, 0.75, 1.0])
    # Values omitted — caption: parameters normalized to 1.
    ax.set_yticklabels([])
    ax.grid(color=OI["light_gray"], linewidth=0.5)
    ax.spines["polar"].set_visible(False)


def draw_liquid_radar(
    ax: plt.Axes,
    liquid_key: str,
    values: np.ndarray,
    angles: np.ndarray,
    labels: list[str],
) -> None:
    color = LIQUID_COLORS[liquid_key]
    configure_polar_axis(ax, angles, labels)
    theta, r = radar_polygon(values, angles)
    ax.plot(theta, r, color=color, linewidth=1.0, zorder=3)
    ax.fill(theta, r, color=color, alpha=0.18, zorder=2)
    # No default-parameter overlay.
    # Liquid name placed in figure coords after layout (see generate).


def _cleanup_output() -> None:
    for path in OUTPUT_DIR.iterdir():
        if path.is_file() and path.name not in KEEP_OUTPUTS:
            path.unlink()


def save_fixed_size(fig: plt.Figure) -> None:
    """Save at exact figsize; do not use bbox_inches='tight' (it changes physical size)."""
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    fig.set_size_inches(FIGSIZE)
    for ext in ("png", "tiff"):
        path = OUTPUT_DIR / f"{FIGURE_NAME}.{ext}"
        fig.savefig(path, dpi=DPI, format=ext, bbox_inches=None, pad_inches=0)
        print(f"  saved output/{path.name}")
    print(f"  canvas: {FIG_W_CM:g} x {FIG_H_CM:g} cm")
    plt.close(fig)


def generate() -> None:
    setup_style()
    plt.rcParams["savefig.bbox"] = None
    print("Section 5 — Optimal parameters radar (Panel E, full page width)")

    params = build_normalized_optimal_params()
    save_data(params, DATA_DIR, FIGURE_NAME)

    param_keys = list(PARAM_BOUNDS.keys())
    labels = [PARAM_DISPLAY[k] for k in param_keys]
    angles = np.linspace(0, 2 * np.pi, len(param_keys), endpoint=False)

    n_cols = 3
    # Title band / radar / spacer / title band / radar — keeps bottom liquid names
    # clear of the top-row southern tick labels (Blowout).
    fig = plt.figure(figsize=FIGSIZE, dpi=DPI)
    gs = fig.add_gridspec(
        5,
        n_cols,
        # Compact mid spacer: enough separation without a large dead band.
        height_ratios=[0.26, 1.0, 0.18, 0.26, 1.0],
        left=0.05,
        right=0.95,
        top=0.98,
        bottom=0.07,
        wspace=0.40,
        hspace=0.06,
    )
    axes = np.empty((2, n_cols), dtype=object)
    title_axes = np.empty((2, n_cols), dtype=object)
    for col in range(n_cols):
        title_axes[0, col] = fig.add_subplot(gs[0, col])
        axes[0, col] = fig.add_subplot(gs[1, col], projection="polar")
        title_axes[1, col] = fig.add_subplot(gs[3, col])
        axes[1, col] = fig.add_subplot(gs[4, col], projection="polar")

    liquids_by_key = {liq["key"]: liq for liq in SBT_LIQUIDS}
    ordered_keys = [k for k in LIQUID_DISPLAY_ORDER if k in liquids_by_key]

    for idx, key in enumerate(ordered_keys):
        row, col = divmod(idx, n_cols)
        sub = params[params["liquid_key"] == key].set_index("parameter").loc[param_keys]
        draw_liquid_radar(
            axes[row, col],
            key,
            sub["normalized"].to_numpy(),
            angles,
            labels,
        )
        tax = title_axes[row, col]
        tax.axis("off")
        tax.text(
            0.5,
            0.75,
            LIQUID_LABELS[key],
            transform=tax.transAxes,
            ha="center",
            va="center",
            fontsize=MIN_FONT,
            fontweight="bold",
            color="white",
            bbox={
                "boxstyle": "round,pad=0.28,rounding_size=0.08",
                "facecolor": LIQUID_COLORS[key],
                "edgecolor": "none",
            },
        )

    save_fixed_size(fig)
    _cleanup_output()
    print("Done.")


if __name__ == "__main__":
    generate()
