# Surface Pattern Baseline Training Report

Generated: 2026-07-09T10:38:22

## Setup

- Model: `linear`
- Folds: `5` grouped by date/patient
- Epochs per fold: `350`
- Final model epochs: `600`
- Device: `cuda`

## Results

| task | input | stats | samples | classes | accuracy | balanced accuracy | macro F1 |
|---|---|---:|---:|---:|---:|---:|---:|
| full | pattern_zigzag8_first_5_lines | true | 127 | 9 | 0.322835 | 0.256085 | 0.172774 |
| full | pattern_zigzag8_first_1_lines | true | 127 | 9 | 0.338583 | 0.194709 | 0.165594 |
| full | pattern_zigzag8_first_2_lines | false | 127 | 9 | 0.511811 | 0.184921 | 0.172726 |
| full | pattern_zigzag8_first_4_lines | true | 127 | 9 | 0.322835 | 0.183598 | 0.140735 |
| full | pattern_zigzag8_first_2_lines | true | 127 | 9 | 0.314961 | 0.178042 | 0.135503 |
| full | pattern_zigzag8_first_6_lines | true | 127 | 9 | 0.267717 | 0.175132 | 0.126671 |
| full | pattern_zigzag8_first_3_lines | true | 127 | 9 | 0.283465 | 0.172751 | 0.134601 |
| full | pattern_zigzag8_first_4_lines | false | 127 | 9 | 0.496063 | 0.151587 | 0.145086 |
| full | pattern_zigzag8_first_7_lines | true | 127 | 9 | 0.291339 | 0.150265 | 0.125900 |
| full | pattern_zigzag8_first_6_lines | false | 127 | 9 | 0.480315 | 0.147090 | 0.145514 |
| full | pattern_zigzag8_first_7_lines | false | 127 | 9 | 0.503937 | 0.146825 | 0.146296 |
| full | pattern_zigzag8_first_1_lines | false | 127 | 9 | 0.511811 | 0.146561 | 0.142579 |
| full | pattern_zigzag8_first_3_lines | false | 127 | 9 | 0.480315 | 0.137831 | 0.123754 |
| full | pattern_zigzag8_first_5_lines | false | 127 | 9 | 0.480315 | 0.132540 | 0.129774 |
| full | pattern_zigzag8_first_8_lines | false | 127 | 9 | 0.480315 | 0.124074 | 0.123802 |
| full | pattern_zigzag8_first_8_lines | true | 127 | 9 | 0.251969 | 0.081481 | 0.088801 |

## Notes

- These are first-pass baselines, not final robot-policy metrics.
- The split is grouped by date/patient to reduce ROI/control leakage from the same patient.
- Full 11-class performance is expected to be unstable because several classes have fewer than 5 examples.
- `pattern_first_N_lines` tests early-scan prediction. `pattern_grid_16` tests arbitrary pattern extraction from the interpolated surface.
