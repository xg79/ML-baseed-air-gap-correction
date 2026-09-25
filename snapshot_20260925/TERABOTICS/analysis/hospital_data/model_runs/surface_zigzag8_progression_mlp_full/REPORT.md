# Surface Pattern Baseline Training Report

Generated: 2026-07-09T10:39:29

## Setup

- Model: `mlp`
- Folds: `5` grouped by date/patient
- Epochs per fold: `450`
- Final model epochs: `700`
- Device: `cuda`

## Results

| task | input | stats | samples | classes | accuracy | balanced accuracy | macro F1 |
|---|---|---:|---:|---:|---:|---:|---:|
| full | pattern_zigzag8_first_3_lines | false | 127 | 9 | 0.598425 | 0.266138 | 0.243251 |
| full | pattern_zigzag8_first_8_lines | false | 127 | 9 | 0.614173 | 0.256614 | 0.226134 |
| full | pattern_zigzag8_first_6_lines | false | 127 | 9 | 0.606299 | 0.246825 | 0.202070 |
| full | pattern_zigzag8_first_5_lines | false | 127 | 9 | 0.614173 | 0.242328 | 0.192089 |
| full | pattern_zigzag8_first_6_lines | true | 127 | 9 | 0.496063 | 0.221958 | 0.196744 |
| full | pattern_zigzag8_first_4_lines | false | 127 | 9 | 0.606299 | 0.218783 | 0.200770 |
| full | pattern_zigzag8_first_7_lines | false | 127 | 9 | 0.590551 | 0.217725 | 0.169947 |
| full | pattern_zigzag8_first_1_lines | false | 127 | 9 | 0.590551 | 0.190476 | 0.188501 |
| full | pattern_zigzag8_first_3_lines | true | 127 | 9 | 0.543307 | 0.188360 | 0.189077 |
| full | pattern_zigzag8_first_2_lines | false | 127 | 9 | 0.566929 | 0.185714 | 0.182357 |
| full | pattern_zigzag8_first_7_lines | true | 127 | 9 | 0.559055 | 0.180688 | 0.179487 |
| full | pattern_zigzag8_first_2_lines | true | 127 | 9 | 0.511811 | 0.148148 | 0.160499 |
| full | pattern_zigzag8_first_1_lines | true | 127 | 9 | 0.503937 | 0.146825 | 0.158091 |
| full | pattern_zigzag8_first_5_lines | true | 127 | 9 | 0.472441 | 0.137302 | 0.146586 |
| full | pattern_zigzag8_first_4_lines | true | 127 | 9 | 0.503937 | 0.120370 | 0.128489 |
| full | pattern_zigzag8_first_8_lines | true | 127 | 9 | 0.496063 | 0.104497 | 0.104270 |

## Notes

- These are first-pass baselines, not final robot-policy metrics.
- The split is grouped by date/patient to reduce ROI/control leakage from the same patient.
- Full 11-class performance is expected to be unstable because several classes have fewer than 5 examples.
- `pattern_first_N_lines` tests early-scan prediction. `pattern_grid_16` tests arbitrary pattern extraction from the interpolated surface.
