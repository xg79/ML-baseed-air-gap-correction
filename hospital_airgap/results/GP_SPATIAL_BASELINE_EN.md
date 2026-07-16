# Spatial Gaussian-Process Baseline

## Bottom Line

The Gaussian process (GP) is useful for this problem, but mainly as a spatial
reconstruction and uncertainty model. It does not automatically solve the
robot-action or 11-class labeling problem.

The strongest current use case is:

```text
sparse measured lines
    -> continuous gap-severity field + uncertainty
    -> stop / continue scanning / request adjustment
```

Its main benefit is knowing when the unmeasured area remains uncertain. The
improvement in mean prediction over ordinary spatial interpolation is modest.

## Evaluation Setup

- 127 hospital scans: 84 `good_contact`, 43 `any_gap`.
- 83 labels came from manual review; 44 pseudo-OK labels are partially derived
  from the same physics features and are therefore not fully independent.
- 125 scans contain 22 measured lines; one contains 16 and one contains 12.
- Eight measured lines are selected evenly across each scan.
- At prefix `k`, the GP sees only the first `k` selected lines.
- Remaining measured lines are used as reconstruction ground truth.
- Five-fold cross-validation holds out complete acquisition dates.
- Severity is the continuous physics feature
  `max(-amp_rmse, -phase_rmse)`; the old `-2` rule threshold is not built into
  the regression target.

This is stricter than sampling an 8-line input from a surface first built with
the complete scan. It avoids using unmeasured-line information in the GP input.

## Main Results

After all eight lines:

| Metric | Result |
|---|---:|
| GP held-out-line RMSE | 0.221 |
| Linear interpolation RMSE | 0.225 |
| GP gap recall | 93.0% |
| GP good-contact specificity | 71.4% |
| GP balanced accuracy | 82.2% |
| False-safe cases from the GP mean | 3 / 43 |

On the manual-only subset, the eight-line GP reached 91.2% gap recall and 51.0%
specificity. The lower specificity is important: the pseudo-OK labels make the
all-scan result easier and partially circular.

The best GP-mean comparison point was after five lines:

```text
balanced accuracy: 84.0%
gap recall:         90.7%
specificity:        77.4%
```

This is not yet a stopping policy. It is the best fixed-prefix binary score.

## Uncertainty Result

The uncalibrated Gaussian uncertainty was too confident:

```text
nominal interval: 95%
observed held-out-point coverage after 8 lines: 62.8%
```

A training-only conformal-style calibration was therefore applied to the
scan-level 95th-percentile severity score. Its out-of-fold score coverage was
93.7%.

Using the calibrated interval sequentially from line 1 to line 8:

```text
resolved:             111 / 127
still unresolved:      16 / 127
mean lines used:       4.85 / 8
observed false-safe:    0 / 43 gaps
false-gap decisions:   24 / 84 good-contact scans
```

The zero false-safe count is an exploratory cross-validation observation, not a
safety guarantee. It was obtained by accepting more false alarms and unresolved
cases. Prospective session-held-out calibration is still required.

## Line Progression

| Lines | GP RMSE | Linear RMSE | GP balanced accuracy | Gap recall | Specificity | Calibrated uncertain rate |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 0.642 | 0.690 | 0.575 | 0.163 | 0.988 | 0.937 |
| 2 | 0.552 | 0.596 | 0.685 | 0.419 | 0.952 | 0.819 |
| 3 | 0.500 | 0.553 | 0.754 | 0.628 | 0.881 | 0.748 |
| 4 | 0.446 | 0.514 | 0.730 | 0.698 | 0.762 | 0.661 |
| 5 | 0.389 | 0.459 | 0.840 | 0.907 | 0.774 | 0.417 |
| 6 | 0.341 | 0.409 | 0.799 | 0.907 | 0.690 | 0.173 |
| 7 | 0.275 | 0.309 | 0.816 | 0.930 | 0.702 | 0.189 |
| 8 | 0.221 | 0.225 | 0.822 | 0.930 | 0.714 | 0.150 |

## Can The GP Produce 11 Classes?

Technically, yes, but not as a reliable 11-class classifier with the current
data.

The GP predicts a continuous 2D severity field. A post-processing rule can map
that field to:

1. `good_contact` when field severity is sufficiently low;
2. `global_gap` when a sufficiently large fraction of the field is elevated;
3. one of nine 3x3 locations from the strongest local region.

Current location diagnostics show the limitation:

| Location metric | All non-global gaps | Manual-only gaps |
|---|---:|---:|
| Full measured-field exact 3x3 cell | 61.5% | 60.0% |
| Eight-line GP exact 3x3 cell | 56.4% | 63.3% |
| Eight-line GP within one adjacent cell | 87.2% | 86.7% |

Even a simple localization rule using the complete measured physics field agrees
with the current exact location label only about 60% of the time. This is not a
mathematical upper bound, but it shows that interpolation alone is not the main
bottleneck. A learned locator might improve the mapping, but the present class
counts cannot test that reliably. Two of the 11 classes have no samples, and
several others have only one to four.

Therefore:

- 11-class output is suitable only as an exploratory visualization.
- It is not ready for robot direction control.
- Continuous peak location plus a credible region is more natural than forcing
  the GP into 11 independent classes.

## Recommended Next Target

The robot-relevant labels should be hierarchical:

```text
contact_state:
  good_contact
  actionable_gap
  non_actionable_gap
  artifact
  uncertain

action_direction, only when actionable:
  left
  right
  top
  bottom
  reseat/global
```

Scar, dryness, tiny central gaps, and naturally non-flat anatomy can produce a
gap-like THz field without being correctable by rotating the probe. No GP kernel
can infer actionability unless that distinction exists in the labels or in
paired before/after correction data.

## Included Files

```text
hospital_airgap/scripts/evaluate_spatial_gp.py
hospital_airgap/results/gp_baseline/gp_prefix_metrics.png
hospital_airgap/results/gp_baseline/prefix_reconstruction_metrics.csv
hospital_airgap/results/gp_baseline/prefix_classification_metrics.csv
hospital_airgap/results/gp_baseline/prefix_uncertainty_policy.csv
hospital_airgap/results/gp_baseline/early_stop_summary.csv
hospital_airgap/results/gp_baseline/full_field_binary_ceiling.csv
hospital_airgap/results/gp_baseline/location_metrics.csv
```

Only aggregate metrics are published. Raw hospital scans, photographs,
per-patient predictions, and date-level fold details are excluded.
