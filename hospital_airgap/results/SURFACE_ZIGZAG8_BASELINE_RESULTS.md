# Surface-Derived Fixed 8-Line Zigzag Baseline

## Corrected Setup

This is the intended fixed-pattern experiment:

1. Build a 2D THz feature surface from the full hospital scan.
2. Define a fixed 8-line zigzag scan pattern on that interpolated surface.
3. Extract prefix inputs after line 1, line 2, ..., line 8.
4. Train/evaluate a binary classifier at each prefix:

```text
good_contact vs any_gap
```

This differs from `measured_first_N_lines`, which uses the original hospital scan's measured line order. The intended robot-style pattern in this experiment is:

```text
pattern_zigzag8_first_1_lines
pattern_zigzag8_first_2_lines
...
pattern_zigzag8_first_8_lines
```

## Best Result

Best fixed 8-line zigzag prefix:

```text
prefix line count: 6 / 8
model: linear
features: stats
samples: 127
accuracy: 0.826772
balanced accuracy: 0.817968
macro F1: 0.810705
```

Confusion matrix:

```text
good_contact: 71 correct, 13 predicted as any_gap
any_gap: 34 correct, 9 predicted as good_contact
```

## Progression

```text
line 1: acc=0.795, bal_acc=0.754, macro_f1=0.763
line 2: acc=0.756, bal_acc=0.759, macro_f1=0.741
line 3: acc=0.803, bal_acc=0.794, macro_f1=0.786
line 4: acc=0.787, bal_acc=0.788, macro_f1=0.773
line 5: acc=0.811, bal_acc=0.795, macro_f1=0.791
line 6: acc=0.827, bal_acc=0.818, macro_f1=0.811
line 7: acc=0.803, bal_acc=0.800, macro_f1=0.788
line 8: acc=0.803, bal_acc=0.794, macro_f1=0.786
```

Full CSV:

```text
hospital_airgap/results/surface_zigzag8_progression_best_binary.csv
```

## Interpretation

The corrected fixed-pattern result supports a binary early-warning model. In this dataset, the best point is after 6 of the 8 planned zigzag lines.

The full 11-class localization target is still not reliable because the minority classes remain too sparse.
