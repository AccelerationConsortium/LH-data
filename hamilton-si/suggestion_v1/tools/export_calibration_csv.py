#!/usr/bin/env python3
"""
Export a suggestion_v1 campaign to Calibration Modular V2 CSV files.

Produces calibration CSV outputs:
  - trial_results.csv
  - raw_measurements.csv
  - optimal_conditions.csv (or optimal_conditions_<liquid>.csv)
  - experiment_summary.csv
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path
from typing import Any, Dict, List

_LH_OPT_ROOT = Path(__file__).resolve().parents[2]
if str(_LH_OPT_ROOT) not in sys.path:
    sys.path.insert(0, str(_LH_OPT_ROOT))

from sqlalchemy import text  # noqa: E402

from suggestion_v1.tools.calibration_csv_export import export_clean_csvs  # noqa: E402

from suggestion_v1.repository import SuggestionRepository  # noqa: E402
from suggestion_v1.service import SuggestionService  # noqa: E402
from suggestion_v1.strategies.calibration_modular_v2_like import CalibrationModularV2LikeStrategy  # noqa: E402


def _quality_from_eval(eval_row: Dict[str, Any]) -> Dict[str, Any]:
    abs_dev = eval_row.get("absolute_deviation_pct")
    cv_pct = eval_row.get("cv_volume_pct")
    tol = float(eval_row.get("tolerance_pct") or 10.0)
    prec_tol = float(eval_row.get("precision_tolerance_pct") or 5.0)
    accuracy_good = abs_dev is not None and abs_dev <= tol
    precision_good = cv_pct is not None and cv_pct <= prec_tol
    if accuracy_good and precision_good:
        overall = "within_tolerance"
    elif accuracy_good or precision_good:
        overall = "partial_tolerance"
    else:
        overall = "outside_tolerance"
    return {
        "accuracy_good": accuracy_good,
        "precision_good": precision_good,
        "overall_quality": overall,
        "accuracy_tolerance_ul": tol * float(eval_row.get("target_volume_ul") or 0) / 100.0,
        "precision_tolerance_pct": prec_tol,
        "measured_accuracy_ul": float(eval_row.get("error_abs_ul") or 0),
        "measured_precision_pct": float(cv_pct or 0),
        "measured_time_s": float(eval_row.get("mean_elapsed_s") or 0),
    }


def _analyzed_by_replicate(detail: Dict[str, Any]) -> Dict[int, Dict[str, float]]:
    by_rep: Dict[int, Dict[str, float]] = {}
    for item in detail.get("analyzed_results", []):
        if not item.get("accepted", True):
            continue
        rep = int(item["replicate_index"])
        metric = str(item["metric"])
        if item.get("value") is None:
            continue
        by_rep.setdefault(rep, {})[metric] = float(item["value"])
    return by_rep


def build_calibration_export_payload(
    campaign: Dict[str, Any],
    details: List[Dict[str, Any]],
    *,
    liquid_name: str,
) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Map suggestion_v1 rows to Calibration Modular V2 export dicts."""
    strategy = CalibrationModularV2LikeStrategy()
    override_config = dict(campaign.get("override_config") or {})
    state = dict(campaign.get("state_json") or {})

    trial_results: List[Dict[str, Any]] = []
    raw_measurements: List[Dict[str, Any]] = []

    stage_order = {
        "screening": 0,
        "calibration": 1,
        "inherited_check": 2,
        "first_target_finalize": 3,
        "bayesian": 4,
    }
    sorted_details = sorted(
        details,
        key=lambda item: (
            stage_order.get(str(item.get("stage_name") or ""), 99),
            int(item.get("stage_round") or 0),
            int(item.get("suggestion_id") or 0),
        ),
    )

    for trial_index, detail in enumerate(sorted_details, start=1):
        target_ul = float(
            detail.get("target_volume_ul")
            or (detail.get("fixed_context") or {}).get("target_volume_ul")
            or state.get("current_target_volume_ul")
            or 0.0
        )
        target_ml = target_ul / 1000.0
        eval_row = strategy._candidate_eval(detail, target_ul, override_config)  # noqa: SLF001
        mean_volume_ul = eval_row.get("mean_volume_ul")
        mean_volume_ml = (float(mean_volume_ul) / 1000.0) if mean_volume_ul is not None else 0.0

        measurements: List[Dict[str, Any]] = []
        by_rep = _analyzed_by_replicate(detail)
        for replicate_index in sorted(by_rep):
            metrics = by_rep[replicate_index]
            volume_ul = metrics.get("volume_ul")
            elapsed_s = metrics.get("elapsed_s", 0.0)
            measured_ml = (float(volume_ul) / 1000.0) if volume_ul is not None else 0.0
            measurement = {
                "measurement_id": f"s{detail['suggestion_id']}_r{replicate_index}",
                "parameters": dict(detail.get("params") or {}),
                "target_volume_ml": target_ml,
                "measured_volume_ml": measured_ml,
                "duration_s": float(elapsed_s or 0.0),
                "replicate_id": replicate_index,
                "metadata": {
                    "source": "suggestion_v1",
                    "suggestion_id": detail["suggestion_id"],
                    "stage_name": detail.get("stage_name"),
                    "stage_round": detail.get("stage_round"),
                },
            }
            measurements.append(measurement)
            raw_measurements.append(
                {
                    **measurement,
                    "trial_id": f"trial_{trial_index}",
                    "strategy": str(detail.get("stage_name") or "optimization"),
                    "liquid": liquid_name,
                }
            )

        trial_results.append(
            {
                "trial_id": f"trial_{trial_index}",
                "target_volume_ml": target_ml,
                "strategy": str(detail.get("stage_name") or "optimization"),
                "liquid": liquid_name,
                "parameters": dict(detail.get("params") or {}),
                "analysis": {
                    "mean_volume_ml": mean_volume_ml,
                    "absolute_deviation_pct": float(eval_row.get("absolute_deviation_pct") or 0),
                    "cv_volume_pct": float(eval_row.get("cv_volume_pct") or 0),
                    "mean_duration_s": float(eval_row.get("mean_elapsed_s") or 0),
                },
                "quality": _quality_from_eval(eval_row),
                "composite_score": float(eval_row.get("composite_score") or 0),
                "tolerances_used": {
                    "accuracy_tolerance_pct": float(eval_row.get("tolerance_pct") or 0),
                    "precision_tolerance_pct": float(eval_row.get("precision_tolerance_pct") or 0),
                },
                "measurements": measurements,
            }
        )

    optimal_conditions: List[Dict[str, Any]] = []
    best_by_target = dict(state.get("best_candidates_by_target") or {})
    if not best_by_target and state.get("best_candidate"):
        best = dict(state["best_candidate"])
        key = str(best.get("target_index", 0))
        best_by_target = {key: best}

    for _key, candidate in sorted(best_by_target.items(), key=lambda item: int(item[0]) if str(item[0]).isdigit() else 0):
        target_ul = float(candidate.get("target_volume_ul") or 0)
        mean_volume_ul = candidate.get("mean_volume_ul")
        optimal_conditions.append(
            {
                "volume_ul": target_ul,
                "measured_volume_ul": float(mean_volume_ul) if mean_volume_ul is not None else 0.0,
                "deviation_pct": float(candidate.get("absolute_deviation_pct") or 0),
                "cv_pct": float(candidate.get("cv_volume_pct") or 0),
                "time_s": float(candidate.get("mean_elapsed_s") or 0),
                "trials_used": 1,
                "measurements_count": int(candidate.get("replicate_count") or 0),
                "status": "success" if candidate.get("successful") else "partial_success",
                "parameters": dict(candidate.get("params") or {}),
            }
        )

    return trial_results, optimal_conditions, raw_measurements


def _liquid_name(repo: SuggestionRepository, campaign: Dict[str, Any]) -> str:
    sql = text("SELECT name FROM liquids WHERE liquid_id = :liquid_id")
    with repo.engine.begin() as conn:
        row = conn.execute(sql, {"liquid_id": campaign["liquid_id"]}).mappings().first()
    if row and row.get("name"):
        return str(row["name"])
    meta = campaign.get("metadata_json") or {}
    return str(meta.get("config_liquid") or "unknown")


def export_campaign_csv(campaign_id: int, output_dir: Path) -> Path:
    service = SuggestionService()
    campaign = service.get_campaign(campaign_id)
    details = service._campaign_suggestion_details(campaign_id)  # noqa: SLF001
    liquid_name = _liquid_name(service.repository, campaign)

    trial_results, optimal_conditions, raw_measurements = build_calibration_export_payload(
        campaign,
        details,
        liquid_name=liquid_name,
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    export_clean_csvs(
        trial_results,
        optimal_conditions,
        raw_measurements,
        str(output_dir),
        liquid=liquid_name,
    )
    return output_dir


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign_id", type=int, help="opt_v2 campaign_id to export")
    parser.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        default=None,
        help="Output directory (default: suggestion_v1/export/campaign_<id>)",
    )
    args = parser.parse_args()

    if args.output_dir is None:
        args.output_dir = _LH_OPT_ROOT / "suggestion_v1" / "export" / f"campaign_{args.campaign_id}"

    out = export_campaign_csv(args.campaign_id, args.output_dir)
    csv_files = sorted(out.glob("*.csv"))
    print(f"Exported campaign {args.campaign_id} to {out}")
    for path in csv_files:
        print(f"  - {path.name} ({path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
