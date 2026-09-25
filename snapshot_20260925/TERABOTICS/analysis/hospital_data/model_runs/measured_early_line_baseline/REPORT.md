# Surface Pattern Baseline Training Report

Generated: 2026-07-08T17:39:25

## Setup

- Model: `linear`
- Folds: `5` grouped by date/patient
- Epochs per fold: `350`
- Final model epochs: `500`
- Device: `cuda`

## Results

| task | input | stats | samples | classes | accuracy | balanced accuracy | macro F1 |
|---|---|---:|---:|---:|---:|---:|---:|
| binary | measured_first_4_lines | true | 127 | 2 | 0.779528 | 0.776578 | 0.763564 |
| binary | measured_first_8_lines | false | 127 | 2 | 0.787402 | 0.759828 | 0.761295 |
| binary | measured_first_4_lines | false | 127 | 2 | 0.787402 | 0.754153 | 0.758402 |
| binary | measured_first_2_lines | false | 127 | 2 | 0.771654 | 0.742248 | 0.743613 |
| binary | measured_first_8_lines | true | 127 | 2 | 0.740157 | 0.735465 | 0.722542 |
| binary | measured_first_2_lines | true | 127 | 2 | 0.748031 | 0.730066 | 0.724661 |
| binary | measured_first_1_lines | false | 127 | 2 | 0.748031 | 0.707364 | 0.711855 |
| binary | measured_first_1_lines | true | 127 | 2 | 0.716535 | 0.700581 | 0.693237 |
| coarse | measured_first_2_lines | false | 127 | 6 | 0.606299 | 0.267857 | 0.242272 |
| coarse | measured_first_4_lines | false | 127 | 6 | 0.606299 | 0.267857 | 0.249399 |
| coarse | measured_first_8_lines | false | 127 | 6 | 0.590551 | 0.231349 | 0.228373 |
| coarse | measured_first_1_lines | false | 127 | 6 | 0.582677 | 0.222222 | 0.220715 |
| coarse | measured_first_4_lines | true | 127 | 6 | 0.425197 | 0.222222 | 0.201490 |
| coarse | measured_first_8_lines | true | 127 | 6 | 0.425197 | 0.193254 | 0.201755 |
| coarse | measured_first_2_lines | true | 127 | 6 | 0.433071 | 0.184524 | 0.196377 |
| coarse | measured_first_1_lines | true | 127 | 6 | 0.401575 | 0.176587 | 0.180942 |
| three_way | measured_first_2_lines | false | 127 | 3 | 0.614173 | 0.505832 | 0.498360 |
| three_way | measured_first_1_lines | false | 127 | 3 | 0.590551 | 0.483402 | 0.475673 |
| three_way | measured_first_1_lines | true | 127 | 3 | 0.574803 | 0.475466 | 0.458951 |
| three_way | measured_first_4_lines | false | 127 | 3 | 0.622047 | 0.471705 | 0.474653 |
| three_way | measured_first_8_lines | false | 127 | 3 | 0.590551 | 0.415562 | 0.417510 |
| three_way | measured_first_8_lines | true | 127 | 3 | 0.511811 | 0.397274 | 0.391018 |
| three_way | measured_first_4_lines | true | 127 | 3 | 0.527559 | 0.388164 | 0.386636 |
| three_way | measured_first_2_lines | true | 127 | 3 | 0.503937 | 0.376259 | 0.371010 |

## Notes

- These are first-pass baselines, not final robot-policy metrics.
- The split is grouped by date/patient to reduce ROI/control leakage from the same patient.
- Full 11-class performance is expected to be unstable because several classes have fewer than 5 examples.
- `pattern_first_N_lines` tests early-scan prediction. `pattern_grid_16` tests arbitrary pattern extraction from the interpolated surface.
