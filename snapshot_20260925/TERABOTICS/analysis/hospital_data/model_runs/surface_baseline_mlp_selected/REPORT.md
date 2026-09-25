# Surface Pattern Baseline Training Report

Generated: 2026-07-08T17:37:18

## Setup

- Model: `mlp`
- Folds: `5` grouped by date/patient
- Epochs per fold: `450`
- Final model epochs: `650`
- Device: `cuda`

## Results

| task | input | stats | samples | classes | accuracy | balanced accuracy | macro F1 |
|---|---|---:|---:|---:|---:|---:|---:|
| binary | pattern_first_8_lines | false | 127 | 2 | 0.818898 | 0.806340 | 0.801090 |
| binary | pattern_grid_16 | false | 127 | 2 | 0.795276 | 0.771456 | 0.771456 |
| binary | pattern_first_4_lines | false | 127 | 2 | 0.803150 | 0.766058 | 0.773425 |
| binary | pattern_grid_16 | true | 127 | 2 | 0.771654 | 0.759275 | 0.751702 |
| binary | pattern_first_2_lines | false | 127 | 2 | 0.787402 | 0.742802 | 0.751971 |
| binary | pattern_first_4_lines | true | 127 | 2 | 0.763780 | 0.736296 | 0.736296 |
| binary | pattern_first_2_lines | true | 127 | 2 | 0.771654 | 0.730897 | 0.737173 |
| binary | pattern_first_8_lines | true | 127 | 2 | 0.748031 | 0.718715 | 0.718715 |
| three_way | pattern_first_2_lines | false | 127 | 3 | 0.692913 | 0.520117 | 0.531941 |
| three_way | pattern_first_8_lines | true | 127 | 3 | 0.669291 | 0.510386 | 0.515351 |
| three_way | pattern_grid_16 | false | 127 | 3 | 0.653543 | 0.489752 | 0.494831 |
| three_way | pattern_first_4_lines | false | 127 | 3 | 0.669291 | 0.482816 | 0.490580 |
| three_way | pattern_first_4_lines | true | 127 | 3 | 0.661417 | 0.481021 | 0.484491 |
| three_way | pattern_first_8_lines | false | 127 | 3 | 0.653543 | 0.472705 | 0.473940 |
| three_way | pattern_first_2_lines | true | 127 | 3 | 0.622047 | 0.461180 | 0.461969 |
| three_way | pattern_grid_16 | true | 127 | 3 | 0.559055 | 0.340890 | 0.340854 |

## Notes

- These are first-pass baselines, not final robot-policy metrics.
- The split is grouped by date/patient to reduce ROI/control leakage from the same patient.
- Full 11-class performance is expected to be unstable because several classes have fewer than 5 examples.
- `pattern_first_N_lines` tests early-scan prediction. `pattern_grid_16` tests arbitrary pattern extraction from the interpolated surface.
