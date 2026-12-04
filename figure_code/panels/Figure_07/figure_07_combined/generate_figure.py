"""
Figure 7 — combined layout (panels A and B)

Assembles the cross-volume validation panel (A) and the 50 µL re-test of stored
liquid classes (B) into the two-panel figure used in the manuscript. Each panel
is drawn by its own script's draw_panel() function, from the same data.

Run: python generate_figure.py
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

import matplotlib.pyplot as plt

FIGURE_ROOT = Path(__file__).resolve().parent
PANELS_ROOT = FIGURE_ROOT.parent
SHARED_ROOT = FIGURE_ROOT.parents[2] / "shared"
OUTPUT_DIR = FIGURE_ROOT / "output"
FIGURE_NAME = "figure_07_combined"

CM_TO_IN = 1.0 / 2.54
FIG_W_CM = 16.0
FIG_H_CM = 6.6
FIGSIZE = (FIG_W_CM * CM_TO_IN, FIG_H_CM * CM_TO_IN)
DPI = 300
TITLE_FONTSIZE = 7.0
LETTER_FONTSIZE = 10.0
PANEL_A_TITLE = "Cross-volume validation (N9, 25–100 µL)"
PANEL_B_TITLE = "Cross-day drift (N9, 50 µL)"

sys.path.insert(0, str(SHARED_ROOT))
from figure_style import setup_style  # noqa: E402
from validation import (  # noqa: E402
    load_cross_volume_replicates,
    load_cross_volume_validation,
    load_session_drift_without_correction,
)


def _load_panel(folder: str):
    """Import a sibling panel script by path (every panel file is named generate_figure.py)."""
    path = PANELS_ROOT / folder / "generate_figure.py"
    spec = importlib.util.spec_from_file_location(f"figure_07_{folder}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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
    setup_style()
    plt.rcParams["savefig.bbox"] = None
    plt.rcParams["axes.unicode_minus"] = False
    print("Figure 7 — combined panels A and B")

    panel_a = _load_panel("cross_volume_validation")
    panel_b = _load_panel("session_drift")
    summary = load_cross_volume_validation()
    reps = load_cross_volume_replicates()
    drift = load_session_drift_without_correction()

    fig, (ax_a, ax_b) = plt.subplots(1, 2, figsize=FIGSIZE, dpi=DPI)
    fig.subplots_adjust(top=0.86, bottom=0.15, left=0.09, right=0.98, wspace=0.42)
    panel_a.draw_panel(ax_a, summary, reps)
    panel_b.draw_panel(ax_b, drift)

    for ax, letter, title in ((ax_a, "A", PANEL_A_TITLE), (ax_b, "B", PANEL_B_TITLE)):
        ax.set_title(title, fontsize=TITLE_FONTSIZE, fontweight="bold", pad=6)
        ax.text(
            -0.24,
            1.08,
            letter,
            transform=ax.transAxes,
            fontsize=LETTER_FONTSIZE,
            fontweight="bold",
            ha="left",
            va="bottom",
        )

    save_fixed_size(fig)
    print("Done.")


if __name__ == "__main__":
    generate()
