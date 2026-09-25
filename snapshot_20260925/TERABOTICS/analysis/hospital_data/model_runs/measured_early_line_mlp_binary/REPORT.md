# Surface Pattern Baseline Training Report

Generated: 2026-07-08T17:39:54

## Setup

- Model: `mlp`
- Folds: `5` grouped by date/patient
- Epochs per fold: `450`
- Final model epochs: `650`
- Device: `cuda`

## Results

| task | input | stats | samples | classes | accuracy | balanced accuracy | macro F1 |
|---|---|---:|---:|---:|---:|---:|---:|
| binary | measured_first_8_lines | false | 127 | 2 | 0.818898 | 0.794989 | 0.796659 |
| binary | measured_first_8_lines | true | 127 | 2 | 0.771654 | 0.742248 | 0.743613 |
| binary | measured_first_2_lines | false | 127 | 2 | 0.771654 | 0.736573 | 0.740506 |
| binary | measured_first_4_lines | false | 127 | 2 | 0.771654 | 0.736573 | 0.740506 |
| binary | measured_first_2_lines | true | 127 | 2 | 0.771654 | 0.730897 | 0.737173 |
| binary | measured_first_4_lines | true | 127 | 2 | 0.748031 | 0.724391 | 0.721796 |

## Notes

- These are first-pass baselines, not final robot-policy metrics.
- The split is grouped by date/patient to reduce ROI/control leakage from the same patient.
- Full 11-class performance is expected to be unstable because several classes have fewer than 5 examples.
- `pattern_first_N_lines` tests early-scan prediction. `pattern_grid_16` tests arbitrary pattern extraction from the interpolated surface.
