"""
CSV export for calibration campaigns.
Vendored here to avoid importing the full calibration_modular_v2 package.
"""

import logging
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


class CleanCSVExporter:
    def __init__(self, output_dir: str, liquid: str = ""):
        self.output_dir = Path(output_dir)
        self.liquid = liquid

    def export_all_data(
        self,
        trial_results: List[Dict],
        optimal_conditions: List[Dict],
        raw_measurements: List[Dict],
    ) -> None:
        if trial_results:
            self._export_trial_results(trial_results)
        if optimal_conditions:
            self._export_optimal_conditions(optimal_conditions)
        if raw_measurements:
            self._export_raw_measurements(raw_measurements)

    def _export_trial_results(self, trial_results: List[Dict]) -> None:
        rows = []
        for trial in trial_results:
            target_vol_ml = trial.get("target_volume_ml", 0)
            measured_vol_ml = trial.get("analysis", {}).get("mean_volume_ml", 0)
            row = {
                "trial_id": trial.get("trial_id", ""),
                "strategy": trial.get("strategy", "optimization"),
                "liquid": trial.get("liquid", "water"),
                "volume_target_ml": target_vol_ml,
                "volume_target_ul": target_vol_ml * 1000,
                "volume_measured_ml": measured_vol_ml,
                "volume_measured_ul": measured_vol_ml * 1000,
                "deviation_pct": trial.get("analysis", {}).get("absolute_deviation_pct", 0),
                "precision_cv_pct": trial.get("analysis", {}).get("cv_volume_pct", 0),
                "duration_mean_s": trial.get("analysis", {}).get("mean_duration_s", 0),
                "composite_score": trial.get("composite_score", 0),
                "quality_overall": trial.get("quality", {}).get("overall_quality", ""),
                "measurement_count": len(trial.get("measurements", [])),
            }
            quality = trial.get("quality", {})
            row.update(
                {
                    "meets_accuracy_threshold": quality.get("accuracy_good", False),
                    "meets_precision_threshold": quality.get("precision_good", False),
                }
            )
            row.update(self._flatten_parameters(trial.get("parameters", {})))
            tolerances = trial.get("tolerances_used", {})
            if tolerances:
                row.update(
                    {
                        "tolerance_accuracy_pct": tolerances.get("accuracy_tolerance_pct", 0),
                        "tolerance_precision_pct": tolerances.get("precision_tolerance_pct", 0),
                    }
                )
            rows.append(row)
        pd.DataFrame(rows).to_csv(self.output_dir / "trial_results.csv", index=False)

    def _export_optimal_conditions(self, optimal_conditions: List[Dict]) -> None:
        rows = []
        for condition in optimal_conditions:
            target_vol_ul = condition.get("volume_ul", 0)
            measured_vol_ul = condition.get("measured_volume_ul", 0)
            row = {
                "volume_target_ml": target_vol_ul / 1000,
                "volume_target_ul": target_vol_ul,
                "volume_measured_ml": measured_vol_ul / 1000,
                "volume_measured_ul": measured_vol_ul,
                "deviation_pct": condition.get("deviation_pct", 0),
                "precision_cv_pct": condition.get("cv_pct", 0),
                "duration_s": condition.get("time_s", 0),
                "trials_count": condition.get("trials_used", 0),
                "status": condition.get("status", ""),
                "measurement_count": condition.get("measurements_count", 0),
            }
            row.update(self._flatten_parameters(condition.get("parameters", {})))
            rows.append(row)
        filename = f"optimal_conditions_{self.liquid}.csv" if self.liquid else "optimal_conditions.csv"
        pd.DataFrame(rows).to_csv(self.output_dir / filename, index=False)

    def _export_raw_measurements(self, raw_measurements: List[Dict]) -> None:
        rows = []
        for measurement in raw_measurements:
            target_vol_ml = measurement.get("target_volume_ml", 0)
            measured_vol_ml = measurement.get("measured_volume_ml", measurement.get("actual_volume_ml", 0))
            row = {
                "measurement_id": measurement.get("measurement_id", ""),
                "trial_id": measurement.get("trial_id", ""),
                "strategy": measurement.get("strategy", "optimization"),
                "liquid": measurement.get("liquid", "water"),
                "volume_target_ml": target_vol_ml,
                "volume_target_ul": target_vol_ml * 1000,
                "volume_measured_ml": measured_vol_ml,
                "volume_measured_ul": measured_vol_ml * 1000,
                "duration_s": measurement.get("duration_s", 0),
                "timestamp": measurement.get("timestamp", ""),
                "replicate_id": measurement.get("replicate_id", ""),
            }
            if target_vol_ml > 0:
                row["deviation_individual_pct"] = abs(measured_vol_ml - target_vol_ml) / target_vol_ml * 100
            else:
                row["deviation_individual_pct"] = 0
            row.update(self._flatten_parameters(measurement.get("parameters", {})))
            metadata = measurement.get("metadata", {})
            if isinstance(metadata, dict):
                for key, value in metadata.items():
                    if key in ("source", "original_index", "replicate", "start_time", "end_time") and isinstance(
                        value, (str, int, float, bool)
                    ):
                        row[f"metadata_{key}"] = value
            rows.append(row)
        pd.DataFrame(rows).to_csv(self.output_dir / "raw_measurements.csv", index=False)

    def _flatten_parameters(self, parameters: Dict[str, Any]) -> Dict[str, Any]:
        flattened: Dict[str, Any] = {}
        if not isinstance(parameters, dict):
            return flattened

        def _flatten_recursive(obj: Any, prefix: str = "") -> None:
            if isinstance(obj, dict):
                for key, value in obj.items():
                    new_key = f"{prefix}_{key}" if prefix else key
                    if isinstance(value, dict):
                        _flatten_recursive(value, new_key)
                    elif isinstance(value, (int, float, str, bool, type(None))):
                        if hasattr(value, "item"):
                            value = value.item()
                        flattened[new_key] = value
                    elif isinstance(value, (list, tuple)) and len(value) > 0:
                        if all(isinstance(x, (int, float)) for x in value):
                            flattened[f"{new_key}_mean"] = np.mean(value)
                            if len(value) > 1:
                                flattened[f"{new_key}_std"] = np.std(value)
            elif isinstance(obj, (int, float, str, bool, type(None))):
                if hasattr(obj, "item"):
                    obj = obj.item()
                flattened[prefix if prefix else "value"] = obj

        _flatten_recursive(parameters)
        return flattened

    def create_experiment_summary(self, trial_results: List[Dict], optimal_conditions: List[Dict]) -> None:
        if not optimal_conditions:
            return
        summary_data = {
            "experiment_timestamp": pd.Timestamp.now().isoformat(),
            "total_trials": len(trial_results),
            "volumes_calibrated": len(optimal_conditions),
            "mean_deviation_pct": np.mean([c.get("deviation_pct", 0) for c in optimal_conditions]),
            "best_deviation_pct": np.min([c.get("deviation_pct", 100) for c in optimal_conditions]),
            "worst_deviation_pct": np.max([c.get("deviation_pct", 0) for c in optimal_conditions]),
            "mean_cv_pct": np.mean([c.get("cv_pct", 0) for c in optimal_conditions]),
            "mean_time_s": np.mean([c.get("time_s", 0) for c in optimal_conditions]),
            "total_measurements": sum([c.get("measurements_count", 0) for c in optimal_conditions]),
            "successful_volumes": len([c for c in optimal_conditions if c.get("deviation_pct", 100) <= 10]),
            "efficiency_trials_per_volume": len(trial_results) / len(optimal_conditions) if optimal_conditions else 0,
        }
        for i, condition in enumerate(optimal_conditions):
            vol_ul = condition.get("volume_ul", 0)
            summary_data[f"volume_{i+1}_ul"] = vol_ul
            summary_data[f"volume_{i+1}_deviation_pct"] = condition.get("deviation_pct", 0)
            summary_data[f"volume_{i+1}_trials"] = condition.get("trials_used", 0)
        pd.DataFrame([summary_data]).to_csv(self.output_dir / "experiment_summary.csv", index=False)


def export_clean_csvs(
    trial_results: List[Dict],
    optimal_conditions: List[Dict],
    raw_measurements: List[Dict],
    output_dir: str,
    liquid: str = "",
) -> None:
    exporter = CleanCSVExporter(output_dir, liquid=liquid)
    exporter.export_all_data(trial_results, optimal_conditions, raw_measurements)
    exporter.create_experiment_summary(trial_results, optimal_conditions)
