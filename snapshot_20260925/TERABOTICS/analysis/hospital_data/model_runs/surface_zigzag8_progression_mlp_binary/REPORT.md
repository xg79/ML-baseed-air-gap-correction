# Surface Pattern Baseline Training Report

Generated: 2026-07-08T18:16:49

## Setup

- Model: `mlp`
- Folds: `5` grouped by date/patient
- Epochs per fold: `450`
- Final model epochs: `700`
- Device: `cuda`

## Results

| task | input | stats | samples | classes | accuracy | balanced accuracy | macro F1 |
|---|---|---:|---:|---:|---:|---:|---:|
| binary | pattern_zigzag8_first_7_lines | true | 127 | 2 | 0.803150 | 0.800111 | 0.787952 |
| binary | pattern_zigzag8_first_5_lines | true | 127 | 2 | 0.811024 | 0.794712 | 0.791347 |
| binary | pattern_zigzag8_first_4_lines | false | 127 | 2 | 0.811024 | 0.783361 | 0.786555 |
| binary | pattern_zigzag8_first_8_lines | true | 127 | 2 | 0.787402 | 0.782530 | 0.770988 |
| binary | pattern_zigzag8_first_3_lines | false | 127 | 2 | 0.811024 | 0.777685 | 0.783891 |
| binary | pattern_zigzag8_first_5_lines | false | 127 | 2 | 0.803150 | 0.777409 | 0.778977 |
| binary | pattern_zigzag8_first_4_lines | true | 127 | 2 | 0.795276 | 0.771456 | 0.771456 |
| binary | pattern_zigzag8_first_6_lines | true | 127 | 2 | 0.771654 | 0.764950 | 0.754024 |
| binary | pattern_zigzag8_first_1_lines | false | 127 | 2 | 0.795276 | 0.754430 | 0.762787 |
| binary | pattern_zigzag8_first_6_lines | false | 127 | 2 | 0.771654 | 0.747924 | 0.746507 |
| binary | pattern_zigzag8_first_8_lines | false | 127 | 2 | 0.779528 | 0.742525 | 0.747873 |
| binary | pattern_zigzag8_first_3_lines | true | 127 | 2 | 0.763780 | 0.724945 | 0.729864 |
| binary | pattern_zigzag8_first_7_lines | false | 127 | 2 | 0.763780 | 0.724945 | 0.729864 |
| binary | pattern_zigzag8_first_2_lines | false | 127 | 2 | 0.755906 | 0.707641 | 0.715226 |
| binary | pattern_zigzag8_first_2_lines | true | 127 | 2 | 0.740157 | 0.707087 | 0.708249 |
| binary | pattern_zigzag8_first_1_lines | true | 127 | 2 | 0.708661 | 0.660576 | 0.664669 |

## Notes

- These are first-pass baselines, not final robot-policy metrics.
- The split is grouped by date/patient to reduce ROI/control leakage from the same patient.
- Full 11-class performance is expected to be unstable because several classes have fewer than 5 examples.
- `pattern_first_N_lines` tests early-scan prediction. `pattern_grid_16` tests arbitrary pattern extraction from the interpolated surface.
