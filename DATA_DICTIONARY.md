# Data dictionary

## Keys

- `record_id`: unique identifier of a row. Each record is stored once in the package.
- `campaign`: the run a record belongs to. N9 campaigns are named `<liquid>_<S|SB|SBT>`;
  the common baseline and the two-point sessions have their own labels. STARlet runs
  keep the name of their acquisition export.
- `trial_id`: trial number within a campaign (`trial_1`, `trial_2`, ...). Trial numbers
  restart in every campaign and are not unique across campaigns.
- `measurement_id`: acquisition identifier of a transfer, when the export recorded one.
- `replicate_id`, `replicate_num`, `metadata_replicate`: replicate counters as exported.
  Some exports report `replicate_id = 1` for every row; use `record_id` for uniqueness.
- `strategy`: phase that proposed the trial (`screening`, `optimization`, `baseline`,
  ...), as recorded by the calibration software.

Measurement files hold one row per transfer. Trial-summary files hold one row per
trial and summarize those transfers; they are not additional measurements.

## Values and units

| Column or group | Meaning |
|---|---|
| `volume_target_ul`, `volume_measured_ul` | Target and gravimetrically measured transfer volume, µL. |
| `volume_target_ml`, `volume_measured_ml` | The same volumes in mL, as exported. |
| `duration_s`, `duration_mean_s` | Cycle time of one transfer, or its mean over a trial, s. |
| `deviation_individual_pct`, `deviation_pct` | Percentage deviation from target. The sign convention differs between exports; take the absolute value for APD. |
| `precision_cv_pct` | Coefficient of variation of a trial, %. |
| `calibration_overaspirate_vol` | Overaspirate volume. mL in N9 files, µL in STARlet files. |
| `hardware_parameters_*` | Instrument settings of the transfer, in the units of the instrument-control software; see Supporting Information Tables S2 (N9) and S3 (STARlet). |
| `timestamp`, `metadata_start_time`, `metadata_end_time` | Acquisition times as exported: Unix seconds in most files, date-time strings in some. No time zone was applied. |
| `env_sht_temp_c`, `env_sht_rh`, `env_bmp_pa` | Ambient temperature (°C), relative humidity (%) and pressure (Pa) matched to the transfer. |
| `env_timestamp`, `env_time_delta_min`, `env_within_30min` | Time of the matched environmental reading, its distance from the transfer in minutes, and whether that distance is within 30 min. |
| `point`, `overaspirate_uL`, `label`, `vial_name`, `density_g_mL` | Two-point session and baseline files: step of the procedure (`point_1`, `point_2`, `point_3_validation`), overaspirate used (µL), run label, source vial and the density used to convert mass to volume (g/mL). |
| `source` (STARlet default-vs-optimized files) | `hamilton` = vendor default protocol, `opt` = optimized protocol. |

## Operator benchmark

| Column | Meaning |
|---|---|
| `id` | Operator number (1-10) or robot code (`r1`, `r5`: North Robotics; `r2`, `r3`: Hamilton STARlet). |
| `run` | Session number. |
| `solvent`, `dye`, `target_volume` | Liquid, dye-containing (`True`) or blank well, target volume in µL. |
| `well_row`, `well_column` | Position on the 96-well plate. |
| `value` | Plate-reader absorbance. |
| `time`, `time_seconds`, `comments` | Session duration and session notes. |
| `intercept`, `slope`, `r_squared`, `pearson_cor` | Standard-curve fit of absorbance against volume. |
| `vol_theor_calc`, `cv` | Volume derived from absorbance and the CV of the replicate group, as exported. |

## Changes made when preparing this package

- Columns with no values in any file of a folder were removed.
- `source_folder` was removed: it repeated `campaign`.
- Seven STARlet parameter columns stored under two names in the two screening files
  were kept once, under their `hardware_parameters_*` names.
- Three unnamed spreadsheet columns in `factory_default_baseline.csv` (hand-calculated
  deviations and means) were removed; the per-transfer deviation is in
  `deviation_individual_pct`.
- The label `agar_water_4%` was replaced by `alginate_water_2%`.
- Where an acquisition export carried more digits than the consolidated table, the
  exported digits were kept (528 cells; largest relative change 2e-14).
- The two undated STARlet screening files are ordered by `measurement_id`.
- Participant attributes, operator names and session logs were removed from the benchmark tables.
- No measurement was recomputed, averaged, imputed or removed as an outlier.
