# Hospital THz Air-Gap Early Prediction

This folder contains the hospital-data follow-up experiment for THz air-gap detection and early scan stopping.

The original pilot in this repository used a small perimeter-scan LSTM dataset. This update moves to hospital scans with manual review labels, fixed zigzag scan prefixes, 2D surface interpolation, and line-by-line binary early prediction.

Raw hospital `.npz` files, photos, endoscope images, and full surface tensors are **not included** in this repository.

## Goal

The practical robot question is not just:

```text
Where is the air gap?
```

It is closer to:

```text
After each completed scan line, are we confident enough that contact is good,
or should the scan continue / be checked / be adjusted?
```

For now the robust target is binary:

```text
good_contact vs any_gap
```

Full 11-class localization is not reliable yet because the non-good classes are too sparse.

## Manual Label Interpretation

The manual review found several cases that look air-gap-like in THz features but are not necessarily correctable by rotating the probe:

- scars or skin lesions
- dry or irregular skin
- small visually visible gaps that are too local to correct by rotation
- naturally non-flat contact surfaces
- internal/central low-contact regions that are not edge air gaps

For this first training pass:

- `good_contact_scar` is mapped to `good_contact`
- `manual_artifact_type=scar` preserves the scar/artifact information
- tiny or non-actionable air-gap-like cases manually marked as `good_contact` remain `good_contact`
- `excised_ROI` is excluded from training

This is intentional: the near-term robot policy should avoid rotating the probe for artifacts that rotation cannot fix.

## Fixed Pattern And Line-By-Line Prediction

A key correction was made after the first baseline:

Earlier results used only selected prefixes such as 1/2/4/8 lines. The final fixed-pattern evaluation now uses all prefixes:

```text
measured_first_1_lines
measured_first_2_lines
...
measured_first_22_lines
```

These inputs are extracted only from the actually measured first `N` zigzag scan lines, not from a full-scan surface. That makes them the relevant estimate for early stopping.

For each `N`, a separate binary model is trained and evaluated. At inference time, after line `N` is completed, the line-`N` model can output:

```text
P(good_contact)
P(any_gap)
confidence
```

The helper script is:

```bash
python3 hospital_airgap/scripts/predict_line_progression.py \
  path/to/sample_surface_patterns.npz \
  --model-dir hospital_airgap/models/linear_stats_by_line
```

The table below reports the best model observed for each line prefix. The packaged deployable baseline is the lightweight `linear_stats_by_line` model set because it gives one small, fixed-dimensional stats model for every line count from 1 to 22.

## Surface And Pattern Generation

The script:

```text
hospital_airgap/scripts/build_surface_patterns.py
```

creates:

- interpolated 2D THz feature surfaces
- arbitrary grid patterns such as `pattern_grid_16`
- measured fixed-pattern line prefixes such as `measured_first_14_lines`

Default features:

```text
p2p
peak_amp
peak_delay
energy
amp_rmse
phase_rmse
```

`air_flag` and `air_score` are intentionally excluded by default because they are derived from the old rule-based detector and would leak detector-like information into the ML model.

## Strict Fixed-Pattern Binary Results

Evaluation uses 5-fold grouped cross-validation, grouped by date/patient to reduce leakage between ROI/control scans from the same patient.

Best line-by-line binary result:

```text
line count: 14
model: linear
features: stats
accuracy: 0.841
balanced accuracy: 0.827
macro F1: 0.823
samples: 126
```

At 10 lines, performance is already close:

```text
line count: 10
model: linear
features: stats
accuracy: 0.803
balanced accuracy: 0.800
macro F1: 0.788
samples: 127
```

Line-by-line best results:

| Lines scanned | Best model | Features | Samples | Accuracy | Balanced accuracy | Macro F1 |
|---:|---|---|---:|---:|---:|---:|
| 1 | mlp | raw | 127 | 0.787 | 0.743 | 0.752 |
| 2 | mlp | raw | 127 | 0.803 | 0.766 | 0.773 |
| 3 | linear | stats | 127 | 0.803 | 0.789 | 0.784 |
| 4 | linear | stats | 127 | 0.780 | 0.777 | 0.764 |
| 5 | linear | stats | 127 | 0.772 | 0.771 | 0.756 |
| 6 | linear | stats | 127 | 0.780 | 0.777 | 0.764 |
| 7 | mlp | raw | 127 | 0.811 | 0.783 | 0.787 |
| 8 | mlp | raw | 127 | 0.811 | 0.778 | 0.784 |
| 9 | linear | stats | 127 | 0.787 | 0.794 | 0.775 |
| 10 | linear | stats | 127 | 0.803 | 0.800 | 0.788 |
| 11 | mlp | raw | 127 | 0.835 | 0.807 | 0.812 |
| 12 | linear | stats | 127 | 0.772 | 0.782 | 0.760 |
| 13 | linear | raw | 126 | 0.778 | 0.774 | 0.760 |
| 14 | linear | stats | 126 | 0.841 | 0.827 | 0.823 |
| 15 | linear | stats | 126 | 0.802 | 0.804 | 0.787 |
| 16 | linear | stats | 126 | 0.817 | 0.804 | 0.798 |
| 17 | linear | stats | 125 | 0.816 | 0.826 | 0.803 |
| 18 | mlp | stats | 125 | 0.824 | 0.825 | 0.809 |
| 19 | linear | stats | 125 | 0.816 | 0.826 | 0.803 |
| 20 | linear | stats | 125 | 0.800 | 0.807 | 0.786 |
| 21 | linear | stats | 125 | 0.792 | 0.795 | 0.776 |
| 22 | linear | stats | 125 | 0.792 | 0.789 | 0.774 |

## Current Conclusion

The data supports a first binary early-warning model:

```text
good_contact vs any_gap
```

The data does **not** yet support reliable 11-class robot direction control.

The next useful label improvement is to separate:

```text
actionable edge gap
non-actionable center/artifact/tiny gap
good contact
```

That target is more aligned with robot control than pure air-gap localization.

## Files

```text
scripts/
  curate_manual_grid11_labels.py
  build_surface_patterns.py
  train_surface_pattern_baselines.py
  predict_line_progression.py

results/
  measured_line_progression_best_binary.csv
  model_runs/*/metrics_summary.csv

models/
  linear_stats_by_line/model__binary__measured_first_1_lines__stats.pt
  ...
  linear_stats_by_line/model__binary__measured_first_22_lines__stats.pt
```
