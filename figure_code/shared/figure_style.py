"""
Shared publication style for the panel figures.

Panel size: 8 cm (w) × 6 cm (h)
Font: D-DIN (SIL OFL v1.1) — fonts live in figure_code/shared/fonts/
Typography: min 6 pt, target 7–8 pt; panel labels 8 pt bold
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Union

import matplotlib as mpl
import matplotlib.font_manager as fm
import matplotlib.pyplot as plt
import pandas as pd

SHARED_ROOT = Path(__file__).resolve().parent
FONT_DIR = SHARED_ROOT / "fonts"

FONT_REGULAR = FONT_DIR / "D-DIN.ttf"
FONT_BOLD = FONT_DIR / "D-DIN-Bold.ttf"

PANEL_WIDTH_CM = 8.0
PANEL_HEIGHT_CM = 6.0
PANEL_WIDE_WIDTH_CM = 12.0  # 2:1 aspect ratio (2× wide, 1× high)
PANEL_EXTRA_WIDE_WIDTH_CM = 16.0
PANEL_TALL_HEIGHT_CM = 7.0
PANEL_EXTRA_TALL_HEIGHT_CM = 10.0
CM_TO_IN = 1.0 / 2.54
PANEL_FIGSIZE = (PANEL_WIDTH_CM * CM_TO_IN, PANEL_HEIGHT_CM * CM_TO_IN)
WIDE_PANEL_FIGSIZE = (PANEL_WIDE_WIDTH_CM * CM_TO_IN, PANEL_HEIGHT_CM * CM_TO_IN)
WIDE_PLUS_PANEL_FIGSIZE = (14.0 * CM_TO_IN, PANEL_HEIGHT_CM * CM_TO_IN)
WIDE_PLUS_TALL_PANEL_FIGSIZE = (14.0 * CM_TO_IN, 8.0 * CM_TO_IN)
EXTRA_WIDE_PANEL_FIGSIZE = (PANEL_EXTRA_WIDE_WIDTH_CM * CM_TO_IN, PANEL_HEIGHT_CM * CM_TO_IN)
EXTRA_WIDE_TALL_PANEL_FIGSIZE = (
    PANEL_EXTRA_WIDE_WIDTH_CM * CM_TO_IN,
    PANEL_TALL_HEIGHT_CM * CM_TO_IN,
)
EXTRA_WIDE_EXTRA_TALL_PANEL_FIGSIZE = (
    PANEL_EXTRA_WIDE_WIDTH_CM * CM_TO_IN,
    PANEL_EXTRA_TALL_HEIGHT_CM * CM_TO_IN,
)
PANEL_ULTRA_WIDE_WIDTH_CM = 20.0
PANEL_ULTRA_TALL_HEIGHT_CM = 14.0
ULTRA_WIDE_TALL_PANEL_FIGSIZE = (
    PANEL_ULTRA_WIDE_WIDTH_CM * CM_TO_IN,
    PANEL_ULTRA_TALL_HEIGHT_CM * CM_TO_IN,
)

OI = {
    "black": "#000000",
    "orange": "#E69F00",
    "sky_blue": "#56B4E9",
    "bluish_green": "#009E73",
    "yellow": "#F0E442",
    "blue": "#0072B2",
    "vermillion": "#D55E00",
    "reddish_purple": "#CC79A7",
    "gray": "#999999",
    "light_gray": "#DDDDDD",
}

LIQUID_COLORS = {
    "water": OI["sky_blue"],
    "ethanol": OI["orange"],
    "dmso": OI["bluish_green"],
    "pva_dmso": OI["vermillion"],
    "alginate": OI["reddish_purple"],
    "glycerol": OI["blue"],
}

LIQUID_LABELS = {
    "water": "Water",
    "ethanol": "Ethanol",
    "dmso": "DMSO",
    "pva_dmso": "PVA–DMSO",
    "alginate": "Alginate 2%",
    "glycerol": "Glycerol 100%",
}

VENDOR_COLORS = {
    "Hamilton": OI["blue"],
    "North Robotics": OI["vermillion"],
}

_STYLE_APPLIED = False


def _register_fonts() -> None:
    for font_path in (FONT_REGULAR, FONT_BOLD):
        if font_path.exists():
            fm.fontManager.addfont(str(font_path))


def setup_style() -> None:
    global _STYLE_APPLIED
    if _STYLE_APPLIED:
        return

    _register_fonts()
    mpl.rcParams.update(
        {
            "font.family": "D-DIN",
            "font.size": 7,
            "axes.titlesize": 7,
            "axes.labelsize": 7,
            "xtick.labelsize": 6,
            "ytick.labelsize": 6,
            "legend.fontsize": 6,
            "axes.linewidth": 0.75,
            "xtick.major.width": 0.75,
            "ytick.major.width": 0.75,
            "xtick.major.size": 3,
            "ytick.major.size": 3,
            "xtick.direction": "out",
            "ytick.direction": "out",
            "lines.linewidth": 1.0,
            "figure.dpi": 300,
            "savefig.dpi": 600,
            "savefig.bbox": "tight",
            "savefig.pad_inches": 0.04,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
        }
    )
    _STYLE_APPLIED = True


def new_figure(
    figsize: tuple[float, float] | None = None,
    **kwargs,
) -> tuple[plt.Figure, plt.Axes]:
    setup_style()
    return plt.subplots(figsize=figsize or PANEL_FIGSIZE, **kwargs)


def add_panel_label(ax: plt.Axes, label: str, x: float = -0.14, y: float = 1.10) -> None:
    """No-op: panel letters are not drawn by the panel scripts."""
    return


def sbt_condition_legend_handles(*, face_alpha: float = 0.38, edge_lw: float = 1.05) -> list:
    """Rectangle swatches for S / SB / SBT (S matches Section 5 Default gray)."""
    import matplotlib.pyplot as plt

    return [
        plt.Rectangle(
            (0, 0),
            1,
            1,
            facecolor=OI["gray"],
            edgecolor=OI["gray"],
            alpha=0.32,
            linewidth=edge_lw,
        ),
        plt.Rectangle(
            (0, 0),
            1,
            1,
            facecolor=OI["blue"],
            alpha=face_alpha,
            edgecolor=OI["blue"],
            linewidth=edge_lw,
        ),
        plt.Rectangle(
            (0, 0),
            1,
            1,
            facecolor=OI["orange"],
            alpha=face_alpha,
            edgecolor=OI["orange"],
            linewidth=edge_lw,
        ),
    ]


def style_sbt_condition_legend(legend) -> None:
    """Keep the S (baseline) legend swatch as solid gray like Section 5 Default."""
    patches = legend.legend_handles if hasattr(legend, "legend_handles") else legend.get_patches()
    if patches:
        patches[0].set_hatch(None)
        patches[0].set_facecolor(OI["gray"])
        patches[0].set_edgecolor(OI["gray"])
        patches[0].set_alpha(0.32)


def add_sbt_condition_legend(
    ax_or_fig,
    labels: tuple[str, ...] = ("S", "SB", "SBT"),
    **kwargs,
):
    """Add frameless S/SB/SBT legend with rectangle swatches."""
    handles = sbt_condition_legend_handles()
    defaults = {
        "fontsize": 6.5,
        "frameon": False,
        "handlelength": 1.5,
        "handleheight": 1.15,
        "handletextpad": 0.4,
        "borderpad": 0.25,
        "labelspacing": 0.35,
    }
    defaults.update(kwargs)
    leg = ax_or_fig.legend(handles, labels, **defaults)
    style_sbt_condition_legend(leg)
    return leg


def save_figure(fig: plt.Figure, output_dir: Path, name: str, **savefig_kw) -> None:
    os.makedirs(output_dir, exist_ok=True)
    path = output_dir / f"{name}.png"
    fig.savefig(path, dpi=300, format="png", **savefig_kw)
    print(f"  saved output/{path.name}")
    plt.close(fig)


def save_data(
    data: Union[pd.DataFrame, dict[str, pd.DataFrame]],
    data_dir: Path,
    stem: str,
) -> None:
    os.makedirs(data_dir, exist_ok=True)
    if isinstance(data, pd.DataFrame):
        path = data_dir / f"{stem}.csv"
        data.to_csv(path, index=False)
        print(f"  saved data/{path.name}")
        return

    for suffix, frame in data.items():
        path = data_dir / f"{stem}_{suffix}.csv"
        frame.to_csv(path, index=False)
        print(f"  saved data/{path.name}")
