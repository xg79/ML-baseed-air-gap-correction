# Surface Pattern Baseline Training Report

Generated: 2026-07-08T17:57:54

## Setup

- Model: `mlp`
- Folds: `5` grouped by date/patient
- Epochs per fold: `400`
- Final model epochs: `650`
- Device: `cuda`

## Results

| task | input | stats | samples | classes | accuracy | balanced accuracy | macro F1 |
|---|---|---:|---:|---:|---:|---:|---:|
| binary | measured_first_18_lines | true | 125 | 2 | 0.824000 | 0.825348 | 0.809028 |
| binary | measured_first_19_lines | true | 125 | 2 | 0.816000 | 0.806911 | 0.797264 |
| binary | measured_first_11_lines | false | 127 | 2 | 0.834646 | 0.806894 | 0.812090 |
| binary | measured_first_17_lines | true | 125 | 2 | 0.808000 | 0.794715 | 0.787294 |
| binary | measured_first_15_lines | true | 126 | 2 | 0.801587 | 0.791667 | 0.782863 |
| binary | measured_first_14_lines | false | 126 | 2 | 0.793651 | 0.785714 | 0.775309 |
| binary | measured_first_7_lines | false | 127 | 2 | 0.811024 | 0.783361 | 0.786555 |
| binary | measured_first_16_lines | true | 126 | 2 | 0.785714 | 0.779762 | 0.767797 |
| binary | measured_first_8_lines | false | 127 | 2 | 0.811024 | 0.777685 | 0.783891 |
| binary | measured_first_10_lines | true | 127 | 2 | 0.795276 | 0.777132 | 0.773959 |
| binary | measured_first_12_lines | true | 127 | 2 | 0.787402 | 0.776855 | 0.768826 |
| binary | measured_first_22_lines | true | 125 | 2 | 0.792000 | 0.776568 | 0.769569 |
| binary | measured_first_13_lines | true | 126 | 2 | 0.777778 | 0.773810 | 0.760326 |
| binary | measured_first_15_lines | false | 126 | 2 | 0.793651 | 0.773810 | 0.770524 |
| binary | measured_first_16_lines | false | 126 | 2 | 0.785714 | 0.773810 | 0.765493 |
| binary | measured_first_10_lines | false | 127 | 2 | 0.795276 | 0.771456 | 0.771456 |
| binary | measured_first_13_lines | false | 126 | 2 | 0.777778 | 0.767857 | 0.758025 |
| binary | measured_first_14_lines | true | 126 | 2 | 0.777778 | 0.767857 | 0.758025 |
| binary | measured_first_2_lines | false | 127 | 2 | 0.803150 | 0.766058 | 0.773425 |
| binary | measured_first_11_lines | true | 127 | 2 | 0.771654 | 0.764950 | 0.754024 |
| binary | measured_first_12_lines | false | 127 | 2 | 0.787402 | 0.759828 | 0.761295 |
| binary | measured_first_6_lines | true | 127 | 2 | 0.787402 | 0.754153 | 0.758402 |
| binary | measured_first_9_lines | false | 127 | 2 | 0.787402 | 0.754153 | 0.758402 |
| binary | measured_first_7_lines | true | 127 | 2 | 0.779528 | 0.753876 | 0.753876 |
| binary | measured_first_21_lines | false | 125 | 2 | 0.768000 | 0.752468 | 0.744376 |
| binary | measured_first_4_lines | false | 127 | 2 | 0.779528 | 0.748200 | 0.750980 |
| binary | measured_first_5_lines | false | 127 | 2 | 0.779528 | 0.748200 | 0.750980 |
| binary | measured_first_5_lines | true | 127 | 2 | 0.771654 | 0.747924 | 0.746507 |
| binary | measured_first_17_lines | false | 125 | 2 | 0.768000 | 0.746225 | 0.741533 |
| binary | measured_first_1_lines | false | 127 | 2 | 0.787402 | 0.742802 | 0.751971 |
| binary | measured_first_3_lines | false | 127 | 2 | 0.787402 | 0.742802 | 0.751971 |
| binary | measured_first_6_lines | false | 127 | 2 | 0.771654 | 0.742248 | 0.743613 |
| binary | measured_first_4_lines | true | 127 | 2 | 0.763780 | 0.741971 | 0.739184 |
| binary | measured_first_8_lines | true | 127 | 2 | 0.763780 | 0.741971 | 0.739184 |
| binary | measured_first_20_lines | false | 125 | 2 | 0.768000 | 0.739983 | 0.738475 |
| binary | measured_first_20_lines | true | 125 | 2 | 0.768000 | 0.739983 | 0.738475 |
| binary | measured_first_3_lines | true | 127 | 2 | 0.771654 | 0.736573 | 0.740506 |
| binary | measured_first_9_lines | true | 127 | 2 | 0.755906 | 0.736019 | 0.731903 |
| binary | measured_first_19_lines | false | 125 | 2 | 0.760000 | 0.727787 | 0.727787 |
| binary | measured_first_21_lines | true | 125 | 2 | 0.744000 | 0.722125 | 0.716393 |
| binary | measured_first_18_lines | false | 125 | 2 | 0.752000 | 0.715592 | 0.716926 |
| binary | measured_first_22_lines | false | 125 | 2 | 0.736000 | 0.697445 | 0.698663 |
| binary | measured_first_2_lines | true | 127 | 2 | 0.716535 | 0.689230 | 0.687021 |
| binary | measured_first_1_lines | true | 127 | 2 | 0.716535 | 0.672204 | 0.675837 |

## Notes

- These are first-pass baselines, not final robot-policy metrics.
- The split is grouped by date/patient to reduce ROI/control leakage from the same patient.
- Full 11-class performance is expected to be unstable because several classes have fewer than 5 examples.
- `pattern_first_N_lines` tests early-scan prediction. `pattern_grid_16` tests arbitrary pattern extraction from the interpolated surface.
