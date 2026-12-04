"""
Section 1 figure — Vendor liquid class model (Panel A)

A4-friendly panel (16 × 6.5 cm, full page width). Category rows are tinted with liquid-type
colors; y-axis labels are black. Vendor shipped-profile coverage
(Hamilton / N9) is recorded in data CSVs for manuscript text — not drawn.

Liquids with composition-dependent viscosity are drawn as horizontal
regions; well-defined neat liquids as points. Source URLs are written to
data/vendor_liquid_class_model_liquids.csv.

Run: python generate_figure.py
"""

from __future__ import annotations

import math
import os
import sys
from pathlib import Path
from typing import NotRequired, TypedDict

import matplotlib.pyplot as plt
import pandas as pd

FIGURE_ROOT = Path(__file__).resolve().parent
CODE_ROOT = FIGURE_ROOT.parents[2]
SHARED_ROOT = CODE_ROOT / "shared"
DATA_DIR = FIGURE_ROOT / "data"
OUTPUT_DIR = FIGURE_ROOT / "output"
FIGURE_NAME = "vendor_liquid_class_model"

CM_TO_IN = 1.0 / 2.54
FIG_W_CM = 16.0
FIG_H_CM = 6.5
FIGSIZE = (FIG_W_CM * CM_TO_IN, FIG_H_CM * CM_TO_IN)
DPI = 300

IMPRACTICAL_REGION_LABEL = "Impractical liquid handling"

VENDOR_DEFAULT_LIMIT_MPAS = 50.0
PRACTICAL_LIMIT_MPAS = 1500.0
X_MIN = 0.32
X_MAX = 10000.0

CATEGORY_ROW = 0.36
CATEGORY_STRIP_ALPHA = 0.14
REGION_HALF_HEIGHT = 0.055
LABEL_FONTSIZE = 5.0
CUTOFF_LABEL_FONTSIZE = 5.0

POINT_SIZE = 36

sys.path.insert(0, str(SHARED_ROOT))
from figure_style import (  # noqa: E402
    LIQUID_LABELS,
    OI,
    save_data,
    setup_style,
)

CATEGORIES: dict[str, tuple[float, str, str]] = {
    "aqueous": (1.0, "Aqueous", OI["sky_blue"]),
    "solvents": (2.0, "Organic solvents", OI["orange"]),
    "viscous_polymeric": (3.0, "Viscous / polymeric", OI["reddish_purple"]),
    "biological": (4.0, "Biological", OI["bluish_green"]),
}

SCHEMATIC_LABELS = {
    **LIQUID_LABELS,
    "pbs": "PBS",
    "culture_media": "Culture media",
    "acids_bases": "Acids & bases",
    "methanol": "Methanol",
    "polymers": "Polymers",
    "glycerol_70": "Glycerol 70%",
    "biomolecule_solutions": "Protein / DNA / enzyme",
    "cell_formulations": "Cell formulations",
}


class LiquidSpec(TypedDict):
    id: str
    category: str
    source_url: str
    notes: str
    viscosity_mPas: NotRequired[float]
    viscosity_min_mPas: NotRequired[float]
    viscosity_max_mPas: NotRequired[float]
    y_offset: NotRequired[float]


# Viscosities are dynamic viscosity (mPa·s). Prefer journal articles; notes
# record temperature / composition assumptions used for the plotted value.
LIQUIDS: list[LiquidSpec] = [
    {
        "id": "water",
        "viscosity_mPas": 1.002,
        "category": "aqueous",
        "y_offset": 0.15,
        "source_url": "https://doi.org/10.1063/1.555859",
        "notes": "Pure water, 20 °C (Kestin et al., J. Phys. Chem. Ref. Data 1978)",
    },
    {
        "id": "pbs",
        "viscosity_mPas": 1.05,
        "category": "aqueous",
        "y_offset": -0.15,
        "source_url": "https://doi.org/10.1038/s41598-018-35199-5",
        "notes": "PBS buffer viscosity 1.05 cP (Yokus et al., Sci. Rep. 2018, Table 1); cf. 1.023 mPa·s at 20 °C in Hackley & Clogston NCL",
    },
    {
        "id": "culture_media",
        "viscosity_min_mPas": 0.73,
        "viscosity_max_mPas": 1.09,
        "category": "aqueous",
        "y_offset": 0.35,
        "source_url": "https://doi.org/10.1016/j.jmbbm.2021.105024",
        "notes": "DMEM/RPMI ± 0–20% FBS at 37 °C (Poon, J. Mech. Behav. Biomed. Mater. 2022)",
    },
    {
        "id": "acids_bases",
        "viscosity_min_mPas": 1.0,
        "viscosity_max_mPas": 25.0,
        "category": "aqueous",
        "y_offset": -0.35,
        "source_url": "https://doi.org/10.6028/jres.010.057",
        "notes": "Dilute aqueous acids/bases near water to concentrated H2SO4 ~24 mPa·s at 25 °C (NBS J. Res.)",
    },
    {
        "id": "methanol",
        "viscosity_mPas": 0.544,
        "category": "solvents",
        "source_url": "https://doi.org/10.1007/BF01439248",
        "notes": "Methanol ~0.544 mPa·s at 25 °C (Assael & Polimatidou, Int. J. Thermophys. 1994)",
    },
    {
        "id": "ethanol",
        "viscosity_mPas": 1.082,
        "category": "solvents",
        "source_url": "https://doi.org/10.1007/s10765-022-03149-z",
        "notes": "Ethanol ~1.082 mPa·s at 25 °C (Sotiriadou et al., Int. J. Thermophys. 2023)",
    },
    {
        "id": "dmso",
        "viscosity_mPas": 1.99,
        "category": "solvents",
        "source_url": "https://doi.org/10.1039/F19827801595",
        "notes": "DMSO ~1.99 mPa·s at 25 °C (Bicknell et al., J. Chem. Soc., Faraday Trans. 1 1982)",
    },
    {
        "id": "polymers",
        "viscosity_min_mPas": 10.0,
        "viscosity_max_mPas": 400.0,
        "category": "viscous_polymeric",
        "y_offset": 0.20,
        "source_url": "https://doi.org/10.1016/j.jbiotec.2024.03.013",
        "notes": "Aqueous PEG stocks ~48–379 mPa·s at 25 °C (Vicente et al., J. Biotechnol. 2024); broader polymer range shown",
    },
    {
        "id": "pva_dmso",
        "viscosity_min_mPas": 78.0,
        "viscosity_max_mPas": 297.0,
        "category": "viscous_polymeric",
        "y_offset": 0.0,
        "source_url": "https://doi.org/10.1039/c6ra09519d",
        "notes": "PVA in DMSO, 6–12 wt% → 78–297 cP (Sharifi et al., RSC Adv. 2016)",
    },
    {
        "id": "alginate",
        "viscosity_min_mPas": 100.0,
        "viscosity_max_mPas": 500.0,
        "category": "viscous_polymeric",
        "y_offset": -0.20,
        "source_url": "",
        "notes": "2% sodium alginate study estimate reported in Table 1: 100–500 mPa·s",
    },
    {
        "id": "glycerol_70",
        "viscosity_mPas": 22.5,
        "category": "viscous_polymeric",
        "y_offset": -0.02,
        "source_url": "https://doi.org/10.1021/ie50501a040",
        "notes": "70 wt% glycerol–water, 22.5 mPa·s at 20 °C (Segur & Oberstar, Ind. Eng. Chem. 1951)",
    },
    {
        "id": "glycerol",
        "viscosity_mPas": 1490.0,
        "category": "viscous_polymeric",
        "y_offset": 0.10,
        "source_url": "https://doi.org/10.1021/ie50501a040",
        "notes": "Neat glycerol, approximately 1490 mPa·s at 20 °C (Table 1)",
    },
    {
        "id": "biomolecule_solutions",
        "viscosity_min_mPas": 1.0,
        "viscosity_max_mPas": 50.0,
        "category": "biological",
        "y_offset": 0.16,
        "source_url": "https://doi.org/10.1021/acs.molpharmaceut.3c00440",
        "notes": "Dilute protein/DNA/enzyme near water; concentrated mAb often 1–50+ mPa·s (Zidar et al., Mol. Pharm. 2023)",
    },
    {
        "id": "cell_formulations",
        "viscosity_min_mPas": 0.9,
        "viscosity_max_mPas": 10.0,
        "category": "biological",
        "y_offset": -0.16,
        "source_url": "https://doi.org/10.1002/bit.26723",
        "notes": "Fresh media ~0.9 mPa·s; cell suspensions shear-thinning into ~1–10+ mPa·s (Beck et al., Biotechnol. Bioeng. 2019)",
    },
]

VENDOR_COVERAGE: dict[str, dict] = {
    "hamilton": {
        "name": "Hamilton STARlet",
        "covers": {"water", "ethanol", "dmso", "glycerol_70"},
    },
    "n9": {
        "name": "N9 (factory)",
        "covers": {"water"},
    },
}


class LabelSpec(TypedDict):
    x: float
    y: float
    ha: str
    va: str
    leader: NotRequired[bool]


# Labels placed to avoid collisions; leaders only where the point is crowded.
LABEL_POSITIONS: dict[str, LabelSpec] = {
    "culture_media": {"x": 0.55, "y": 1.45, "ha": "left", "va": "bottom"},
    "water": {"x": 1.3, "y": 1.15, "ha": "left", "va": "center"},
    "pbs": {"x": 1.3, "y": 0.85, "ha": "left", "va": "center",},
    "acids_bases": {"x": 7.5, "y": 0.9, "ha": "center", "va": "top"},
    "methanol": {"x": 0.35, "y": 2.2, "ha": "left", "va": "bottom"},
    "ethanol": {"x": 0.8, "y": 2.20, "ha": "left", "va": "bottom"},
    "dmso": {"x": 1.65, "y": 2.2, "ha": "left", "va": "bottom"},
    "polymers": {"x": 30.0, "y": 3.3, "ha": "center", "va": "bottom"},
    "glycerol_70": {"x": 33.0, "y": 2.8, "ha": "right", "va": "top",},
    "pva_dmso": {"x": 500.0, "y": 2.93, "ha": "center", "va": "bottom"},
    "glycerol": {"x": 1400.0, "y": 3.3, "ha": "right", "va": "bottom",},
    "alginate": {"x": 225.0, "y": 2.65, "ha": "center", "va": "top"},
    "biomolecule_solutions": {"x": 8.5, "y": 4.3, "ha": "center", "va": "bottom"},
    "cell_formulations": {"x": 1.7, "y": 3.7, "ha": "left", "va": "top"},
}


def _is_region(liquid: LiquidSpec) -> bool:
    return "viscosity_min_mPas" in liquid and "viscosity_max_mPas" in liquid


def _display_viscosity(liquid: LiquidSpec) -> float:
    if _is_region(liquid):
        return math.sqrt(liquid["viscosity_min_mPas"] * liquid["viscosity_max_mPas"])
    return liquid["viscosity_mPas"]


def _category_y(category: str) -> float:
    return CATEGORIES[category][0]


def _category_color(category: str) -> str:
    return CATEGORIES[category][2]


def _liquid_y(liquid: LiquidSpec) -> float:
    return _category_y(liquid["category"]) + liquid.get("y_offset", 0.0)


def _liquid_xy(liquid: LiquidSpec) -> tuple[float, float]:
    return _display_viscosity(liquid), _liquid_y(liquid)


def _log_x(viscosity_mPas: float) -> float:
    return math.log10(viscosity_mPas)


def _vendors_covering(liquid_id: str) -> list[str]:
    return [
        spec["name"]
        for spec in VENDOR_COVERAGE.values()
        if liquid_id in spec["covers"]
    ]


def _draw_viscosity_region(
    ax,
    v_min: float,
    v_max: float,
    category_y: float,
    color: str,
) -> None:
    """Horizontal band on the log-x axis for composition-dependent liquids."""
    v0 = max(v_min, X_MIN * 1.01)
    v1 = min(v_max, X_MAX * 0.99)
    if v1 <= v0:
        return
    ax.fill_between(
        [v0, v1],
        category_y - REGION_HALF_HEIGHT,
        category_y + REGION_HALF_HEIGHT,
        color=color,
        alpha=0.28,
        linewidth=0,
        zorder=2,
        clip_on=True,
    )
    ax.plot(
        [v0, v1],
        [category_y, category_y],
        color=color,
        linewidth=1.35,
        solid_capstyle="round",
        zorder=3,
        alpha=0.9,
    )
    for vx in (v0, v1):
        ax.plot(
            [vx, vx],
            [category_y - REGION_HALF_HEIGHT * 0.85, category_y + REGION_HALF_HEIGHT * 0.85],
            color=color,
            linewidth=1.1,
            zorder=3,
            alpha=0.9,
        )


def _draw_point(ax, liquid: LiquidSpec) -> None:
    """Draw a liquid point (vendor coverage is manuscript text only)."""
    v = liquid["viscosity_mPas"]
    y = _liquid_y(liquid)
    color = _category_color(liquid["category"])
    ax.scatter(
        [v],
        [y],
        s=POINT_SIZE,
        c=color,
        edgecolors=OI["black"],
        linewidths=0.65,
        zorder=4,
    )


def build_data_tables() -> dict[str, pd.DataFrame]:
    liquid_rows = []
    for liquid in LIQUIDS:
        lid = liquid["id"]
        v, y = _liquid_xy(liquid)
        pos = LABEL_POSITIONS[lid]
        covered = _vendors_covering(lid)
        cat = liquid["category"]
        is_region = _is_region(liquid)
        v_min = liquid.get("viscosity_min_mPas", v)
        v_max = liquid.get("viscosity_max_mPas", v)
        liquid_rows.append(
            {
                "liquid": lid,
                "label": SCHEMATIC_LABELS[lid],
                "category": cat,
                "category_label": CATEGORIES[cat][1],
                "display_mode": "region" if is_region else "point",
                "viscosity_mPas": v,
                "viscosity_min_mPas": v_min,
                "viscosity_max_mPas": v_max,
                "log10_viscosity": _log_x(v),
                "category_y": y,
                "label_x": pos["x"],
                "label_y": pos["y"],
                "color": _category_color(cat),
                "in_vendor_default": bool(covered),
                "covered_by_vendors": "; ".join(covered),
                "source_url": liquid["source_url"],
                "notes": liquid["notes"],
            }
        )

    vendor_rows = []
    for key, spec in VENDOR_COVERAGE.items():
        vendor_rows.append(
            {
                "vendor": spec["name"],
                "covered_liquids": "; ".join(
                    SCHEMATIC_LABELS[lid]
                    for lid in sorted(spec["covers"], key=lambda k: SCHEMATIC_LABELS[k])
                ),
            }
        )

    cutoff_rows = pd.DataFrame(
        [
            {"cutoff": "vendor_default_envelope", "viscosity_mPas": VENDOR_DEFAULT_LIMIT_MPAS},
            {"cutoff": "practical_pipetting_limit", "viscosity_mPas": PRACTICAL_LIMIT_MPAS},
        ]
    )

    return {
        "liquids": pd.DataFrame(liquid_rows),
        "vendors": pd.DataFrame(vendor_rows),
        "cutoffs": cutoff_rows,
    }


def save_fixed_size(fig: plt.Figure) -> None:
    """Save at exact 16 cm page width (no tight-bbox shrink)."""
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    fig.set_size_inches(FIGSIZE)
    for ext in ("png", "tiff", "pdf"):
        path = OUTPUT_DIR / f"{FIGURE_NAME}.{ext}"
        fig.savefig(path, dpi=DPI, format=ext, bbox_inches=None, pad_inches=0)
        print(f"  saved output/{path.name}")
    w_px = int(round(FIGSIZE[0] * DPI))
    h_px = int(round(FIGSIZE[1] * DPI))
    print(f"  canvas: {FIG_W_CM:g} x {FIG_H_CM:g} cm  ({w_px} x {h_px} px @ {DPI} dpi)")
    plt.close(fig)


def generate() -> None:
    print(f"Section 1 — Vendor liquid class model (Panel A, {FIG_W_CM:g}×{FIG_H_CM:g} cm)")

    data = build_data_tables()
    save_data(data, DATA_DIR, FIGURE_NAME)

    setup_style()
    plt.rcParams["savefig.bbox"] = None
    fig, ax = plt.subplots(figsize=FIGSIZE, dpi=DPI)
    # Full-page width: leave room for y-tick labels, stretch plot to right edge.
    fig.subplots_adjust(top=0.94, bottom=0.14, left=0.16, right=0.98)

    ax.set_xscale("log")
    ax.set_xlim(X_MIN, X_MAX)
    ax.set_ylim(0.45, 4.55)
    ax.set_xticks([0.5, 1, 10, 100, 1000, 10000])
    ax.set_xticklabels(["0.5", "1", "10", "100", "1000", "10000"])
    ax.set_yticks([c[0] for c in CATEGORIES.values()])
    ax.set_yticklabels([c[1] for c in CATEGORIES.values()])
    ax.tick_params(axis="both", length=2, pad=1, colors=OI["black"], labelcolor=OI["black"])
    for label in ax.get_yticklabels():
        label.set_color(OI["black"])
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)

    for cat_y, _, color in CATEGORIES.values():
        ax.axhspan(
            cat_y - CATEGORY_ROW,
            cat_y + CATEGORY_ROW,
            color=color,
            alpha=CATEGORY_STRIP_ALPHA,
            zorder=0,
        )

    # Soft band for the typical vendor-default envelope (left of dashed line).
    ax.axvspan(
        X_MIN,
        VENDOR_DEFAULT_LIMIT_MPAS,
        facecolor=OI["blue"],
        alpha=0.04,
        zorder=0,
    )

    ax.axvspan(
        PRACTICAL_LIMIT_MPAS,
        X_MAX,
        facecolor=OI["vermillion"],
        alpha=0.07,
        hatch="///",
        edgecolor=OI["vermillion"],
        linewidth=0,
        zorder=1,
    )
    ax.axvline(
        VENDOR_DEFAULT_LIMIT_MPAS,
        color=OI["black"],
        linewidth=0.9,
        linestyle=(0, (5, 4)),
        alpha=0.55,
        zorder=1,
    )
    ax.axvline(
        PRACTICAL_LIMIT_MPAS,
        color=OI["black"],
        linewidth=1.2,
        linestyle="-",
        alpha=0.65,
        zorder=1,
    )

    # impractical_x = math.sqrt(PRACTICAL_LIMIT_MPAS * X_MAX)
    # ax.text(
    #     impractical_x,
    #     1.7,
    #     IMPRACTICAL_REGION_LABEL,
    #     fontsize=5.5,
    #     color=OI["vermillion"],
    #     rotation=90,
    #     ha="center",
    #     va="center",
    #     zorder=6,
    # )

    # Cutoff labels sit below the plot (not in the data area) to avoid collisions.
    # ax.text(
    #     VENDOR_DEFAULT_LIMIT_MPAS,
    #     0.38,
    #     "vendor-default envelope",
    #     fontsize=CUTOFF_LABEL_FONTSIZE,
    #     color=OI["black"],
    #     ha="center",
    #     va="top",
    #     clip_on=False,
    #     zorder=6,
    # )
    # ax.text(
    #     PRACTICAL_LIMIT_MPAS,
    #     0.38,
    #     "practical pipetting limit",
    #     fontsize=CUTOFF_LABEL_FONTSIZE,
    #     color=OI["black"],
    #     ha="right",
    #     va="top",
    #     clip_on=False,
    #     zorder=6,
    # )

    for liquid in LIQUIDS:
        lid = liquid["id"]
        y = _liquid_y(liquid)
        color = _category_color(liquid["category"])

        if _is_region(liquid):
            _draw_viscosity_region(
                ax,
                liquid["viscosity_min_mPas"],
                liquid["viscosity_max_mPas"],
                y,
                color,
            )
            anchor_x = _display_viscosity(liquid)
        else:
            _draw_point(ax, liquid)
            anchor_x = liquid["viscosity_mPas"]

        pos = LABEL_POSITIONS[lid]
        if pos.get("leader", False):
            ax.annotate(
                "",
                xy=(anchor_x, y),
                xytext=(pos["x"], pos["y"]),
                arrowprops={
                    "arrowstyle": "-",
                    "color": OI["black"],
                    "lw": 0.45,
                    "alpha": 0.4,
                    "shrinkA": 2,
                    "shrinkB": 3,
                },
                zorder=5,
            )
        ax.text(
            pos["x"],
            pos["y"],
            SCHEMATIC_LABELS[lid],
            fontsize=LABEL_FONTSIZE,
            color=OI["black"],
            ha=pos["ha"],
            va=pos["va"],
            zorder=7,
        )

    save_fixed_size(fig)
    print("Done.")


if __name__ == "__main__":
    generate()
