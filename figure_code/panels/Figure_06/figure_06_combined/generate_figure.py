"""
Figure 6 — combined layout (panels A and B)

Panel A: best APD for six liquids under Sobol screening (S), Sobol followed by
Bayesian optimization (SB) and the tool-augmented workflow (SBT).
Panel B: cycle time of the same best trials.
Both panels are drawn by best_apd_by_condition/generate_figure.py::draw_panel.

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
FIGURE_NAME = "figure_06_combined"

CM_TO_IN = 1.0 / 2.54
FIG_W_CM = 16.0
FIG_H_CM = 12.6
FIGSIZE = (FIG_W_CM * CM_TO_IN, FIG_H_CM * CM_TO_IN)
DPI = 300
TITLE_FONTSIZE = 7.0
LETTER_FONTSIZE = 10.0
PANEL_A_TITLE = "Transfer accuracy across liquids and calibration workflows (N9, 50 µL)"
PANEL_B_TITLE = "Cycle time of the same protocols (N9, 50 µL)"

sys.path.insert(0, str(SHARED_ROOT))
from figure_style import setup_style  # noqa: E402


def _load_panel(folder: str):
    """Import a sibling panel script by path (every panel file is named generate_figure.py)."""
    path = PANELS_ROOT / folder / "generate_figure.py"
    spec = importlib.util.spec_from_file_location(f"figure_06_{folder}", path)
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
    plt.rcParams["hatch.linewidth"] = 0.85
    print("Figure 6 — combined panels A (accuracy) and B (cycle time)")

    panel = _load_panel("best_apd_by_condition")
    liquids_spec = panel.figure_liquids()
    best = panel.build_best_apd_table(liquids_spec)
    measurements = panel.load_best_trial_replicates(best)
    best = panel.attach_replicate_spread(best, measurements)

    fig, (ax_a, ax_b) = plt.subplots(2, 1, figsize=FIGSIZE, dpi=DPI)
    fig.subplots_adjust(top=0.93, bottom=0.07, left=0.09, right=0.98, hspace=0.42)
    panel.draw_panel(ax_a, best, measurements, liquids_spec, metric="apd")
    panel.draw_panel(ax_b, best, measurements, liquids_spec, metric="time", show_legend=False)

    for ax, letter, title in ((ax_a, "A", PANEL_A_TITLE), (ax_b, "B", PANEL_B_TITLE)):
        ax.set_title(title, fontsize=TITLE_FONTSIZE, fontweight="bold", pad=6)
        ax.text(
            -0.085,
            1.06,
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
