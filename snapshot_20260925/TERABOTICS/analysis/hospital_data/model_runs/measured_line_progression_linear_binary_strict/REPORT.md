# Surface Pattern Baseline Training Report

Generated: 2026-07-08T17:55:47

## Setup

- Model: `linear`
- Folds: `5` grouped by date/patient
- Epochs per fold: `300`
- Final model epochs: `500`
- Device: `cuda`

## Results

| task | input | stats | samples | classes | accuracy | balanced accuracy | macro F1 |
|---|---|---:|---:|---:|---:|---:|---:|
| binary | measured_first_14_lines | true | 126 | 2 | 0.841270 | 0.827381 | 0.823480 |
| binary | measured_first_17_lines | true | 125 | 2 | 0.816000 | 0.825639 | 0.803096 |
| binary | measured_first_19_lines | true | 125 | 2 | 0.816000 | 0.825639 | 0.803096 |
| binary | measured_first_20_lines | true | 125 | 2 | 0.800000 | 0.807491 | 0.785974 |
| binary | measured_first_18_lines | true | 125 | 2 | 0.808000 | 0.807201 | 0.791667 |
| binary | measured_first_15_lines | true | 126 | 2 | 0.801587 | 0.803571 | 0.786975 |
| binary | measured_first_16_lines | true | 126 | 2 | 0.817460 | 0.803571 | 0.798119 |
| binary | measured_first_10_lines | true | 127 | 2 | 0.803150 | 0.800111 | 0.787952 |
| binary | measured_first_21_lines | true | 125 | 2 | 0.792000 | 0.795296 | 0.776417 |
| binary | measured_first_9_lines | true | 127 | 2 | 0.787402 | 0.793882 | 0.774837 |
| binary | measured_first_11_lines | true | 127 | 2 | 0.787402 | 0.793882 | 0.774837 |
| binary | measured_first_22_lines | true | 125 | 2 | 0.792000 | 0.789053 | 0.774306 |
| binary | measured_first_3_lines | true | 127 | 2 | 0.803150 | 0.788760 | 0.783793 |
| binary | measured_first_11_lines | false | 127 | 2 | 0.795276 | 0.782807 | 0.776287 |
| binary | measured_first_7_lines | true | 127 | 2 | 0.779528 | 0.782254 | 0.765559 |
| binary | measured_first_12_lines | true | 127 | 2 | 0.771654 | 0.781977 | 0.759987 |
| binary | measured_first_10_lines | false | 127 | 2 | 0.795276 | 0.777132 | 0.773959 |
| binary | measured_first_4_lines | true | 127 | 2 | 0.779528 | 0.776578 | 0.763564 |
| binary | measured_first_6_lines | true | 127 | 2 | 0.779528 | 0.776578 | 0.763564 |
| binary | measured_first_8_lines | true | 127 | 2 | 0.779528 | 0.776578 | 0.763564 |
| binary | measured_first_13_lines | false | 126 | 2 | 0.777778 | 0.773810 | 0.760326 |
| binary | measured_first_13_lines | true | 126 | 2 | 0.761905 | 0.773810 | 0.749536 |
| binary | measured_first_5_lines | true | 127 | 2 | 0.771654 | 0.770626 | 0.756173 |
| binary | measured_first_12_lines | false | 127 | 2 | 0.779528 | 0.765227 | 0.759079 |
| binary | measured_first_4_lines | false | 127 | 2 | 0.779528 | 0.753876 | 0.753876 |
| binary | measured_first_14_lines | false | 126 | 2 | 0.753968 | 0.750000 | 0.735849 |
| binary | measured_first_8_lines | false | 127 | 2 | 0.779528 | 0.748200 | 0.750980 |
| binary | measured_first_3_lines | false | 127 | 2 | 0.779528 | 0.742525 | 0.747873 |
| binary | measured_first_2_lines | false | 127 | 2 | 0.771654 | 0.742248 | 0.743613 |
| binary | measured_first_15_lines | false | 126 | 2 | 0.738095 | 0.738095 | 0.721220 |
| binary | measured_first_16_lines | false | 126 | 2 | 0.738095 | 0.738095 | 0.721220 |
| binary | measured_first_20_lines | false | 125 | 2 | 0.744000 | 0.734611 | 0.722222 |
| binary | measured_first_22_lines | false | 125 | 2 | 0.744000 | 0.734611 | 0.722222 |
| binary | measured_first_5_lines | false | 127 | 2 | 0.763780 | 0.730620 | 0.733193 |
| binary | measured_first_9_lines | false | 127 | 2 | 0.763780 | 0.730620 | 0.733193 |
| binary | measured_first_2_lines | true | 127 | 2 | 0.748031 | 0.730066 | 0.724661 |
| binary | measured_first_19_lines | false | 125 | 2 | 0.736000 | 0.728659 | 0.714908 |
| binary | measured_first_21_lines | false | 125 | 2 | 0.744000 | 0.728368 | 0.719416 |
| binary | measured_first_7_lines | false | 127 | 2 | 0.755906 | 0.724668 | 0.725931 |
| binary | measured_first_17_lines | false | 125 | 2 | 0.720000 | 0.716754 | 0.700363 |
| binary | measured_first_6_lines | false | 127 | 2 | 0.748031 | 0.707364 | 0.711855 |
| binary | measured_first_1_lines | false | 127 | 2 | 0.740157 | 0.701412 | 0.704714 |
| binary | measured_first_1_lines | true | 127 | 2 | 0.708661 | 0.694629 | 0.686168 |
| binary | measured_first_18_lines | false | 125 | 2 | 0.704000 | 0.692364 | 0.680351 |

## Notes

- These are first-pass baselines, not final robot-policy metrics.
- The split is grouped by date/patient to reduce ROI/control leakage from the same patient.
- Full 11-class performance is expected to be unstable because several classes have fewer than 5 examples.
- `pattern_first_N_lines` tests early-scan prediction. `pattern_grid_16` tests arbitrary pattern extraction from the interpolated surface.
