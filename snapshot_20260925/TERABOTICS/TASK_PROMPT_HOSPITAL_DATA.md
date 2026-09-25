# Task: Hospital THz air-gap dataset preparation and early-scan evaluation

## Background

This project aims to develop fast THz air-gap detection for robotic skin sensing. Previous pilot data used controlled artificial air-gap scans with an 8-line zigzag scan pattern. The current new task is to reuse existing hospital THz data.

The hospital data are more realistic but currently do not have explicit air-gap labels. Each full hospital scan contains a larger zigzag scan, approximately 24 zigzag lines. For early air-gap prediction, we only want to use the first 8 lines, or even fewer lines, to simulate fast early detection. The full 24-line scan should be used as the reference for generating pseudo-labels and for manual verification.

The stage x-y coordinates were recorded during acquisition. These coordinates should be used to recover the scan trajectory, split each scan into zigzag lines, and extract the first N lines from the full scan.

The current goal is not to blindly predict unscanned regions. The goal is to evaluate whether early partial zigzag measurements contain enough information to support air-gap detection or correction decisions.

## Overall objective

Build an offline pipeline for hospital data:

1. Load hospital THz scan files.
2. Recover the 24-line zigzag trajectory from recorded stage coordinates.
3. Split each scan into individual zigzag lines.
4. Extract early partial scans, such as first 1, 2, 4, 8 lines.
5. Use the existing rule-based air-gap detection algorithm on the full scan to generate pseudo-labels.
6. Create plots for manual label verification and correction.
7. Train simple baseline models using early partial scans.
8. Evaluate whether adding hospital data improves early air-gap prediction.

## Important assumptions

* Do not modify raw hospital data.
* The full 24-line scan is treated as the most complete available reference.
* The first 8 lines, or fewer, are used as early-scan input.
* The full scan label is generated using the existing non-ML threshold-based air-gap detection algorithm, then manually checked.
* The same reference waveform being used within one scan/session is acceptable and should not be treated as the main issue.
* The main concern is label quality, scan segmentation, and whether the early scan contains useful information.
* ML should not be described as predicting all unmeasured regions directly.

## Data format

The hospital scan files may contain fields such as:

* `time`
* `coords`
* `wfs`
* `ref_start`
* possibly other metadata

The exact file format may vary. First inspect several files and document the available keys, array shapes, and coordinate conventions.

Expected useful arrays:

* `coords`: stage x-y positions, shape approximately N x 2
* `wfs`: THz waveforms, shape N x T or T x N
* `time`: THz time axis
* `ref_start`: reference waveform

## Requested implementation

### 1. Create a data inspection script

Create:

`scripts/inspect_hospital_data.py`

This script should:

* Load one or more `.npz` hospital scan files.
* Print all keys and array shapes.
* Detect whether `wfs` is shaped as N x T or T x N.
* Plot the recorded x-y trajectory.
* Save a summary report to `analysis/hospital_data/inspection_summary.md`.

Example command:

```bash
python scripts/inspect_hospital_data.py --input data/hospital_raw/example.npz
```

### 2. Create a zigzag line segmentation script

Create:

`scripts/segment_hospital_zigzag.py`

This script should:

* Use recorded `coords` to split a full scan into zigzag lines.
* Assume the scan contains around 24 continuous zigzag lines.
* Detect line boundaries using coordinate direction changes and y-position changes.
* Save segmented line indices and line metadata.

Output file:

`data/hospital_processed/<scan_id>_segmented.npz`

Expected output fields:

* `coords`
* `wfs`
* `time`
* `ref_start`
* `line_id_per_sample`
* `num_lines`
* `line_start_indices`
* `line_end_indices`
* `line_summary`

Also create a diagnostic plot:

* full trajectory coloured by line number
* line start/end markers
* scan direction arrows if easy

### 3. Create early-line extraction

Create:

`scripts/extract_early_lines.py`

This script should:

* Load a segmented hospital scan.
* Extract the first N zigzag lines, where N can be 1, 2, 4, 8, 12, or 24.
* Resample each line to a fixed number of positions, for example 80 points per line.
* Save early-scan tensors for ML evaluation.

Important:

* Use interpolation only to resample measured continuous trajectories onto a fixed spatial grid.
* Do not treat interpolated points as new independent measurements.
* Keep the original raw coordinates and original sample indices for traceability.

Output fields:

* `X_lines`: shape `num_lines x points_per_line x feature_dim`
* `coords_lines`: shape `num_lines x points_per_line x 2`
* `raw_indices_used`
* `feature_names`
* `scan_id`
* `line_count_used`

### 4. Implement THz feature extraction

Create or update:

`scripts/extract_hospital_features.py`

For each waveform, compute simple features:

* peak-to-peak amplitude
* max absolute amplitude
* signal energy
* main peak index
* amplitude RMSE compared with reference or expected contact response if available
* phase/frequency-domain feature if the existing algorithm already supports it

Reuse the previous threshold-based air-gap detection logic where possible.

### 5. Generate pseudo-labels from full 24-line scans

Create:

`scripts/generate_hospital_pseudolabels.py`

This script should:

* Apply the existing rule-based air-gap detection algorithm to the full 24-line scan.
* Produce a scan-level label such as:

```text
good_contact
left_gap
right_gap
top_gap
bottom_gap
global_gap
uncertain
```

* Also save supporting information:

```text
air_gap_ratio
air_gap_centroid_x
air_gap_centroid_y
air_gap_cluster_size
rule_confidence
```

The output should be a CSV file:

`analysis/hospital_data/hospital_pseudolabels.csv`

Columns should include:

* `scan_id`
* `patient_id` if available
* `region_type` if available, for example calibration / ROI
* `raw_file_path`
* `pseudo_label`
* `air_gap_ratio`
* `centroid_x`
* `centroid_y`
* `rule_confidence`
* `needs_manual_review`
* `manual_label`
* `manual_notes`

### 6. Create manual review plots

Create:

`scripts/make_manual_review_plots.py`

For each scan, generate a plot showing:

* full 24-line trajectory
* points coloured by air-gap score or rule-based air/no-air result
* detected air-gap centroid
* early first 8 lines highlighted
* predicted pseudo-label in the title

Save plots to:

`analysis/hospital_data/manual_review_plots/`

These plots will be used for manual label checking.

### 7. Create manual label merge script

Create:

`scripts/merge_manual_labels.py`

This script should:

* Read `hospital_pseudolabels.csv`.
* Read a manually edited copy, for example `hospital_manual_labels.csv`.
* Prefer `manual_label` when available.
* Fall back to `pseudo_label` when manual label is empty and `needs_manual_review` is false.
* Output a final label file:

`analysis/hospital_data/hospital_final_labels.csv`

### 8. Baseline early-scan model evaluation

Create:

`scripts/evaluate_hospital_early_prediction.py`

This should train simple baseline models first, not deep learning initially.

Models:

* Logistic Regression
* Random Forest or Extra Trees
* Optional Gradient Boosting if already available

Inputs:

* first 1 line
* first 2 lines
* first 4 lines
* first 8 lines
* optionally first 12 lines
* full 24 lines as reference

Outputs:

* accuracy
* confusion matrix
* binary air-gap vs good-contact AUC
* safety-gate recall for air-gap detection
* good-contact specificity
* comparison between line counts

Important evaluation rules:

* Avoid random sample-level leakage.
* If patient ID or scan session ID is available, support grouped split by patient/session.
* If patient/session ID is not available, clearly mark the evaluation as exploratory only.
* Report class imbalance.

### 9. Compare controlled data and hospital data

Create a short analysis comparing:

* controlled artificial air-gap data
* hospital pseudo-labelled data
* combined training data if practical

Questions to answer:

1. Does adding hospital data improve early prediction?
2. Does the model trained on controlled data transfer to hospital data?
3. Are calibration-region and ROI-region scans different?
4. Does healthy calibration data help normalize patient-specific skin effects?

### 10. Documentation

Create:

`README_hospital_airgap.md`

Explain:

* the purpose of the hospital-data workspace
* why full 24-line scans are used for pseudo-labeling
* why early prediction uses only the first 8 lines or fewer
* how manual label verification works
* why the current labels are pseudo-labels, not perfect ground truth
* how to run each script

## Constraints

* Do not overwrite raw data.
* Keep all outputs traceable back to the original scan file.
* Do not implement LSTM yet unless the baseline pipeline is complete.
* Keep code readable and well commented.
* Save intermediate outputs so that each step can be inspected.
* Use numpy, scipy, pandas, matplotlib, scikit-learn.
* Avoid complex deep-learning models in this first task.

## Expected workflow

Example workflow:

```bash
python scripts/inspect_hospital_data.py --input data/hospital_raw/example.npz

python scripts/segment_hospital_zigzag.py \
  --input data/hospital_raw/example.npz \
  --output data/hospital_processed/example_segmented.npz

python scripts/extract_hospital_features.py \
  --input data/hospital_processed/example_segmented.npz \
  --output data/hospital_processed/example_features.npz

python scripts/generate_hospital_pseudolabels.py \
  --input_dir data/hospital_processed \
  --output analysis/hospital_data/hospital_pseudolabels.csv

python scripts/make_manual_review_plots.py \
  --labels analysis/hospital_data/hospital_pseudolabels.csv \
  --output_dir analysis/hospital_data/manual_review_plots

python scripts/merge_manual_labels.py \
  --pseudo analysis/hospital_data/hospital_pseudolabels.csv \
  --manual analysis/hospital_data/hospital_manual_labels.csv \
  --output analysis/hospital_data/hospital_final_labels.csv

python scripts/evaluate_hospital_early_prediction.py \
  --features_dir data/hospital_processed \
  --labels analysis/hospital_data/hospital_final_labels.csv \
  --line_counts 1 2 4 8 12 24
```

## Final deliverables

Please produce:

1. Scripts for inspection, segmentation, feature extraction, pseudo-labeling, manual-review plotting, label merging, and baseline evaluation.
2. Diagnostic plots showing segmented 24-line zigzag scans.
3. Manual-review plots for label checking.
4. A CSV file for pseudo-labels and manual labels.
5. A baseline evaluation report.
6. A README explaining the workflow.

Before editing files, inspect the repository structure and summarize your implementation plan.
