# Data and figure code: resource-efficient calibration of liquid handlers

Summary tables, measurement data and figure scripts for the manuscript
"Resource-efficient calibration of liquid-handlers for viscous and non-aqueous fluids".

Two platforms were calibrated: a North Robotics N9 (50 µL target) and a Hamilton
Microlab STARlet (100 µL target). Three search strategies were compared on the N9:
Sobol screening (S), Sobol followed by Bayesian optimization (SB), and the
tool-augmented workflow (SBT).

## Contents

The package is ordered from summaries to individual transfers.

| Folder | Files | Rows | Contents |
|---|---|---|---|
| `si_tables` | 12 | 240 | Source tables of Supporting Information Tables S1-S14, including the S / SB / SBT comparison for every liquid (Table S7). |
| `data/n9/protocols` | 4 | 52 | Reported N9 protocols (Table 2A), selected settings of each campaign, baseline settings, two-point validation results. |
| `data/n9/trial_summaries` | 20 | 682 | One row per trial: 18 campaigns (six liquids x S, SB, SBT), the common baseline and the two-point volume-validation sessions. |
| `data/n9/measurements` | 20 | 1,984 | Every N9 transfer of the same campaigns, one row per transfer. |
| `data/starlet/trial_summaries` | 6 | 164 | One row per trial for the STARlet runs plotted in the manuscript. |
| `data/starlet/measurements` | 6 | 267 | Every STARlet transfer of the same runs; the three 9 June 2026 runs are also the source of Table S12. |
| `data/operator_benchmark` | 4 | 2,326 | Manual-pipetting benchmark: plate-reader absorbance for ten operators and for the robots, standard curves, CV statistics. |
| `data/literature_context` | 3 | 18 | Viscosity ranges and cut-offs drawn in Figure 1 (literature values, not measurements). |
| `figure_code` | | | Scripts that draw Figures 1 and 3-7 from the files above. |

`file_index.csv` lists every data file with its row count, a one-line description and
the figure or table that uses it. `DATA_DICTIONARY.md` explains the columns.

## File naming

- N9 campaigns: `<liquid>__<strategy>.csv`, with strategy `sobol_screening` (S),
  `sobol_bayesian` (SB) or `tool_augmented_bayesian` (SBT). Measurements and trial
  summaries of a campaign carry the same file name.
- STARlet runs: `<date>_<liquid>_<purpose>.csv`. Two screening runs have no recorded
  acquisition date and are named `undated_...`.

## Reproducing the figures

Python 3.11 or later with numpy, pandas, matplotlib, scipy, scikit-learn, shap and pillow.
Tested with Python 3.11.18, numpy 2.4.6, pandas 3.1.1, matplotlib 3.11.2,
scipy 1.17.1, scikit-learn 1.9.1, shap 0.51.0. These are the versions used to
check the scripts, not the versions installed on the instruments.

```text
python figure_code/panels/Figure_03/water_default_vs_optimized/generate_figure.py
python figure_code/assemble_manuscript_figures.py figures_out
```

Each panel script reads the CSV files under `data/` through
`figure_code/shared/data_tables.py` and writes a PNG to its own `output/` folder and the
plotted values to its own `data/` folder. `assemble_manuscript_figures.py` runs all
panel scripts and composes the 16 cm, 300 dpi manuscript figures.

| Figure | Script (under `figure_code/panels`) |
|---|---|
| 1 | `Figure_01/vendor_liquid_class_model` |
| 3A-D | `Figure_03/water_default_vs_optimized` |
| 3E-F | `Figure_03/water_shap_accuracy_compare` |
| 3G | `Figure_03/water_best_so_far` |
| 4A-D | `Figure_04/liquid_performance` |
| 4E | `Figure_04/optimal_parameters_radar` |
| 5A | `Figure_05/glycerol_best_so_far` |
| 5B | `Figure_05/glycerol_apd_vs_cv` |
| 5C | `Figure_05/glycerol_multi_objective_pareto` |
| 6 | `Figure_06/figure_06_combined` (panel A: `best_apd_by_condition`) |
| 7 | `Figure_07/figure_07_combined` (panels: `cross_volume_validation`, `session_drift`) |

Figure 2 is a schematic and has no data. Supporting Information Tables S5 and S6 are
computed from the same inputs as Figure 3A-D and Figure 3E-F.

## Notes

- **Alginate label.** The acquisition software recorded the 2% (w/v) sodium alginate
  solution under the legacy label `agar_water_4%`. The label is written here as
  `alginate_water_2%`; no measurement was changed.
- **Operator benchmark.** Operators are identified by number only; no participant
  attributes are included. Robot codes `r1` and `r5` are the North Robotics platform; `r2`
  and `r3` are the Hamilton STARlet. The derived columns (`vol_theor_calc`, `cv`) are
  given as exported from the absorbance analysis.
- **Overaspirate units.** `calibration_overaspirate_vol` is in mL in N9 files and in µL
  in STARlet files.
- **Record identifiers.** `record_id` is unique across the whole package.

The calibration software that produced these measurements is available at
https://github.com/AccelerationConsortium/dispense-rite.
