# Gaussian Process Spatial Baseline Results

## Verdict

The colleague's main reframing is appropriate: this is a sparse spatial-field problem before it is a classification problem. A Gaussian process (GP) is a sensible baseline because it reconstructs a continuous severity field and exposes uncertainty in unmeasured regions.

The current result does **not** yet justify autonomous robot correction. The GP can reduce interpolation error and can refuse unsafe early decisions, but it cannot identify a genuinely hidden gap when no scanned line intersects it. It also cannot distinguish an actionable edge gap from scar, dryness, a small central gap, or non-flat anatomy when those produce the same amplitude/phase signature.

## Data And Leakage Control

- Scans: 127 (84 good contact, 43 any gap).
- Manual labels: 83; pseudo-OK labels derived partly from the same physics features: 44.
- Actual measured-line distribution: {12: 1, 16: 1, 22: 125}. This hospital dataset is mostly 22 lines, not the 48 x 80 geometry assumed in the supplied note.
- Input target: `max(-amp_rmse, -phase_rmse)` at each measured point. Larger values are more gap-like; no old hard threshold is included in the target.
- Pattern: 8 lines selected evenly across each measured scan. At prefix k, the GP sees only the first k selected measured lines.
- Ground truth for reconstruction: the remaining measured lines. No full-surface interpolation is used to construct the GP input.
- Evaluation: 5-fold cross-validation with complete acquisition dates held out. Thresholds and GP hyperparameters are estimated from training dates only.

The manual-only result is reported separately because pseudo-OK labels are partially circular. It is still not a clean external test: the manually reviewed cases were selected non-randomly.

## Model

The baseline uses a constant per-scan offset plus a Matérn-5/2 spatial kernel. Median fold parameters in normalized coordinates:

```text
prior mean:       0.730
bias std:         0.166
spatial std:      0.257
noise std:        0.040
lengthscale x:    0.198
lengthscale y:    0.188
```

Only 32 positions per completed line are used by the exact GP, so the largest fit has 256 observations. This keeps the experiment practical while querying the full measured-line grid.

## Reconstruction

After all 8 planned lines:

```text
GP held-out-line RMSE:             0.221
linear-interpolation RMSE:         0.225
GP nominal 95% interval coverage:  62.8%
```

The raw Gaussian interval is badly over-confident. For decisions, a second training-only conformal step calibrates the interval around the **scan-level 95th-percentile severity score**. At line 8 the median lower/upper multipliers are 1.16 and 4.05, rather than the nominal 1.96. The out-of-fold calibrated score interval covers 93.7% of complete-field scores.

## Binary Decision

The high-recall threshold is selected independently in each training fold to target at least 95.0% training gap recall. It is intentionally more conservative than a threshold chosen for maximum accuracy.

```text
Full measured field, all 127:
  gap recall       95.3%
  specificity      67.9%
  false-safe count 2

Full measured field, manual-only:
  gap recall       94.1%
  specificity      44.9%
  false-safe count 2

GP mean after 8 lines, all 127:
  gap recall       93.0%
  specificity      71.4%
  balanced acc.    82.2%
  false-safe count 3

GP mean after 8 lines, manual-only:
  gap recall       91.2%
  specificity      51.0%
  false-safe count 3

Linear spatial baseline after 8 lines, all 127:
  gap recall       90.7%
  specificity      72.6%
```

The best GP mean prefix by balanced accuracy is line 5 of 8 (balanced accuracy 84.0%, gap recall 90.7%, specificity 77.4%). This is a comparison point, not a validated stopping rule.

## Uncertainty-Aware Policy

The exploratory policy declares gap only when the calibrated lower score exceeds the severity threshold, declares good only when the calibrated upper score is below it, and otherwise returns `uncertain -> continue scanning`.

After 8 lines at the high-recall operating point:

```text
declared good:              46
declared gap:               62
still uncertain:            19 (15.0%)
false-safe count:           0
false-safe rate among gaps: 0.0%
good-contact clearance:     54.8%
confirmed-gap recall:       90.7%
false-gap rate among good:  27.4%
```

For comparison, using the uncalibrated Gaussian interval after 8 lines gives 2 false-safe decisions. More seriously, applying it sequentially stops too early and produces 30 false-safe decisions among 43 gaps.

Applying that rule sequentially from line 1 to line 8:

```text
all labels:    resolved 111/127, unresolved 16, mean lines 4.85, false-safe 0, false-gap 24
manual-only:   resolved 67/83, unresolved 16, mean lines 4.81, false-safe 0, false-gap 24
```

The training-only conformal-style interval calibrates the scalar field-severity score, not the exact posterior probability that a gap exists anywhere. The zero false-safe result is an exploratory out-of-fold observation, not a safety guarantee. A simultaneous spatial risk guarantee still requires prospective calibration data and a controller-defined false-safe tolerance.

## Location Diagnostic

Global gaps and good-contact scans are excluded. The predicted field is divided into the existing 3 x 3 grid only for evaluation:

```text
all non-global gaps (n=39):
  full-field physics exact cell: 61.5%
  GP 8-line exact cell:           56.4%
  GP within one cell:             87.2%

manual-only non-global gaps (n=30):
  full-field physics exact cell: 60.0%
  GP 8-line exact cell:           63.3%
  GP within one cell:             86.7%
```

The full-field physics score is the important ceiling here: if its peak does not agree with the action label, a better spatial interpolator cannot repair the mismatch.

## Recommendation

Continue with the GP as a **spatial reconstruction and uncertainty baseline**, not as proof that the ML problem has disappeared. Before robot integration:

1. Define the controller target as actionable correction versus non-actionable appearance, not merely physical air-gap presence.
2. Collect randomized scans with complete dates/sessions reserved for testing, including scars, dryness, central tiny gaps, and non-flat skin as explicit negative or non-actionable classes.
3. Measure the exact future 8-line path directly. The present retrospective test uses the nearest available measured lines from the 22-line hospital raster.
4. Calibrate simultaneous hidden-gap risk and choose the acceptable false-safe rate from the robot safety requirement.
5. Compare fixed line order with a space-filling or variance-reduction order. GP uncertainty is particularly useful for choosing the next line.

Deep learning should wait. A self-supervised waveform encoder becomes reasonable only after this physics-plus-GP baseline shows that Mapping A, rather than sparse spatial coverage or label definition, is the limiting factor.

## Outputs

```text
analysis/hospital_data/gp_baseline/oof_scan_prefix_predictions.csv
analysis/hospital_data/gp_baseline/fold_parameters_and_thresholds.csv
analysis/hospital_data/gp_baseline/fold_score_interval_calibration.csv
analysis/hospital_data/gp_baseline/prefix_reconstruction_metrics.csv
analysis/hospital_data/gp_baseline/prefix_classification_metrics.csv
analysis/hospital_data/gp_baseline/prefix_uncertainty_policy.csv
analysis/hospital_data/gp_baseline/early_stop_summary.csv
analysis/hospital_data/gp_baseline/full_field_binary_ceiling.csv
analysis/hospital_data/gp_baseline/location_metrics.csv
analysis/hospital_data/gp_baseline/gp_prefix_metrics.png
```

Runtime for this run: 35.4 seconds total, 7.9 seconds in GP prediction calls.
