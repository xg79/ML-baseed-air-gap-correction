# Task: Gaussian Process THz air-gap field reconstruction from sparse hospital zigzag scans

## Background

This project is for robotic THz skin sensing and air-gap correction. Previous work tried to use classification models such as Logistic Regression, Extra Trees, CNN, or LSTM to classify air-gap location from early scan prefixes. However, classification requires scan-level labels such as `left_gap`, `right_gap`, `good_contact`, etc., and the hospital dataset does not have reliable manual air-gap labels for every scan. Also, the current labels are heterogeneous because THz signal changes may come from real air gaps, skin properties, lesion/scar/dry skin effects, or other artifacts.

We now want to test a different approach: Gaussian Process regression.

The new idea is to treat the THz contact condition as a continuous 2D spatial field over the probe footprint:

```text
severity = f(x, y)
```

where high severity indicates stronger evidence of air gap or poor contact, and low severity indicates good contact.

The GP should not take the raw 1504-sample THz waveform directly as input. Instead, each waveform should first be converted into one or more physics-based severity features, such as log amplitude error, phase error, peak-to-peak amplitude, or other features already used in the existing air-gap detection algorithm.

The GP input should be:

```text
(x, y) stage coordinate
```

The GP target should be:

```text
THz-derived severity score at that measured point
```

The GP should then predict the severity field over the full scan footprint and output both:

```text
posterior mean
posterior standard deviation / uncertainty
```

The goal is not to blindly classify the scan into fixed labels. The goal is to reconstruct the contact-severity field from sparse scan lines and estimate whether the predicted air-gap location and correction direction are close to the full-scan reference.

## Core scientific goal

Use existing hospital full zigzag scans to evaluate:

```text
Can a Gaussian Process reconstruct the full THz air-gap severity field from only a sparse subset of scan lines?
```

and more importantly:

```text
Can the sparse-line GP prediction recover the same approximate air-gap centroid / correction direction as the full scan?
```

## Current hospital data assumption

The hospital data contain full zigzag scans with approximately 24 measured zigzag lines.

For the GP experiment:

* The full 24-line scan is treated as the measured reference.
* Sparse inputs should be extracted from the full scan, such as 2, 4, 6, 8, or 12 lines.
* The GP is fitted only on the sparse selected lines.
* The GP predicts severity over the full 24-line footprint/grid.
* The held-out measured lines are used to evaluate reconstruction quality.

Important: the hospital data include recorded stage x-y coordinates. Use these coordinates to recover the trajectory, split scans into lines, and build the GP input.

## What NOT to do

Do not implement CNN, LSTM, Transformer, or any deep-learning model in this task.

Do not train an 11-class location classifier.

Do not frame the task as predicting all unseen air gaps with no uncertainty.

Do not overwrite raw hospital data.

Do not assume interpolated points are independent new measurements.

Do not use test data to tune thresholds.

This task is an offline proof-of-concept for GP-based spatial reconstruction and correction-direction estimation.

## Desired repository structure

Please create a new folder:

```text
hospital_airgap_gp/
```

Inside it, create:

```text
hospital_airgap_gp/
├── README_GP.md
├── scripts/
│   ├── inspect_gp_inputs.py
│   ├── build_severity_dataset.py
│   ├── select_sparse_lines.py
│   ├── fit_gp_reconstruct.py
│   ├── evaluate_gp_reconstruction.py
│   ├── plot_gp_results.py
│   └── run_gp_pipeline.py
├── results/
│   ├── figures/
│   ├── tables/
│   └── gp_outputs/
└── configs/
    └── gp_config.yaml
```

If the existing repository already has a different structure, adapt carefully but keep the GP work isolated inside `hospital_airgap_gp/`.

## Step 1: Inspect hospital scan files

Create:

```text
hospital_airgap_gp/scripts/inspect_gp_inputs.py
```

This script should:

1. Load one or more hospital `.npz` scan files.
2. Print all keys and array shapes.
3. Detect whether `wfs` is shaped as `N x T` or `T x N`.
4. Confirm that `coords` is available and has shape `N x 2`.
5. Plot the raw x-y scan trajectory.
6. Estimate the number of zigzag lines from the coordinate trajectory.
7. Save a short inspection report.

Example command:

```bash
python hospital_airgap_gp/scripts/inspect_gp_inputs.py \
  --input data/hospital_raw/example.npz \
  --output_dir hospital_airgap_gp/results/inspection
```

## Step 2: Build point-level severity features

Create:

```text
hospital_airgap_gp/scripts/build_severity_dataset.py
```

For each scan, compute point-level THz severity features.

The input is a raw or processed hospital scan file containing:

```text
coords
wfs
time
ref_start
```

The output should contain:

```text
coords
severity_features
severity_feature_names
wfs_shape_info
time
ref_start
scan_id
metadata
```

Suggested severity features:

1. `peak_to_peak`
2. `max_abs_amplitude`
3. `signal_energy`
4. `main_peak_index`
5. `amp_error_log` if implementable from the existing algorithm
6. `phase_error_log` if implementable from the existing algorithm
7. `combined_severity`, for example a normalized combination of amplitude and phase error

Important:

* Reuse existing THz processing / threshold-based air-gap code where possible.
* Do not directly use raw 1504-point waveform as GP target.
* Keep the raw waveform linked for traceability.
* If amplitude/phase error is hard to reproduce immediately, start with simple time-domain features, but clearly mark this as preliminary.
* The preferred target for the first GP should be `combined_severity`.

Example command:

```bash
python hospital_airgap_gp/scripts/build_severity_dataset.py \
  --input data/hospital_raw/example.npz \
  --output hospital_airgap_gp/results/gp_outputs/example_severity.npz
```

## Step 3: Recover zigzag lines and select sparse input lines

Create:

```text
hospital_airgap_gp/scripts/select_sparse_lines.py
```

This script should:

1. Load a severity dataset.
2. Use `coords` to segment the full trajectory into zigzag lines.
3. Assume the full hospital scan contains approximately 24 zigzag lines, but do not hard-code this blindly. Detect and report the actual number.
4. For each line, store:

   * sample indices
   * start/end coordinates
   * direction
   * approximate y-position or line coordinate
   * number of samples

Then generate sparse-line subsets.

Candidate sparse patterns:

### A. Contiguous prefix lines

```text
first 2 lines
first 4 lines
first 6 lines
first 8 lines
first 12 lines
```

This simulates early scanning, but may not cover the whole area.

### B. Uniform coverage lines

For example, from 24 full lines choose approximately:

```text
2 lines:  line 1, 24
4 lines:  line 1, 8, 16, 24
6 lines:  line 1, 5, 10, 15, 20, 24
8 lines:  line 1, 4, 7, 10, 13, 16, 19, 22
12 lines: every second line
```

This tests whether a coarse but spatially distributed scan gives better reconstruction.

### C. Progressive space-covering order

If easy, define a progressive scan order that covers the footprint early, for example:

```text
center line
top line
bottom line
quarter lines
remaining lines
```

This is useful for future scan-pattern design, but keep it optional.

Outputs:

```text
selected_indices
selected_line_ids
heldout_indices
full_line_metadata
pattern_name
num_selected_lines
```

Example command:

```bash
python hospital_airgap_gp/scripts/select_sparse_lines.py \
  --input hospital_airgap_gp/results/gp_outputs/example_severity.npz \
  --patterns prefix uniform \
  --line_counts 2 4 6 8 12 \
  --output_dir hospital_airgap_gp/results/gp_outputs/
```

## Step 4: Fit Gaussian Process and reconstruct full severity field

Create:

```text
hospital_airgap_gp/scripts/fit_gp_reconstruct.py
```

For each scan and sparse-line pattern:

1. Use selected sparse points as GP training observations:

```text
X_train = coords[selected_indices]       # shape N x 2
y_train = severity[selected_indices]     # shape N
```

2. Define a full query grid covering the scan footprint.

Possible query grid:

```text
full measured coordinates
```

or a regular grid such as:

```text
num_full_lines x points_per_line
```

Start with prediction on all measured coordinates, because this makes evaluation against held-out measured points easier.

3. Fit a Gaussian Process Regressor.

Use scikit-learn first:

```python
GaussianProcessRegressor
```

Suggested kernel:

```text
ConstantKernel * Matern(length_scale=[lx, ly], nu=2.5) + WhiteKernel
```

Important:

* Use anisotropic length scales `[lx, ly]`.
* Normalize x and y coordinates before GP fitting.
* Normalize severity target within scan or session if needed.
* Use `alpha` or `WhiteKernel` to represent measurement noise.
* Use multiple optimizer restarts only if runtime is acceptable.
* If exact GP becomes slow, add an option to subsample training points or use a sparse approximation later, but do not implement complex approximation in the first version.

Output:

```text
posterior_mean
posterior_std
query_coords
train_coords
train_severity
heldout_coords
heldout_severity
kernel_after_fit
pattern_name
num_selected_lines
scan_id
```

Example command:

```bash
python hospital_airgap_gp/scripts/fit_gp_reconstruct.py \
  --input hospital_airgap_gp/results/gp_outputs/example_severity.npz \
  --pattern uniform \
  --line_count 8 \
  --target combined_severity \
  --output hospital_airgap_gp/results/gp_outputs/example_gp_uniform8.npz
```

## Step 5: Evaluate GP reconstruction

Create:

```text
hospital_airgap_gp/scripts/evaluate_gp_reconstruction.py
```

Evaluate the GP prediction against held-out measured points and full-scan reference.

### Field reconstruction metrics

For held-out measured points:

```text
MAE
RMSE
R2 if meaningful
negative log predictive density if easy
coverage of 68% / 95% predictive interval
mean posterior std on held-out points
```

### Air-gap map metrics

Define a severity threshold `tau`.

Possible threshold options:

1. User-provided fixed threshold.
2. Threshold from existing rule-based air-gap detector.
3. Percentile-based threshold from good-contact / calibration scans if available.
4. For exploratory analysis, use high-percentile threshold and clearly mark as exploratory.

From posterior mean and std, compute:

```text
P_gap(x, y) = P(severity(x, y) > tau)
```

Assume posterior normal distribution:

```text
P_gap = 1 - NormalCDF((tau - mean) / std)
```

Then compute:

```text
predicted_gap_area
hidden_gap_risk
peak_severity_location
probability-weighted_gap_centroid
credible region size
```

### Correction-direction metrics

Compute full-scan reference centroid using full measured severity.

Compute sparse-GP predicted centroid from posterior gap probability.

Compare:

```text
centroid_error_mm
same_quadrant_or_direction
roll_pitch_direction_agreement
wrong_direction_rate
false_safe_rate
```

Define direction from centroid:

```text
left/right/top/bottom/global/good_contact
```

but use this only as an evaluation summary, not as the primary model.

### Scan-efficiency metrics

For each line count and pattern:

```text
lines_used
percentage_of_full_scan
estimated_time_fraction
centroid_error
hidden_gap_risk
false_safe_rate
```

Generate summary CSV:

```text
hospital_airgap_gp/results/tables/gp_reconstruction_summary.csv
```

## Step 6: Add baseline interpolation methods

In the same evaluation script, or a separate script, compare GP to simpler spatial methods:

1. nearest-neighbor interpolation
2. linear interpolation
3. RBF interpolation if easy
4. optionally existing classification baseline if available

The purpose is to check whether GP is actually better than simple interpolation.

Report:

```text
GP vs nearest vs linear vs RBF
```

using the same held-out line evaluation.

## Step 7: Plot GP results

Create:

```text
hospital_airgap_gp/scripts/plot_gp_results.py
```

For each scan and pattern, generate figures:

1. Full measured severity map / trajectory
2. Sparse selected training lines
3. GP posterior mean map
4. GP posterior std / uncertainty map
5. Gap probability map
6. Full-scan reference centroid vs GP predicted centroid
7. Held-out prediction error map if easy

Save figures to:

```text
hospital_airgap_gp/results/figures/
```

Each figure title should include:

```text
scan_id
target severity feature
pattern name
line count
kernel
centroid error
```

## Step 8: Batch pipeline

Create:

```text
hospital_airgap_gp/scripts/run_gp_pipeline.py
```

This script should run the complete GP evaluation on a directory of hospital scans.

Example:

```bash
python hospital_airgap_gp/scripts/run_gp_pipeline.py \
  --input_dir data/hospital_raw \
  --output_dir hospital_airgap_gp/results \
  --target combined_severity \
  --patterns prefix uniform \
  --line_counts 2 4 6 8 12 \
  --max_scans 20
```

The script should:

1. Inspect/load each scan.
2. Build severity features.
3. Segment lines.
4. Select sparse lines.
5. Fit GP.
6. Evaluate reconstruction.
7. Save plots and summary tables.

Include `--max_scans` for quick testing.

## Step 9: README documentation

Create:

```text
hospital_airgap_gp/README_GP.md
```

Explain:

1. Why this is a spatial field reconstruction problem, not a time-series problem.
2. Why GP is being tested instead of CNN/LSTM.
3. What the GP input and target are.
4. Why raw waveform is not directly used as GP input.
5. How sparse lines are selected from the full hospital scan.
6. What outputs the GP produces:

   * posterior mean
   * posterior uncertainty
   * gap probability
   * centroid
   * correction direction estimate
7. How to run the pipeline.
8. What results should be interpreted cautiously.
9. Why this still does not fully solve skin-property vs air-gap coupling.
10. What future controlled validation is needed.

## Important scientific interpretation

The GP does not magically know unmeasured regions. It predicts them based on a spatial smoothness prior and reports uncertainty. If a gap is completely hidden between sparse lines and leaves no influence on nearby measured points, the GP may not detect it, but the posterior uncertainty should remain high in unobserved regions.

The GP should therefore support decisions like:

```text
1. Gap likely and centroid credible -> suggest small roll/pitch correction.
2. Gap unlikely and hidden-gap risk low -> contact likely acceptable.
3. Uncertainty high -> continue scanning more lines.
```

## Desired final deliverables

Please produce:

1. GP pipeline scripts.
2. Severity feature extraction from hospital THz scans.
3. Line segmentation and sparse-line selection.
4. GP reconstruction outputs.
5. Evaluation tables comparing sparse line counts and scan patterns.
6. Plots of posterior mean, uncertainty, gap probability, and centroids.
7. Baseline comparison with simple interpolation.
8. A README explaining the GP workflow.

## First action

Before editing files:

1. Inspect the repository structure.
2. Inspect existing hospital data scripts and outputs.
3. Identify reusable code from previous hospital_airgap work.
4. Summarize the implementation plan.
5. Then implement the scripts step by step.

Keep the code simple, readable, and well commented. This task is a proof-of-concept, not a final deployable controller.
