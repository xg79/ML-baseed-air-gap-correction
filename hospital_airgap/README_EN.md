# Hospital THz Air-Gap Fixed 8-Line Zigzag Experiment

This folder contains the hospital-data follow-up experiment for THz air-gap early prediction.

Raw hospital `.npz` files, photos, endoscope images, and full surface tensors are **not included** in this repository.

## Spatial GP Follow-Up

A leakage-controlled spatial Gaussian-process baseline has now been evaluated on
the same 127 scans. It uses only completed measured lines, predicts the remaining
measured lines, and holds out complete acquisition dates.

Key result after eight lines:

```text
GP held-out-line RMSE:       0.221
linear interpolation RMSE:  0.225
gap recall:                  93.0%
specificity:                 71.4%
balanced accuracy:           82.2%
```

The GP is useful mainly for continuous field reconstruction and uncertainty-aware
scan continuation. Current exact 3x3 localization is only 56.4% across all
non-global gaps, so an 11-class output is exploratory and is not ready for robot
direction control.

Full bilingual summaries:

- [Spatial GP baseline (English)](results/GP_SPATIAL_BASELINE_EN.md)
- [空间 GP 基线（中文）](results/GP_SPATIAL_BASELINE_ZH.md)

## Corrected Goal

The intended workflow is:

1. Use the full hospital THz scan to build an interpolated 2D feature surface.
2. Define a fixed 8-line zigzag scan pattern on that surface.
3. Extract prefixes after line 1, line 2, ..., line 8.
4. Predict after each completed pattern line whether the scan is likely:

```text
good_contact
any_gap
```

This is different from using the original hospital scan's 22 measured lines. The earlier 22-line measured progression was a diagnostic run, not the intended fixed-pattern experiment.

## Manual Label Interpretation

Manual review found several air-gap-like cases that are not necessarily correctable by rotating the probe:

- scars or skin lesions
- dry or irregular skin
- very small visible gaps
- naturally non-flat skin contact
- internal/central low-contact regions rather than edge gaps

For this first training pass:

- `good_contact_scar` is mapped to `good_contact`
- `manual_artifact_type=scar` preserves the scar/artifact information
- manually accepted tiny/non-actionable gaps remain `good_contact`
- `excised_ROI` is excluded from training

The near-term robot policy should avoid rotating the probe for artifacts that rotation cannot fix.

## Fixed 8-Line Pattern

Generated input keys:

```text
pattern_zigzag8_first_1_lines
pattern_zigzag8_first_2_lines
...
pattern_zigzag8_first_8_lines
```

Each input is sampled from the interpolated 2D surface using the same fixed 8-line zigzag geometry. At deployment, the robot should scan the same fixed pattern and evaluate after each completed line.

Line-by-line inference:

```bash
python3 hospital_airgap/scripts/predict_line_progression.py \
  path/to/sample_surface_patterns.npz \
  --model-dir hospital_airgap/models/zigzag8_linear_stats_by_line
```

## Results

Evaluation uses 5-fold grouped cross-validation, grouped by date/patient to reduce leakage between ROI/control scans from the same patient.

Best result:

```text
prefix line count: 6 / 8
model: linear
features: stats
samples: 127
accuracy: 0.826772
balanced accuracy: 0.817968
macro F1: 0.810705
```

Confusion matrix:

```text
good_contact: 71 correct, 13 predicted as any_gap
any_gap: 34 correct, 9 predicted as good_contact
```

Progression:

| Lines scanned | Best model | Features | Samples | Accuracy | Balanced accuracy | Macro F1 |
|---:|---|---|---:|---:|---:|---:|
| 1 | mlp | raw | 127 | 0.795 | 0.754 | 0.763 |
| 2 | linear | stats | 127 | 0.756 | 0.759 | 0.741 |
| 3 | linear | stats | 127 | 0.803 | 0.794 | 0.786 |
| 4 | linear | stats | 127 | 0.787 | 0.788 | 0.773 |
| 5 | mlp | stats | 127 | 0.811 | 0.795 | 0.791 |
| 6 | linear | stats | 127 | 0.827 | 0.818 | 0.811 |
| 7 | mlp | stats | 127 | 0.803 | 0.800 | 0.788 |
| 8 | linear | stats | 127 | 0.803 | 0.794 | 0.786 |

Full metrics:

```text
hospital_airgap/results/surface_zigzag8_progression_best_binary.csv
hospital_airgap/results/model_runs/surface_zigzag8_progression_linear_binary/metrics_summary.csv
hospital_airgap/results/model_runs/surface_zigzag8_progression_mlp_binary/metrics_summary.csv
```

## Current Conclusion

The current data supports a first binary early-warning model:

```text
good_contact vs any_gap
```

It does **not** yet support reliable 11-class localization or direct robot rotation direction control.

The next useful labeling target is:

```text
actionable edge gap
non-actionable center/artifact/tiny gap
good contact
```

This target is better aligned with robot control than pure air-gap localization.

## Files

```text
scripts/
  curate_manual_grid11_labels.py
  build_surface_patterns.py
  train_surface_pattern_baselines.py
  predict_line_progression.py
  evaluate_spatial_gp.py

results/
  surface_zigzag8_progression_best_binary.csv
  model_runs/*/metrics_summary.csv

models/
  zigzag8_linear_stats_by_line/model__binary__pattern_zigzag8_first_1_lines__stats.pt
  ...
  zigzag8_linear_stats_by_line/model__binary__pattern_zigzag8_first_8_lines__stats.pt
```
