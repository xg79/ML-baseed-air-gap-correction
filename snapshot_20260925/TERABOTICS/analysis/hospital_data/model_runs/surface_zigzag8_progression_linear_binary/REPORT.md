# Surface Pattern Baseline Training Report

Generated: 2026-07-08T18:15:54

## Setup

- Model: `linear`
- Folds: `5` grouped by date/patient
- Epochs per fold: `350`
- Final model epochs: `600`
- Device: `cuda`

## Results

| task | input | stats | samples | classes | accuracy | balanced accuracy | macro F1 |
|---|---|---:|---:|---:|---:|---:|---:|
| binary | pattern_zigzag8_first_6_lines | true | 127 | 2 | 0.826772 | 0.817968 | 0.810705 |
| binary | pattern_zigzag8_first_7_lines | true | 127 | 2 | 0.787402 | 0.799557 | 0.776540 |
| binary | pattern_zigzag8_first_3_lines | true | 127 | 2 | 0.803150 | 0.794435 | 0.785950 |
| binary | pattern_zigzag8_first_8_lines | true | 127 | 2 | 0.803150 | 0.794435 | 0.785950 |
| binary | pattern_zigzag8_first_4_lines | true | 127 | 2 | 0.787402 | 0.788206 | 0.772989 |
| binary | pattern_zigzag8_first_5_lines | true | 127 | 2 | 0.771654 | 0.776301 | 0.758159 |
| binary | pattern_zigzag8_first_2_lines | true | 127 | 2 | 0.755906 | 0.758721 | 0.741480 |
| binary | pattern_zigzag8_first_7_lines | false | 127 | 2 | 0.763780 | 0.741971 | 0.739184 |
| binary | pattern_zigzag8_first_8_lines | false | 127 | 2 | 0.763780 | 0.730620 | 0.733193 |
| binary | pattern_zigzag8_first_5_lines | false | 127 | 2 | 0.748031 | 0.730066 | 0.724661 |
| binary | pattern_zigzag8_first_6_lines | false | 127 | 2 | 0.740157 | 0.729790 | 0.720096 |
| binary | pattern_zigzag8_first_4_lines | false | 127 | 2 | 0.755906 | 0.707641 | 0.715226 |
| binary | pattern_zigzag8_first_1_lines | false | 127 | 2 | 0.740157 | 0.707087 | 0.708249 |
| binary | pattern_zigzag8_first_2_lines | false | 127 | 2 | 0.740157 | 0.707087 | 0.708249 |
| binary | pattern_zigzag8_first_1_lines | true | 127 | 2 | 0.716535 | 0.700581 | 0.693237 |
| binary | pattern_zigzag8_first_3_lines | false | 127 | 2 | 0.748031 | 0.696013 | 0.703963 |

## Notes

- These are first-pass baselines, not final robot-policy metrics.
- The split is grouped by date/patient to reduce ROI/control leakage from the same patient.
- Full 11-class performance is expected to be unstable because several classes have fewer than 5 examples.
- `pattern_first_N_lines` tests early-scan prediction. `pattern_grid_16` tests arbitrary pattern extraction from the interpolated surface.
