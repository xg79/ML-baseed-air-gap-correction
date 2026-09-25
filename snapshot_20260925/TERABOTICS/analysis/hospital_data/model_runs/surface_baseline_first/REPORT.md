# Surface Pattern Baseline Training Report

Generated: 2026-07-08T17:36:18

## Setup

- Model: `linear`
- Folds: `5` grouped by date/patient
- Epochs per fold: `350`
- Final model epochs: `500`
- Device: `cuda`

## Results

| task | input | stats | samples | classes | accuracy | balanced accuracy | macro F1 |
|---|---|---:|---:|---:|---:|---:|---:|
| binary | pattern_grid_16 | true | 127 | 2 | 0.834646 | 0.835271 | 0.821879 |
| binary | pattern_first_4_lines | false | 127 | 2 | 0.795276 | 0.777132 | 0.773959 |
| binary | pattern_first_2_lines | true | 127 | 2 | 0.779528 | 0.770903 | 0.761406 |
| binary | pattern_first_8_lines | true | 127 | 2 | 0.771654 | 0.770626 | 0.756173 |
| binary | pattern_first_4_lines | true | 127 | 2 | 0.755906 | 0.764396 | 0.743434 |
| binary | pattern_first_8_lines | false | 127 | 2 | 0.779528 | 0.753876 | 0.753876 |
| binary | pattern_first_2_lines | false | 127 | 2 | 0.779528 | 0.736849 | 0.744540 |
| binary | pattern_grid_16 | false | 127 | 2 | 0.740157 | 0.712763 | 0.711542 |
| binary | pattern_first_1_lines | false | 127 | 2 | 0.724409 | 0.689507 | 0.690567 |
| binary | pattern_first_1_lines | true | 127 | 2 | 0.692913 | 0.677049 | 0.669205 |
| coarse | pattern_grid_16 | false | 127 | 6 | 0.598425 | 0.287302 | 0.285326 |
| coarse | pattern_first_2_lines | false | 127 | 6 | 0.598425 | 0.269444 | 0.236429 |
| coarse | pattern_first_4_lines | false | 127 | 6 | 0.598425 | 0.265873 | 0.249739 |
| coarse | pattern_grid_16 | true | 127 | 6 | 0.472441 | 0.255556 | 0.252688 |
| coarse | pattern_first_8_lines | true | 127 | 6 | 0.480315 | 0.246825 | 0.228570 |
| coarse | pattern_first_8_lines | false | 127 | 6 | 0.590551 | 0.234921 | 0.231566 |
| coarse | pattern_first_1_lines | false | 127 | 6 | 0.566929 | 0.221825 | 0.216674 |
| coarse | pattern_first_4_lines | true | 127 | 6 | 0.433071 | 0.188095 | 0.195906 |
| coarse | pattern_first_2_lines | true | 127 | 6 | 0.409449 | 0.175000 | 0.185674 |
| coarse | pattern_first_1_lines | true | 127 | 6 | 0.354331 | 0.161111 | 0.170354 |
| full | pattern_first_1_lines | false | 127 | 9 | 0.503937 | 0.202381 | 0.183501 |
| full | pattern_first_4_lines | false | 127 | 9 | 0.551181 | 0.191534 | 0.173621 |
| full | pattern_grid_16 | false | 127 | 9 | 0.519685 | 0.183598 | 0.157015 |
| full | pattern_first_2_lines | false | 127 | 9 | 0.496063 | 0.155820 | 0.146478 |
| full | pattern_first_8_lines | false | 127 | 9 | 0.496063 | 0.147354 | 0.138372 |
| full | pattern_first_8_lines | true | 127 | 9 | 0.291339 | 0.133333 | 0.125685 |
| full | pattern_first_4_lines | true | 127 | 9 | 0.330709 | 0.113492 | 0.120899 |
| full | pattern_first_2_lines | true | 127 | 9 | 0.283465 | 0.091005 | 0.101189 |
| full | pattern_first_1_lines | true | 127 | 9 | 0.307087 | 0.090741 | 0.102040 |
| full | pattern_grid_16 | true | 127 | 9 | 0.291339 | 0.088095 | 0.090932 |
| three_way | pattern_first_2_lines | false | 127 | 3 | 0.645669 | 0.532229 | 0.524679 |
| three_way | pattern_first_4_lines | false | 127 | 3 | 0.645669 | 0.530055 | 0.520030 |
| three_way | pattern_first_1_lines | false | 127 | 3 | 0.622047 | 0.513803 | 0.495997 |
| three_way | pattern_grid_16 | false | 127 | 3 | 0.622047 | 0.494928 | 0.492281 |
| three_way | pattern_first_1_lines | true | 127 | 3 | 0.527559 | 0.441132 | 0.423207 |
| three_way | pattern_first_8_lines | false | 127 | 3 | 0.598425 | 0.434403 | 0.438570 |
| three_way | pattern_first_4_lines | true | 127 | 3 | 0.527559 | 0.390338 | 0.393091 |
| three_way | pattern_first_8_lines | true | 127 | 3 | 0.519685 | 0.388544 | 0.386399 |
| three_way | pattern_grid_16 | true | 127 | 3 | 0.527559 | 0.375811 | 0.365288 |
| three_way | pattern_first_2_lines | true | 127 | 3 | 0.496063 | 0.368288 | 0.364228 |

## Notes

- These are first-pass baselines, not final robot-policy metrics.
- The split is grouped by date/patient to reduce ROI/control leakage from the same patient.
- Full 11-class performance is expected to be unstable because several classes have fewer than 5 examples.
- `pattern_first_N_lines` tests early-scan prediction. `pattern_grid_16` tests arbitrary pattern extraction from the interpolated surface.
