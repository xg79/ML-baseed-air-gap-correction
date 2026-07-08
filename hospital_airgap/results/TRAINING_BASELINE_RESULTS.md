# Training Baseline Results

The corrected hospital experiment uses the surface-derived fixed 8-line zigzag pattern:

```text
pattern_zigzag8_first_1_lines
...
pattern_zigzag8_first_8_lines
```

Main result report:

```text
hospital_airgap/results/SURFACE_ZIGZAG8_BASELINE_RESULTS.md
```

Best binary result:

```text
prefix line count: 6 / 8
model: linear
features: stats
samples: 127
accuracy: 0.826772
balanced accuracy: 0.817968
macro F1: 0.810705
```

The older measured-line diagnostic is intentionally not included as the primary result here, because it used the original hospital scan line order rather than the intended fixed 8-line surface pattern.
