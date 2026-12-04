"""
Section 4 figure — Water default vs optimized (Panel A)

APD and cycle-time comparisons for N9 (50 µL) and Hamilton (100 µL).
Outputs: water_default_vs_optimized.png, _time.png, _combined.png

Run: python generate_figure.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

FIGURE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = FIGURE_ROOT.parents[3]
CODE_ROOT = FIGURE_ROOT.parents[2]
SHARED_ROOT = CODE_ROOT / "shared"
DATA_DIR = FIGURE_ROOT / "data"
OUTPUT_DIR = FIGURE_ROOT / "output"
FIGURE_NAME = "water_default_vs_optimized"

HAMILTON_OPT = "2026_06_09_water_default_vs_optimized.csv"
HAMILTON_PSEUDORANDOM = "undated_water_sobol_screening.csv"

TOLERANCE_PCT = 3.0
CONDITIONS = ["System default", "Screening best", "Optimized best"]
CONDITION_KEYS = ["system_default", "screening_best", "optimized_best"]
SHORT_CONDITIONS = ["Default", "Pseudorandom", "Optimized"]

# Bar prominence: lower alpha = quieter mean bars relative to replicate points.
BAR_FACE_ALPHA = 0.18
BAR_EDGE_LW = 1.0
BAR_WIDTH = 0.48

CM_TO_IN = 1.0 / 2.54
PANEL_FIGSIZE = (10 * CM_TO_IN, 7.6 * CM_TO_IN)
COMBINED_FIGSIZE = (16 * CM_TO_IN, 6 * CM_TO_IN)

KEEP_OUTPUTS = {
    f"{FIGURE_NAME}.png",
    f"{FIGURE_NAME}_time.png",
    f"{FIGURE_NAME}_combined.png",
}

sys.path.insert(0, str(SHARED_ROOT))
from data_tables import n9_measurements, starlet_measurements  # noqa: E402

from figure_style import LIQUID_COLORS, OI, save_data, setup_style  # noqa: E402

CONDITION_COLORS = {
    "system_default": OI["gray"],
    "screening_best": OI["orange"],
    "optimized_best": LIQUID_COLORS["water"],
}


def _trial_replicates(df: pd.DataFrame, trial_id: str, folder: str | None = None) -> pd.DataFrame:
    sub = df[df["trial_id"] == trial_id]
    if folder is not None:
        sub = sub[sub["campaign"] == folder]
    return sub.copy()


def load_n9_water_50ul() -> dict[str, pd.DataFrame]:
    raw = n9_measurements()
    w = raw[(raw["liquid"].str.lower() == "water") & (raw["volume_target_ul"] == 50.0)].copy()
    w["apd_pct"] = w["deviation_individual_pct"].abs()
    w["time_s"] = w["duration_s"]
    screening = _trial_replicates(w, "trial_28", "water_S")
    optimized = _trial_replicates(w, "trial_28", "water_SBT")
    return {
        "system_default": w[w["strategy"] == "baseline"],
        "screening_best": screening[screening["strategy"] == "screening"],
        "optimized_best": optimized[optimized["strategy"] == "optimization"],
    }


def _best_screening_replicates(df: pd.DataFrame) -> pd.DataFrame:
    """Best Pseudorandom trial = lowest mean |APD| among screening trial groups."""
    ranked = (
        df.groupby("trial_id", dropna=False)
        .agg(apd_mean=("apd_pct", "mean"), n=("apd_pct", "size"))
        .reset_index()
        .sort_values("apd_mean")
    )
    best_id = str(ranked.iloc[0]["trial_id"])
    return df[df["trial_id"] == best_id].copy()


def load_hamilton_water_100ul() -> dict[str, pd.DataFrame]:
    opt_df = starlet_measurements(HAMILTON_OPT)
    h100 = opt_df[opt_df["volume_target_ul"] == 100.0].copy()
    h100["apd_pct"] = h100["deviation_individual_pct"].abs()
    h100["time_s"] = h100["duration_s"]

    random_df = starlet_measurements(HAMILTON_PSEUDORANDOM)
    screen = random_df[random_df["volume_target_ul"] == 100.0].copy()
    screen["apd_pct"] = screen["deviation_individual_pct"].abs()
    screen["time_s"] = screen["duration_s"]
    if "strategy" in screen.columns:
        screening_rows = screen[screen["strategy"] == "screening"]
        if len(screening_rows):
            screen = screening_rows

    return {
        "system_default": h100[h100["source"] == "hamilton"],
        "screening_best": _best_screening_replicates(screen),
        "optimized_best": h100[h100["source"] == "opt"],
    }


def build_summary_table(device: str, volume_ul: float, groups: dict[str, pd.DataFrame]) -> pd.DataFrame:
    rows = []
    for key, label in zip(CONDITION_KEYS, CONDITIONS, strict=True):
        df = groups[key]
        rows.append(
            {
                "device": device,
                "volume_ul": volume_ul,
                "condition": label,
                "condition_key": key,
                "n": len(df),
                "apd_mean_pct": df["apd_pct"].mean(),
                "apd_sem_pct": df["apd_pct"].sem() if len(df) > 1 else np.nan,
                "time_mean_s": df["time_s"].mean(),
                "time_sem_s": df["time_s"].sem() if len(df) > 1 else np.nan,
            }
        )
    return pd.DataFrame(rows)


def build_measurement_export(device: str, volume_ul: float, groups: dict[str, pd.DataFrame]) -> pd.DataFrame:
    rows = []
    for key, label in zip(CONDITION_KEYS, CONDITIONS, strict=True):
        for _, row in groups[key].iterrows():
            rows.append(
                {
                    "device": device,
                    "volume_ul": volume_ul,
                    "condition": label,
                    "condition_key": key,
                    "apd_pct": row["apd_pct"],
                    "time_s": row["time_s"],
                }
            )
    return pd.DataFrame(rows)


def _mean_sem(summary: pd.DataFrame, device: str, condition_key: str, metric: str) -> tuple[float, float]:
    row = summary[(summary["device"] == device) & (summary["condition_key"] == condition_key)].iloc[0]
    mean = float(row[f"{metric}_mean_pct" if metric == "apd" else f"{metric}_mean_s"])
    sem_val = row[f"{metric}_sem_pct" if metric == "apd" else f"{metric}_sem_s"]
    sem = float(sem_val) if pd.notna(sem_val) else 0.0
    return mean, sem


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
    if fold < 1.05:
        return "similar"
    return f"{_format_fold(fold)}\nlower APD"


def _time_improvement_label(baseline: float, value: float) -> str:
    if value <= 0 or baseline <= 0:
        return ""
    ratio = baseline / value
    if ratio > 1.05:
        return f"{_format_fold(ratio)}\nfaster"
    if ratio < 0.95:
        return f"{_format_fold(1 / ratio)}\nslower"
    return "similar"


def build_improvement_table(summary: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for device in summary["device"].unique():
        sub = summary[summary["device"] == device]
        baseline_apd = float(sub[sub["condition_key"] == "system_default"]["apd_mean_pct"].iloc[0])
        baseline_time = float(sub[sub["condition_key"] == "system_default"]["time_mean_s"].iloc[0])
        for key in ("screening_best", "optimized_best"):
            row = sub[sub["condition_key"] == key].iloc[0]
            apd = float(row["apd_mean_pct"])
            time_s = float(row["time_mean_s"])
            rows.append(
                {
                    "device": device,
                    "volume_ul": float(row["volume_ul"]),
                    "condition": row["condition"],
                    "condition_key": key,
                    "apd_mean_pct": apd,
                    "apd_fold_vs_default": baseline_apd / apd if apd > 0 else np.nan,
                    "apd_pct_reduction": (1 - apd / baseline_apd) * 100 if baseline_apd > 0 else np.nan,
                    "time_mean_s": time_s,
                    "time_ratio_vs_default": baseline_time / time_s if time_s > 0 else np.nan,
                    "time_pct_change": (time_s / baseline_time - 1) * 100 if baseline_time > 0 else np.nan,
                }
            )
    return pd.DataFrame(rows)


def _format_p(p: float) -> str:
    if not np.isfinite(p):
        return "n/a"
    if p < 0.001:
        return "p < 0.001"
    return f"p = {p:.3f}"


def build_pvalue_table(device: str, volume_ul: float, groups: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Welch two-sided t-tests: system default vs screening / optimized."""
    rows = []
    baseline = groups["system_default"]
    for key, label in zip(("screening_best", "optimized_best"), ("Screening best", "Optimized best"), strict=True):
        for metric, col in (("apd", "apd_pct"), ("time", "time_s")):
            a = baseline[col].dropna().to_numpy(dtype=float)
            b = groups[key][col].dropna().to_numpy(dtype=float)
            if len(a) < 2 or len(b) < 2:
                t_stat, p = np.nan, np.nan
            else:
                t_stat, p = stats.ttest_ind(a, b, equal_var=False, alternative="two-sided")
            rows.append(
                {
                    "device": device,
                    "volume_ul": volume_ul,
                    "metric": metric,
                    "comparison": f"System default vs {label}",
                    "group_a_key": "system_default",
                    "group_b_key": key,
                    "n_a": len(a),
                    "n_b": len(b),
                    "mean_a": float(np.mean(a)) if len(a) else np.nan,
                    "mean_b": float(np.mean(b)) if len(b) else np.nan,
                    "t_statistic": float(t_stat) if np.isfinite(t_stat) else np.nan,
                    "p_value": float(p) if np.isfinite(p) else np.nan,
                    "p_display": _format_p(float(p) if np.isfinite(p) else np.nan),
                    "test": "Welch two-sided t-test",
                }
            )
    return pd.DataFrame(rows)


def _draw_pvalue_bracket(
    ax: plt.Axes,
    x1: float,
    x2: float,
    y: float,
    h: float,
    text: str,
) -> None:
    ax.plot([x1, x1, x2, x2], [y, y + h, y + h, y], lw=0.65, color=OI["black"], clip_on=False, zorder=4)
    ax.text((x1 + x2) / 2, y + h, text, ha="center", va="bottom", fontsize=5.0, color=OI["black"], zorder=5)


def _add_tolerance_band(ax: plt.Axes) -> None:
    ax.axhline(TOLERANCE_PCT, color=OI["bluish_green"], linewidth=0.8, linestyle="--", alpha=0.85)
    ax.text(
        0.98, TOLERANCE_PCT - 0.2, "±3%",
        transform=ax.get_yaxis_transform(), ha="right", va="top",
        fontsize=5.2, color=OI["bluish_green"],
    )


def _annotate_improvement(
    ax: plt.Axes,
    x: float,
    mean: float,
    label: str,
    color: str,
    *,
    y_offset: float,
    inside_bar: bool = False,
) -> None:
    if not label:
        return
    if inside_bar:
        # Fold labels sit mid-bar so they don't crowd the p-value brackets.
        ax.text(
            x, mean * 0.48, label, ha="center", va="center", fontsize=5.0,
            color=OI["black"], linespacing=0.95, zorder=6,
        )
        return
    ax.text(
        x, mean + y_offset, label, ha="center", va="bottom", fontsize=5.0,
        color=OI["black"], linespacing=0.95,
    )


def draw_metric_panel(
    ax: plt.Axes,
    summary: pd.DataFrame,
    measurements: pd.DataFrame,
    device_label: str,
    volume: str,
    metric: str,
    *,
    pvalues: pd.DataFrame | None = None,
    show_tolerance: bool = False,
    title_prefix: str | None = None,
) -> float:
    if show_tolerance:
        _add_tolerance_band(ax)

    value_col = "apd_pct" if metric == "apd" else "time_s"
    device = summary["device"].iloc[0]
    baseline_mean, _ = _mean_sem(summary, device, "system_default", metric)
    tops = []
    label_tops = []

    for ci, key in enumerate(CONDITION_KEYS):
        mean, _sem = _mean_sem(summary, device, key, metric)
        color = CONDITION_COLORS[key]
        vals = measurements.loc[measurements["condition_key"] == key, value_col].dropna().to_numpy(dtype=float)
        point_top = float(vals.max()) if len(vals) else mean

        # Soft mean bars so replicate points carry the visual weight.
        ax.bar(
            ci, mean, width=BAR_WIDTH,
            color=color, alpha=BAR_FACE_ALPHA, edgecolor=color, linewidth=BAR_EDGE_LW, zorder=2,
        )

        if len(vals):
            n = len(vals)
            jitter = np.zeros(n) if n == 1 else np.linspace(-0.11, 0.11, n)
            ax.scatter(
                np.full(n, ci) + jitter, vals,
                s=22, color=color, edgecolors=OI["black"], linewidths=0.45,
                zorder=5, alpha=0.95,
            )

        tops.append(max(mean, point_top))

        if key in ("screening_best", "optimized_best"):
            label_fn = _apd_improvement_label if metric == "apd" else _time_improvement_label
            label = label_fn(baseline_mean, mean)
            inside_bar = metric == "time"
            if inside_bar:
                _annotate_improvement(
                    ax, ci, mean, label, color, y_offset=0.0, inside_bar=True,
                )
                label_tops.append(max(mean, point_top))
            else:
                offset = max(0.15, mean * 0.06)
                if mean < TOLERANCE_PCT + 2.0:
                    offset = max(offset, (TOLERANCE_PCT + 2.2) - mean)
                # Keep fold labels above the tallest point in the group.
                offset = max(offset, point_top - mean + 0.25)
                _annotate_improvement(
                    ax, ci, mean, label, color, y_offset=offset,
                )
                label_tops.append(mean + offset + (0.55 if label else 0.0))
        else:
            label_tops.append(max(mean, point_top))

    ylabel = "APD (%)" if metric == "apd" else "Cycle time (s)"
    ax.set_xticks(np.arange(len(SHORT_CONDITIONS)))
    ax.set_xticklabels(SHORT_CONDITIONS, fontsize=6.5)
    ax.set_ylabel(ylabel, fontsize=7)
    title = title_prefix if title_prefix else f"{device_label} ({volume})"
    ax.set_title(title, fontsize=7, fontweight="bold", pad=4)
    ax.tick_params(axis="y", labelsize=6)
    ax.tick_params(axis="x", pad=2)

    bracket_top = max(label_tops) if label_tops else max(tops)
    if pvalues is not None and len(pvalues):
        metric_p = pvalues[pvalues["metric"] == metric].copy()
        pairs = [
            ("screening_best", 0, 1),
            ("optimized_best", 0, 2),
        ]
        y_span = max(bracket_top, 1.0)
        # Extra vertical gap between stacked brackets so p-values don't collide.
        step = max(0.12 * y_span, 0.95 if metric == "apd" else 1.8)
        tip = 0.22 * step
        y = bracket_top + 0.65 * step
        for key, x1, x2 in pairs:
            row = metric_p[metric_p["group_b_key"] == key]
            if row.empty:
                continue
            _draw_pvalue_bracket(ax, x1, x2, y, tip, str(row.iloc[0]["p_display"]))
            bracket_top = y + tip + 1.05 * step
            y = bracket_top + 0.35 * step

    ymax = max(tops) if tops else 1.0
    ymax = max(ymax, bracket_top)
    if metric == "apd":
        ymax = max(ymax * 1.08, TOLERANCE_PCT + 3.5)
    else:
        ymax = ymax * 1.08
    ax.set_ylim(0, ymax)
    return ymax


def _save_figure(fig: plt.Figure, name: str) -> None:
    import os

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    path = OUTPUT_DIR / f"{name}.png"
    fig.savefig(path, bbox_inches=None, pad_inches=0.12, dpi=300, format="png")
    print(f"  saved output/{path.name}")
    plt.close(fig)


def _draw_two_panel_figure(
    n9_summary: pd.DataFrame,
    ham_summary: pd.DataFrame,
    n9_meas: pd.DataFrame,
    ham_meas: pd.DataFrame,
    n9_pvalues: pd.DataFrame,
    ham_pvalues: pd.DataFrame,
    metric: str,
    name: str,
) -> None:
    setup_style()
    fig, axes = plt.subplots(1, 2, figsize=PANEL_FIGSIZE)
    fig.subplots_adjust(top=0.88, bottom=0.16, left=0.08, right=0.98, wspace=0.28)
    draw_metric_panel(
        axes[0], n9_summary, n9_meas, "North Robotics N9", "50 µL", metric,
        pvalues=n9_pvalues,
        show_tolerance=(metric == "apd"),
    )
    draw_metric_panel(
        axes[1], ham_summary, ham_meas, "STARlet", "100 µL", metric,
        pvalues=ham_pvalues,
        show_tolerance=(metric == "apd"),
    )
    _save_figure(fig, name)


def _draw_combined_figure(
    n9_summary: pd.DataFrame,
    ham_summary: pd.DataFrame,
    n9_meas: pd.DataFrame,
    ham_meas: pd.DataFrame,
    n9_pvalues: pd.DataFrame,
    ham_pvalues: pd.DataFrame,
) -> None:
    setup_style()
    fig, axes = plt.subplots(2, 2, figsize=COMBINED_FIGSIZE)
    fig.subplots_adjust(top=0.94, bottom=0.10, left=0.08, right=0.98, hspace=0.48, wspace=0.28)

    draw_metric_panel(axes[0, 0], n9_summary, n9_meas, "North Robotics N9", "50 µL", "apd", pvalues=n9_pvalues, show_tolerance=True, title_prefix="Absolute percentage deviation (N9, 50 µL)")
    draw_metric_panel(axes[0, 1], ham_summary, ham_meas, "STARlet", "100 µL", "apd", pvalues=ham_pvalues, show_tolerance=True, title_prefix="Absolute percentage deviation (STARlet, 100 µL)")
    draw_metric_panel(axes[1, 0], n9_summary, n9_meas, "North Robotics N9", "50 µL", "time", pvalues=n9_pvalues, title_prefix="Cycle time (N9, 50 µL)")
    draw_metric_panel(axes[1, 1], ham_summary, ham_meas, "STARlet", "100 µL", "time", pvalues=ham_pvalues, title_prefix="Cycle time (STARlet, 100 µL)")

    _save_figure(fig, f"{FIGURE_NAME}_combined")


def _cleanup_output() -> None:
    if not OUTPUT_DIR.exists():
        return
    for path in OUTPUT_DIR.iterdir():
        if path.is_file() and path.name not in KEEP_OUTPUTS:
            path.unlink()
            print(f"  removed output/{path.name}")


def generate() -> None:
    print("Section 4 — Water default vs optimized")

    n9_groups = load_n9_water_50ul()
    ham_groups = load_hamilton_water_100ul()
    n9_summary = build_summary_table("N9", 50.0, n9_groups)
    ham_summary = build_summary_table("Hamilton", 100.0, ham_groups)
    n9_meas = build_measurement_export("N9", 50.0, n9_groups)
    ham_meas = build_measurement_export("Hamilton", 100.0, ham_groups)
    improvement_df = build_improvement_table(pd.concat([n9_summary, ham_summary], ignore_index=True))
    n9_pvalues = build_pvalue_table("N9", 50.0, n9_groups)
    ham_pvalues = build_pvalue_table("Hamilton", 100.0, ham_groups)
    pvalue_df = pd.concat([n9_pvalues, ham_pvalues], ignore_index=True)

    save_data(
        {
            "summary": pd.concat([n9_summary, ham_summary], ignore_index=True),
            "measurements": pd.concat([n9_meas, ham_meas], ignore_index=True),
            "improvement": improvement_df,
            "pvalues": pvalue_df,
        },
        DATA_DIR,
        FIGURE_NAME,
    )

    _draw_two_panel_figure(n9_summary, ham_summary, n9_meas, ham_meas, n9_pvalues, ham_pvalues, "apd", FIGURE_NAME)
    _draw_two_panel_figure(n9_summary, ham_summary, n9_meas, ham_meas, n9_pvalues, ham_pvalues, "time", f"{FIGURE_NAME}_time")
    _draw_combined_figure(n9_summary, ham_summary, n9_meas, ham_meas, n9_pvalues, ham_pvalues)
    _cleanup_output()

    print("Done.")
    print(improvement_df.to_string(index=False, float_format=lambda v: f"{v:.2g}"))
    print()
    print(pvalue_df[["device", "metric", "comparison", "n_a", "n_b", "p_display"]].to_string(index=False))


if __name__ == "__main__":
    generate()
