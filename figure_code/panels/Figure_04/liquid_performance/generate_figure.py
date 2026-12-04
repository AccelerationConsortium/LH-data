"""
Section 5 figure — Performance across liquids (Panel B)

Default vs Optimized comparisons per liquid, styled like Section 4
water_default_vs_optimized (soft bars, replicate points, log-scaled APD
with ±3% band, fold labels). Separate N9 (50 µL) and Hamilton (100 µL)
panels; combined 2×2 output. Pseudorandom / screening omitted.

Run: python generate_figure.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.legend_handler import HandlerTuple
from matplotlib.ticker import LogLocator, NullFormatter
from scipy import stats

FIGURE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = FIGURE_ROOT.parents[3]
CODE_ROOT = FIGURE_ROOT.parents[2]
SHARED_ROOT = CODE_ROOT / "shared"
DATA_DIR = FIGURE_ROOT / "data"
OUTPUT_DIR = FIGURE_ROOT / "output"
FIGURE_NAME = "liquid_performance"

TOLERANCE_PCT = 3.0
LOG_YMIN = 0.20
CONDITIONS = ["System default", "Optimized best"]
CONDITION_KEYS = ["system_default", "optimized_best"]
SHORT_CONDITIONS = ["Default", "Optimized"]

BAR_FACE_ALPHA = 0.38
BAR_EDGE_LW = 1.05
DEFAULT_FACE_ALPHA = 0.32
DEFAULT_EDGE_LW = 1.0
BAR_WIDTH = 0.36
BAR_WIDTH_N9 = 0.44  # slightly thicker bars for 6-liquid N9 panels
WITHIN_GAP = 0.24
WITHIN_GAP_N9 = 0.28
GROUP_SPACING = 1.65  # extra space between liquid groups
ANNOT_FONTSIZE = 5.5
TICK_FONTSIZE = 6.0
LABEL_FONTSIZE = 7.0

CM_TO_IN = 1.0 / 2.54
N9_FIGSIZE = (16.0 * CM_TO_IN, 7.6 * CM_TO_IN)
HAM_FIGSIZE = (14.0 * CM_TO_IN, 7.6 * CM_TO_IN)
COMBINED_FIGSIZE = (18.0 * CM_TO_IN, 12.0 * CM_TO_IN)

# Display order: quieter liquid (ethanol) on the right so top-right legend stays clear.
LIQUID_DISPLAY_ORDER = [
    "water",
    "alginate",
    "glycerol",
    "dmso",
    "pva_dmso",
    "ethanol",
]

N9_LIQUIDS = [
    {"key": "water", "folder": "water_SBT", "baseline_liquid": "water"},
    {"key": "alginate", "folder": "alginate_SBT", "baseline_liquid": "alginate_water_2%"},
    {"key": "glycerol", "folder": "glycerol_SBT", "baseline_liquid": "glycerol"},
    {"key": "dmso", "folder": "dmso_SBT", "baseline_liquid": "DMSO"},
    {"key": "pva_dmso", "folder": "pva_dmso_SBT", "baseline_liquid": "PVA_DMSO"},
    {"key": "ethanol", "folder": "ethanol_SBT", "baseline_liquid": "ethanol"},
]

HAMILTON_LIQUIDS = [
    {"key": "water", "opt_file": "2026_06_09_water_default_vs_optimized.csv"},
    {"key": "alginate", "campaign_file": "undated_alginate_tool_augmented_screening.csv"},
    {"key": "glycerol", "opt_file": "2026_06_09_glycerol_default_vs_optimized.csv"},
    {"key": "ethanol", "opt_file": "2026_06_09_ethanol_default_vs_optimized.csv"},
]

HAMILTON_CAMPAIGN_PARAM_COLS = [
    "hardware_parameters_swap_speed",
    "calibration_overaspirate_vol",
    "hardware_parameters_flow_rate_aspirate",
    "hardware_parameters_flow_rate_dispense",
    "hardware_parameters_blow_out_air_volume",
    "hardware_parameters_transport_air_volume",
    "hardware_parameters_settling_time_aspirate",
    "hardware_parameters_settling_time_dispense",
]

KEEP_OUTPUTS = {
    f"{FIGURE_NAME}_n9.png",
    f"{FIGURE_NAME}_n9_time.png",
    f"{FIGURE_NAME}_hamilton.png",
    f"{FIGURE_NAME}_hamilton_time.png",
    f"{FIGURE_NAME}_combined.png",
}

sys.path.insert(0, str(SHARED_ROOT))
from data_tables import n9_measurements, n9_trial_summary, starlet_measurements  # noqa: E402

from figure_style import LIQUID_COLORS, LIQUID_LABELS, OI, save_data, setup_style  # noqa: E402


def _metric_cols(metric: str) -> tuple[str, str, str]:
    if metric == "apd":
        return "apd_pct", "apd_mean_pct", "apd_sem_pct"
    return "time_s", "time_mean_s", "time_sem_s"


def _best_trial_id(folder: str) -> str:
    trials = n9_trial_summary(folder)
    return str(trials.loc[trials["deviation_pct"].abs().idxmin(), "trial_id"])


def _annotate_apd_time(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["apd_pct"] = out["deviation_individual_pct"].abs()
    out["time_s"] = out["duration_s"]
    return out


def _trial_replicates(raw: pd.DataFrame, folder: str, trial_id: str) -> pd.DataFrame:
    sub = raw[(raw["campaign"] == folder) & (raw["trial_id"] == trial_id)].copy()
    return _annotate_apd_time(sub)


def load_n9_liquid(liquid: dict, raw: pd.DataFrame) -> dict[str, pd.DataFrame]:
    volume_ul = 50.0
    baseline = raw[
        (raw["strategy"] == "baseline")
        & (raw["liquid"] == liquid["baseline_liquid"])
        & (raw["volume_target_ul"] == volume_ul)
    ]
    opt_id = _best_trial_id(liquid["folder"])
    return {
        "system_default": _annotate_apd_time(baseline),
        "optimized_best": _trial_replicates(raw, liquid["folder"], opt_id),
        "_opt_trial": opt_id,
    }


def _best_param_group(df: pd.DataFrame, param_cols: list[str]) -> pd.DataFrame:
    grouped = (
        df.groupby(param_cols, dropna=False)
        .agg(apd_mean=("apd_pct", "mean"), trial_id=("trial_id", "first"))
        .reset_index()
        .sort_values("apd_mean")
    )
    best = grouped.iloc[0]
    mask = pd.Series(True, index=df.index)
    for col in param_cols:
        val = best[col]
        mask &= df[col].eq(val) if pd.notna(val) else df[col].isna()
    out = df.loc[mask].copy()
    out.attrs["trial_id"] = str(best["trial_id"])
    return out


def load_hamilton_liquid(liquid: dict) -> dict[str, pd.DataFrame | None | str]:
    if "campaign_file" in liquid:
        df = _annotate_apd_time(starlet_measurements(liquid["campaign_file"]))
        h100 = df[df["volume_target_ul"] == 100.0].copy()
        param_cols = [c for c in HAMILTON_CAMPAIGN_PARAM_COLS if c in h100.columns]
        opt_df = _best_param_group(h100, param_cols)
        return {
            "system_default": None,
            "optimized_best": opt_df,
            "_opt_trial": opt_df.attrs.get("trial_id"),
        }

    opt_df = starlet_measurements(liquid["opt_file"])
    h100 = _annotate_apd_time(opt_df[opt_df["volume_target_ul"] == 100.0])
    return {
        "system_default": h100[h100["source"] == "hamilton"].copy(),
        "optimized_best": h100[h100["source"] == "opt"].copy(),
        "_opt_trial": None,
    }


def _summary_rows(
    device: str,
    liquid_key: str,
    volume_ul: float,
    groups: dict,
) -> list[dict]:
    rows = []
    trial_map = {"optimized_best": groups.get("_opt_trial")}
    for key, label in zip(CONDITION_KEYS, CONDITIONS, strict=True):
        df = groups.get(key)
        if df is None or len(df) == 0:
            continue
        rows.append(
            {
                "device": device,
                "liquid_key": liquid_key,
                "liquid": LIQUID_LABELS[liquid_key],
                "condition": label,
                "condition_key": key,
                "volume_ul": volume_ul,
                "n": len(df),
                "apd_mean_pct": float(df["apd_pct"].mean()),
                "apd_sem_pct": float(df["apd_pct"].sem()) if len(df) > 1 else np.nan,
                "time_mean_s": float(df["time_s"].mean()),
                "time_sem_s": float(df["time_s"].sem()) if len(df) > 1 else np.nan,
                "trial_id": trial_map.get(key),
            }
        )
    return rows


def _measurement_rows(
    device: str,
    liquid_key: str,
    volume_ul: float,
    groups: dict,
) -> list[dict]:
    rows = []
    for key, label in zip(CONDITION_KEYS, CONDITIONS, strict=True):
        df = groups.get(key)
        if df is None or len(df) == 0:
            continue
        for _, row in df.iterrows():
            rows.append(
                {
                    "device": device,
                    "liquid_key": liquid_key,
                    "liquid": LIQUID_LABELS[liquid_key],
                    "volume_ul": volume_ul,
                    "condition": label,
                    "condition_key": key,
                    "apd_pct": float(row["apd_pct"]),
                    "time_s": float(row["time_s"]),
                }
            )
    return rows


def build_tables(raw: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    summary_rows: list[dict] = []
    meas_rows: list[dict] = []
    pvalue_rows: list[dict] = []

    for liquid in N9_LIQUIDS:
        groups = load_n9_liquid(liquid, raw)
        summary_rows.extend(_summary_rows("N9", liquid["key"], 50.0, groups))
        meas_rows.extend(_measurement_rows("N9", liquid["key"], 50.0, groups))
        pvalue_rows.extend(_pvalue_rows("N9", liquid["key"], 50.0, groups))

    for liquid in HAMILTON_LIQUIDS:
        groups = load_hamilton_liquid(liquid)
        summary_rows.extend(_summary_rows("Hamilton", liquid["key"], 100.0, groups))
        meas_rows.extend(_measurement_rows("Hamilton", liquid["key"], 100.0, groups))
        pvalue_rows.extend(_pvalue_rows("Hamilton", liquid["key"], 100.0, groups))

    return pd.DataFrame(summary_rows), pd.DataFrame(meas_rows), pd.DataFrame(pvalue_rows)


def _format_p(p: float) -> str:
    if not np.isfinite(p):
        return "n/a"
    if p < 0.001:
        return "p < 0.001"
    return f"p = {p:.3f}"


def _pvalue_rows(device: str, liquid_key: str, volume_ul: float, groups: dict) -> list[dict]:
    rows = []
    baseline = groups.get("system_default")
    other = groups.get("optimized_best")
    if baseline is None or other is None or len(baseline) < 2 or len(other) < 2:
        return rows
    for metric, col in (("apd", "apd_pct"), ("time", "time_s")):
        a = baseline[col].dropna().to_numpy(dtype=float)
        b = other[col].dropna().to_numpy(dtype=float)
        if len(a) < 2 or len(b) < 2:
            t_stat, p = np.nan, np.nan
        else:
            t_stat, p = stats.ttest_ind(a, b, equal_var=False, alternative="two-sided")
        rows.append(
            {
                "device": device,
                "liquid_key": liquid_key,
                "volume_ul": volume_ul,
                "metric": metric,
                "comparison": "System default vs Optimized best",
                "group_a_key": "system_default",
                "group_b_key": "optimized_best",
                "n_a": len(a),
                "n_b": len(b),
                "t_statistic": float(t_stat) if np.isfinite(t_stat) else np.nan,
                "p_value": float(p) if np.isfinite(p) else np.nan,
                "p_display": _format_p(float(p) if np.isfinite(p) else np.nan),
                "test": "Welch two-sided t-test",
            }
        )
    return rows


def _format_fold(value: float) -> str:
    if value >= 10:
        return f"{value:.0f}×"
    if value >= 3:
        return f"{value:.1f}×"
    return f"{value:.2f}×"


def _apd_improvement_label(baseline: float, value: float) -> str:
    if value <= 0 or baseline <= 0:
        return ""
    fold = baseline / value
    if fold > 1.05:
        return f"{_format_fold(fold)}\nlower"
    if fold < 0.95:
        return f"{_format_fold(1 / fold)}\nhigher"
    return "similar"


def _time_improvement_label(baseline: float, value: float) -> str:
    if value <= 0 or baseline <= 0:
        return ""
    ratio = baseline / value
    if ratio > 1.05:
        return _format_fold(ratio)
    if ratio < 0.95:
        return _format_fold(1 / ratio)
    return "similar"


def _add_tolerance_band(ax: plt.Axes) -> None:
    # Line only — no green fill; keep the dash green.
    ax.axhline(TOLERANCE_PCT, color=OI["bluish_green"], linewidth=0.9, linestyle="--", alpha=0.85)


def _log_label_y(top: float, factor: float = 1.35) -> float:
    return max(top * factor, TOLERANCE_PCT * 1.15)


def _bar_style(liquid_key: str, condition_key: str) -> dict:
    """Default = solid gray fill; Optimized = liquid-colored soft fill."""
    if condition_key == "system_default":
        return {
            "facecolor": OI["gray"],
            "edgecolor": OI["gray"],
            "alpha": DEFAULT_FACE_ALPHA,
            "hatch": None,
            "point_color": OI["gray"],
        }
    color = LIQUID_COLORS[liquid_key]
    return {
        "facecolor": color,
        "edgecolor": color,
        "alpha": BAR_FACE_ALPHA,
        "hatch": None,
        "point_color": color,
    }


def draw_device_panel(
    ax: plt.Axes,
    summary: pd.DataFrame,
    measurements: pd.DataFrame,
    *,
    metric: str,
    device_label: str,
    volume_label: str,
    title_prefix: str | None = None,
    bar_width: float = BAR_WIDTH,
    within_gap: float = WITHIN_GAP,
) -> None:
    value_col, mean_col, _sem_col = _metric_cols(metric)
    log_apd = metric == "apd"
    present = set(summary["liquid_key"].unique())
    liquids = [k for k in LIQUID_DISPLAY_ORDER if k in present]
    n = len(liquids)
    centers = np.arange(n, dtype=float) * GROUP_SPACING
    offsets = {
        "system_default": -within_gap,
        "optimized_best": within_gap,
    }

    if log_apd:
        ax.set_yscale("log")
        _add_tolerance_band(ax)

    tops: list[float] = []
    label_tops: list[float] = []

    for i, key in enumerate(liquids):
        sub = summary[summary["liquid_key"] == key]
        meas_liq = measurements[measurements["liquid_key"] == key]

        present_keys = [ck for ck in CONDITION_KEYS if (sub["condition_key"] == ck).any()]
        if present_keys == ["optimized_best"]:
            local_offsets = {"optimized_best": 0.0}
        else:
            local_offsets = offsets

        for ck in present_keys:
            row = sub[sub["condition_key"] == ck].iloc[0]
            mean = float(row[mean_col])
            style = _bar_style(key, ck)
            x = centers[i] + local_offsets[ck]
            vals = meas_liq.loc[meas_liq["condition_key"] == ck, value_col].dropna().to_numpy(dtype=float)
            if log_apd and len(vals):
                vals = np.clip(vals, LOG_YMIN * 1.05, None)
            point_top = float(vals.max()) if len(vals) else mean
            bar_mean = max(mean, LOG_YMIN * 1.05) if log_apd else mean

            bar_kw = dict(
                width=bar_width,
                facecolor=style["facecolor"],
                edgecolor=style["edgecolor"],
                linewidth=DEFAULT_EDGE_LW if ck == "system_default" else BAR_EDGE_LW,
                alpha=style["alpha"],
                hatch=style["hatch"],
                zorder=2,
            )
            if log_apd:
                ax.bar(x, bar_mean - LOG_YMIN, bottom=LOG_YMIN, **bar_kw)
            else:
                ax.bar(x, mean, **bar_kw)

            if len(vals):
                jitter = np.zeros(len(vals)) if len(vals) == 1 else np.linspace(-0.08, 0.08, len(vals))
                ax.scatter(
                    np.full(len(vals), x) + jitter,
                    vals,
                    s=18,
                    color=style["point_color"],
                    edgecolors=OI["black"],
                    linewidths=0.4,
                    zorder=5,
                    alpha=0.95,
                )

            tops.append(max(bar_mean, point_top))

            label_tops.append(max(bar_mean, point_top))

    ax.set_xticks(centers)
    ax.set_xticklabels(
        [LIQUID_LABELS[k] for k in liquids],
        fontsize=TICK_FONTSIZE,
        rotation=22,
        ha="right",
    )
    ax.tick_params(axis="y", labelsize=TICK_FONTSIZE)
    ax.tick_params(axis="x", pad=2)
    ax.set_xlim(centers[0] - 0.75, centers[-1] + 0.75)

    ymax = max(tops + label_tops) if tops else 1.0
    if log_apd:
        ax.set_ylabel("APD (%, log scale)", fontsize=LABEL_FONTSIZE)
        ax.set_ylim(LOG_YMIN, max(ymax * 1.35, TOLERANCE_PCT * 4))
        ax.yaxis.set_major_locator(LogLocator(base=10, numticks=8))
        ax.yaxis.set_minor_formatter(NullFormatter())
    else:
        ax.set_ylabel("Cycle time (s)", fontsize=LABEL_FONTSIZE)
        ax.set_ylim(0, ymax * 1.12)

    default_handle = plt.Rectangle(
        (0, 0),
        1,
        1,
        facecolor=OI["gray"],
        edgecolor=OI["gray"],
        alpha=DEFAULT_FACE_ALPHA,
        linewidth=DEFAULT_EDGE_LW,
    )
    # The optimized fill depends on liquid. Show that mapping as a compact
    # rainbow-striped swatch in the legend without changing the plotted bars.
    optimized_handle = tuple(
        plt.Rectangle(
            (0, 0),
            1,
            1,
            facecolor=LIQUID_COLORS[key],
            edgecolor="none",
            alpha=0.65,
        )
        for key in LIQUID_DISPLAY_ORDER
    )
    legend_handles = [default_handle, optimized_handle]
    leg = ax.legend(
        legend_handles,
        SHORT_CONDITIONS,
        loc="upper right",
        fontsize=ANNOT_FONTSIZE,
        frameon=False,
        handlelength=1.5,
        handleheight=1.15,
        handletextpad=0.4,
        borderpad=0.25,
        labelspacing=0.35,
        ncol=1,
        handler_map={tuple: HandlerTuple(ndivide=None, pad=0)},
    )
    # Keep the Default legend swatch consistent with Section 7's S bars.
    for patch in leg.get_patches()[:1]:
        patch.set_hatch(None)
        patch.set_facecolor(OI["gray"])
        patch.set_edgecolor(OI["gray"])
        patch.set_alpha(DEFAULT_FACE_ALPHA)
        patch.set_linewidth(DEFAULT_EDGE_LW)


def _save_figure(fig: plt.Figure, name: str) -> None:
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    path = OUTPUT_DIR / f"{name}.png"
    fig.savefig(path, bbox_inches=None, pad_inches=0.12, dpi=300, format="png")
    print(f"  saved output/{path.name}")
    plt.close(fig)


def _device_slice(summary: pd.DataFrame, measurements: pd.DataFrame, device: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    return (
        summary[summary["device"] == device].copy(),
        measurements[measurements["device"] == device].copy(),
    )


def _draw_device_metric_figures(
    summary: pd.DataFrame,
    measurements: pd.DataFrame,
    *,
    device: str,
    device_label: str,
    volume_label: str,
    stem: str,
    figsize: tuple[float, float],
) -> None:
    for metric, suffix in (("apd", ""), ("time", "_time")):
        fig, ax = plt.subplots(figsize=figsize)
        bottom = 0.20 if len(summary["liquid_key"].unique()) > 3 else 0.16
        fig.subplots_adjust(top=0.88, bottom=bottom, left=0.08, right=0.98)
        draw_device_panel(
            ax,
            summary,
            measurements,
            metric=metric,
            device_label=device_label,
            volume_label=volume_label,
            bar_width=BAR_WIDTH_N9 if device == "N9" else BAR_WIDTH,
            within_gap=WITHIN_GAP_N9 if device == "N9" else WITHIN_GAP,
        )
        _save_figure(fig, f"{stem}{suffix}")


def _draw_combined(
    n9_summary: pd.DataFrame,
    n9_meas: pd.DataFrame,
    ham_summary: pd.DataFrame,
    ham_meas: pd.DataFrame,
) -> None:
    fig, axes = plt.subplots(2, 2, figsize=COMBINED_FIGSIZE)
    fig.subplots_adjust(top=0.94, bottom=0.10, left=0.07, right=0.98, hspace=0.42, wspace=0.24)

    draw_device_panel(
        axes[0, 0], n9_summary, n9_meas, metric="apd",
        device_label="North Robotics N9", volume_label="50 µL",
        title_prefix="N9 — absolute percentage deviation",
        bar_width=BAR_WIDTH_N9, within_gap=WITHIN_GAP_N9,
    )
    draw_device_panel(
        axes[0, 1], ham_summary, ham_meas, metric="apd",
        device_label="STARlet", volume_label="100 µL",
        title_prefix="STARlet — absolute percentage deviation",
    )
    draw_device_panel(
        axes[1, 0], n9_summary, n9_meas, metric="time",
        device_label="North Robotics N9", volume_label="50 µL",
        title_prefix="N9 — cycle time",
        bar_width=BAR_WIDTH_N9, within_gap=WITHIN_GAP_N9,
    )
    draw_device_panel(
        axes[1, 1], ham_summary, ham_meas, metric="time",
        device_label="STARlet", volume_label="100 µL",
        title_prefix="STARlet — cycle time",
    )
    _save_figure(fig, f"{FIGURE_NAME}_combined")


def _cleanup_output() -> None:
    if not OUTPUT_DIR.exists():
        return
    for path in OUTPUT_DIR.iterdir():
        if path.is_file() and path.name not in KEEP_OUTPUTS:
            path.unlink()
            print(f"  removed output/{path.name}")


def generate() -> None:
    setup_style()
    plt.rcParams["hatch.linewidth"] = 0.85
    print("Section 5 — Liquid performance (Section 4 display style)")

    raw = n9_measurements()
    summary, measurements, pvalues = build_tables(raw)
    n9_summary, n9_meas = _device_slice(summary, measurements, "N9")
    ham_summary, ham_meas = _device_slice(summary, measurements, "Hamilton")

    save_data(
        {
            "summary": summary,
            "measurements": measurements,
            "pvalues": pvalues,
        },
        DATA_DIR,
        FIGURE_NAME,
    )

    _draw_device_metric_figures(
        n9_summary,
        n9_meas,
        device="N9",
        device_label="North Robotics N9",
        volume_label="50 µL",
        stem=f"{FIGURE_NAME}_n9",
        figsize=N9_FIGSIZE,
    )
    _draw_device_metric_figures(
        ham_summary,
        ham_meas,
        device="Hamilton",
        device_label="STARlet",
        volume_label="100 µL",
        stem=f"{FIGURE_NAME}_hamilton",
        figsize=HAM_FIGSIZE,
    )
    _draw_combined(n9_summary, n9_meas, ham_summary, ham_meas)
    _cleanup_output()
    print("Done.")


if __name__ == "__main__":
    generate()
