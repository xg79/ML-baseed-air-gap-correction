# Training Baseline Results

## Correction

The intended robot experiment is the surface-derived fixed 8-line zigzag pattern:

```text
pattern_zigzag8_first_1_lines
...
pattern_zigzag8_first_8_lines
```

That corrected result is summarized in:

```text
analysis/hospital_data/SURFACE_ZIGZAG8_BASELINE_RESULTS.md
analysis/hospital_data/surface_zigzag8_progression_best_binary.csv
```

The earlier `measured_first_1_lines ... measured_first_22_lines` experiment used the original hospital scan line order. It is useful as a diagnostic, but it is not the intended fixed 8-line pattern.

## Data

Training labels:

```text
analysis/hospital_data/hospital_training_labels_grid11_curated.csv
```

Surface / pattern inputs:

```text
data/hospital_processed/surface_patterns/*_surface_patterns.npz
analysis/hospital_data/surface_pattern_index.csv
```

Total training samples:

```text
127
```

Binary class distribution:

```text
good_contact: 84
any_gap: 43
```

Full label distribution:

```text
good_contact: 84
middle_left_gap: 20
bottom_left_gap: 7
global_gap: 4
bottom_center_gap: 4
top_left_gap: 3
top_right_gap: 2
middle_right_gap: 2
middle_center_gap: 1
```

Evaluation used 5-fold grouped cross-validation, grouped by date/patient to reduce leakage between ROI/control samples from the same patient.

## Best Results

## Fixed-Pattern Line Progression Update

The final early-stopping evaluation uses the fixed measured zigzag prefixes:

```text
measured_first_1_lines
measured_first_2_lines
...
measured_first_22_lines
```

These are extracted only from the actually measured first N scan lines. This is the relevant evaluation for "predict after each completed line".

Best strict line-by-line binary result:

```text
line count: 14
model: linear
features: stats
accuracy: 0.841270
balanced accuracy: 0.827381
macro F1: 0.823480
samples: 126
```

At 10 lines:

```text
line count: 10
model: linear
features: stats
accuracy: 0.803150
balanced accuracy: 0.800111
macro F1: 0.787952
samples: 127
```

The full line-by-line summary is:

```text
analysis/hospital_data/measured_line_progression_best_binary.csv
```

### Binary: `good_contact` vs `any_gap`

Best full-surface / arbitrary-pattern result:

```text
model: linear
input: pattern_grid_16 stats
accuracy: 0.834646
balanced accuracy: 0.835271
macro F1: 0.821879
```

Confusion matrix:

```text
good_contact: 70 correct, 14 predicted as any_gap
any_gap: 36 correct, 7 predicted as good_contact
```

Best true early-scan result using only actually measured early lines:

```text
model: MLP
input: measured_first_8_lines
accuracy: 0.818898
balanced accuracy: 0.794989
macro F1: 0.796659
```

Confusion matrix:

```text
good_contact: 73 correct, 11 predicted as any_gap
any_gap: 31 correct, 12 predicted as good_contact
```

This is clearly better than the binary majority baseline:

```text
majority baseline accuracy: 0.661417
majority baseline balanced accuracy: 0.500000
```

### Three-Way: `good_contact`, `middle_left_gap`, `other_gap`

Best result:

```text
model: linear
input: pattern_first_2_lines
accuracy: 0.645669
balanced accuracy: 0.532229
macro F1: 0.524679
```

This is only weakly useful. The model detects some gap structure, but the minority classes are still too sparse.

### Coarse Direction

Best result:

```text
model: linear
input: pattern_grid_16
accuracy: 0.598425
balanced accuracy: 0.287302
macro F1: 0.285326
```

This is not reliable enough for robot direction control.

### Full 11-Class

Best result:

```text
model: linear
input: pattern_first_1_lines
accuracy: 0.503937
balanced accuracy: 0.202381
macro F1: 0.183501
```

This is not usable yet. Several classes have fewer than 5 examples, so the model mostly learns the majority class and does not learn stable location labels.

## Important Distinction

There are two kinds of pattern inputs:

```text
pattern_first_N_lines
```

These are sampled from the full interpolated surface. They are useful for simulating arbitrary pattern extraction from a complete surface, but they can be optimistic for early prediction because the surface was built from the full scan.

```text
measured_first_N_lines
```

These are extracted only from the actually measured first N scan lines. These are the better estimate for whether scanning can stop early.

## Practical Conclusion

The current dataset is good enough to start a binary early-warning model:

```text
good_contact vs any_gap
```

The current dataset is not enough for robust 11-class air-gap localization or robot rotation direction control.

For robot integration, the best near-term target is:

```text
Predict whether the current scan is likely good enough or needs further checking / adjustment.
```

For directional correction, more labeled non-good examples are needed, especially:

```text
right_gap
top_gap
bottom_gap
global_gap
center / non-actionable gap
```

## Output Runs

```text
analysis/hospital_data/model_runs/surface_baseline_first/
analysis/hospital_data/model_runs/surface_baseline_mlp_selected/
analysis/hospital_data/model_runs/measured_early_line_baseline/
analysis/hospital_data/model_runs/measured_early_line_mlp_binary/
```

Best deployable-style binary early model from this run:

```text
analysis/hospital_data/model_runs/measured_early_line_mlp_binary/model__binary__measured_first_8_lines.pt
```

Best full-surface binary model:

```text
analysis/hospital_data/model_runs/surface_baseline_first/model__binary__pattern_grid_16__stats.pt
```
