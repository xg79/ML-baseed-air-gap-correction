# Hospital THz Sparse-Line Gaussian Process

## Purpose

This proof of concept treats air-gap evidence as a two-dimensional spatial
field:

```text
severity = f(x, y)
```

It does not feed a 1,504-sample THz waveform into an LSTM or classify a scan
directly into one of 11 labels. Each measured waveform is first converted into
physics-derived point features. A Gaussian Process (GP) then reconstructs the
severity field from a fixed sparse subset of measured zigzag lines.

This setup answers two retrospective questions:

1. How closely can sparse lines reconstruct severity on unobserved measured
   lines?
2. Does the sparse reconstruction recover approximately the same gap centroid
   and spatial correction direction as the complete measured scan?

The complete scan is a reference for reconstruction, not independent optical
or robot-action ground truth.

## Data And Target

The current batch contains 127 scans from 64 patients:

```text
control: 64
ROI:     63
```

The pipeline uses only rows marked `training_use=true` in the curated hospital
manifest and enforces `allowed_region_types: [control, ROI]`. It also rejects
any source path containing `excised`, even if a future manifest assigns that
file the wrong region type. Manual 11-class labels are not used as the GP
target.

For each measured point, the existing THz air-gap feature code provides time-
and frequency-domain features. The first GP target is:

```text
amp_gap_evidence   = -amp_error_log
phase_gap_evidence = -phase_error_log
combined_severity  = max(amp_gap_evidence, phase_gap_evidence)
```

Larger `combined_severity` is more gap-like. This target preserves continuous
evidence instead of placing a hard label into the GP. Raw waveforms remain
linked through `source_file`, `time`, and `ref_start`.

## Sparse Scan Patterns

The number of lines is detected from coordinates rather than hard-coded. The
data currently contain mostly 22 measured lines, not the 24-line assumption in
the task note.

Three fixed patterns are tested at 2, 4, 6, 8, and 12 lines:

- `prefix`: first acquired lines; simulates stopping an ordinary sequential
  raster early but leaves much of the footprint uncovered.
- `uniform`: lines distributed across the full footprint.
- `progressive`: center, top, bottom, then maximin space-covering lines.

An exact GP scales cubically with observation count. The configured experiment
therefore samples 24 positions uniformly along every selected real line. It
still uses every selected line, but not every point on that line. All unselected
measured lines are held out from GP fitting.

## GP And Baselines

The GP uses normalized `(x, y)` coordinates, within-scan standardized severity,
and an anisotropic Matérn-5/2 covariance:

```text
length scale x = 0.20 of scan width
length scale y = 0.20 of scan height
signal std     = 1.00 in normalized target units
noise std      = 0.08 in normalized target units
```

These values are fixed before evaluation. They are not selected from held-out
line performance. The local scikit-learn installation cannot import because it
is incompatible with the installed NumPy (`numpy._CopyMode` is missing), so
the scripts implement the same exact Matérn GP equations with NumPy and SciPy.

The same sparse observations are also evaluated with:

- nearest-neighbor interpolation;
- linear interpolation with nearest fill outside the convex hull;
- thin-plate RBF interpolation.

GP output includes posterior mean, posterior predictive standard deviation,
gap probability, a probability-weighted centroid, and a direction summary.

## Evaluation

Field metrics are computed only on complete measured lines excluded from GP
fitting:

```text
MAE, RMSE, R2, NLPD, 68% coverage, 95% coverage, posterior std
```

For exploratory map and direction metrics, the fixed threshold is:

```text
combined_severity > 2.0
```

This is equivalent to the existing rule-based detector's `-2` log-error
threshold. It was not tuned on the held-out lines. Directions are
`left/right/top/bottom/global/good_contact`; `unclear_center` is retained when
the centroid is too central to imply a stable roll or pitch direction.

False-safe rate is reported only among scans whose full measured severity
reference indicates an action. Centroid error excludes cases where either
field has no defined gap centroid; the summary CSV also reports centroid
availability.

## Full-Batch Result

All 127 usable scans completed. One scan contains exactly 12 lines, so its
three 12-line configurations were skipped because no held-out line would
remain. There were no fit or evaluation failures.

Best GP field RMSE at each line count:

| Lines | Pattern | Mean scan fraction | RMSE | R2 | Centroid error | Exact direction | False-safe* |
|---:|---|---:|---:|---:|---:|---:|---:|
| 2 | progressive | 9.2% | 0.501 | -0.040 | 3.50 mm | 54.3% | 42.4% |
| 4 | uniform | 18.4% | 0.358 | 0.303 | 2.14 mm | 72.4% | 20.7% |
| 6 | progressive | 27.5% | 0.277 | 0.577 | 1.75 mm | 76.4% | 17.4% |
| 8 | uniform | 36.7% | 0.233 | 0.695 | 1.45 mm | 75.6% | 13.0% |
| 12 | progressive | 54.7% | 0.220 | 0.740 | 1.42 mm | 89.7% | 7.7% |

\* Conditional on full-reference action scans.

The best endpoint depends on the objective. At 12 lines, `uniform` has slightly
worse field RMSE (0.227) than `progressive` (0.220), but better centroid error
(1.10 mm), exact direction agreement (91.3%), and false-safe rate (5.5%).

At 8 uniformly distributed lines:

| Method | RMSE | Centroid error | Exact direction | False-safe* |
|---|---:|---:|---:|---:|
| GP | 0.233 | 1.45 mm | 75.6% | 13.0% |
| nearest | 0.303 | 1.48 mm | 84.3% | 6.5% |
| linear | 0.243 | 1.28 mm | 79.5% | 15.2% |
| RBF | 0.228 | 1.31 mm | 81.1% | 9.8% |

The GP does not dominate the simpler methods. Its main additional output is
uncertainty, but that uncertainty is not calibrated: nominal 95% held-out
coverage is only 73.9% for uniform 8-line scans. It must not yet drive an
autonomous stopping or robot-correction policy.

The contiguous prefix pattern is consistently poor because it does not cover
the full footprint. At 8 lines its GP RMSE is 0.568 and centroid error is
4.06 mm. A fixed space-covering acquisition order is therefore more important
than choosing GP over a simple interpolator in this dataset.

## Continuous Route Follow-up

The first sparse-line experiment treated line fraction as a rough time proxy.
The continuous experiment instead evaluates route prefixes by actual stage
distance and now compares GP with a map-free direct measured-point baseline.
It also adds a route that scans the complete perimeter before entering a
continuous interior zigzag.

```text
zigzag_12:                  285.4 mm, 100% nominal spot coverage
spiral_overlap:             287.1 mm, 100% nominal spot coverage
hybrid_perimeter_zigzag:    258.0 mm, 100% nominal spot coverage
zigzag_8:                   197.3 mm, 97.7% nominal spot coverage
spiral_3mm:                 200.9 mm, 98.8% nominal spot coverage
```

At 200 mm, spiral GP has the best balanced operational accuracy (`88.2%`), but
direct measured evidence beats GP on `zigzag_12` (`85.8%` versus `83.5%`). At
the complete route, direct zigzag is strongest (`92.3%`). GP does not dominate
the decision task.

A strict spiral-GP positive stop averages `255.4 mm`, saves `31.7 mm` (`11.0%`),
and retains the full-spiral balanced point estimate (`90.6%`). It still has a
`4.7%` false early-action rate among pseudo-reference no-action scans. These
figures use the complete rule-derived THz severity field as a pseudo-reference,
not a correctable action or clinical outcome.

Patient-cluster bootstrap intervals, Pareto tables, direct-versus-GP contrasts,
and the new route results are documented in:

- [English route trade-off report](results/route_tradeoff/ROUTE_TRADEOFF_RESULTS.md)
- [中文路线结果](results/route_tradeoff/ROUTE_TRADEOFF_RESULTS_ZH.md)

An empirical spatial analysis finds severity correlation of `0.903` below
`0.75 mm`, `0.499` at `2.5-3.5 mm`, and only `0.044` at `7-10 mm`. This supports
local GP interpolation around the 3 mm spot scale, but not prediction of a
distant isolated gap.

Detailed outputs:

```text
hospital_airgap_gp/results/route_experiment/
├── ROUTE_EXPERIMENT_RESULTS.md
├── ROUTE_EXPERIMENT_RESULTS_ZH.md
├── figures/
├── route_definitions/
└── tables/
```

## Synthetic THz Physics Follow-up

The local `/home/xg/Documents/THz_pulse_modelling.py` model was refactored
without modifying the source file. The isolated simulator now:

- uses the air-only T030 calibration to reconstruct the incident pulse and
  measured noise;
- inserts a real `0–2 mm` air layer between quartz and skin;
- models dry skin through `H0`;
- performs coherent 2D spot averaging with frequency-dependent Gaussian FWHM;
- emits full 1,504-sample waveform examples and compact complex spectral
  features;
- drives a continuous virtual stage along `zigzag_12` and
  `spiral_outer_in`.

The final synthetic dataset contains 160 scenarios split `96/32/32` across
`6/2/2` disjoint skin-profile sets. Point-level synthetic test ROC-AUC is
`0.9993`, but this is
simulator-domain performance. In the route test, the GP detects all 24 positive
scenarios with no false stop among eight synthetic good/dry scenarios, but it
does not stop earlier than direct measured-point evidence. Its useful effect is
lower field RMSE at matched route distance.

The GP uncertainty remains uncalibrated. Its nominal 95% interval covers only
about `55–76%` of the synthetic field, so it must not drive a robot decision.
The outer-first route finds edge gaps earlier but delays center gaps.

Detailed bilingual reports:

```text
hospital_airgap_gp/results/synthetic_route_gp/
├── SYNTHETIC_THZ_GP_RESULTS.md
└── SYNTHETIC_THZ_GP_RESULTS_ZH.md
```

## Commands

Use the existing THz environment:

```bash
PYTHON=/home/xg/miniforge3/envs/thz_lstm/bin/python3
```

Inspect a raw scan:

```bash
$PYTHON hospital_airgap_gp/scripts/inspect_gp_inputs.py \
  --input 01.03.25/T020/ROI.npz \
  --output-dir hospital_airgap_gp/results/inspection
```

Build one severity dataset, using the existing point-feature cache when
available:

```bash
$PYTHON hospital_airgap_gp/scripts/build_severity_dataset.py \
  --input 01.03.25/T020/ROI.npz \
  --scan-id 01.03.25__T020__ROI \
  --processed-feature \
    data/hospital_processed/airgap_labels/01.03.25__T020__ROI_airgap.npz \
  --output hospital_airgap_gp/results/gp_outputs/example_severity.npz
```

Select sparse lines and fit one reconstruction:

```bash
$PYTHON hospital_airgap_gp/scripts/select_sparse_lines.py \
  --input hospital_airgap_gp/results/gp_outputs/example_severity.npz \
  --patterns prefix uniform progressive \
  --line-counts 2 4 6 8 12 \
  --output-dir hospital_airgap_gp/results/gp_outputs

$PYTHON hospital_airgap_gp/scripts/fit_gp_reconstruct.py \
  --input hospital_airgap_gp/results/gp_outputs/example_severity.npz \
  --pattern uniform \
  --line-count 8 \
  --output hospital_airgap_gp/results/gp_outputs/example_uniform8_gp.npz
```

Run the configured hospital manifest:

```bash
$PYTHON hospital_airgap_gp/scripts/run_gp_pipeline.py
```

Quick test:

```bash
$PYTHON hospital_airgap_gp/scripts/run_gp_pipeline.py --max-scans 5
```

Run the continuous-route replay:

```bash
$PYTHON hospital_airgap_gp/scripts/run_route_experiment.py

$PYTHON hospital_airgap_gp/scripts/analyze_route_tradeoff.py

$PYTHON hospital_airgap_gp/scripts/analyze_spatial_correlation.py

$PYTHON -m unittest discover -s hospital_airgap_gp/tests -v
```

Generate the synthetic physics dataset and run the virtual-stage experiment:

```bash
$PYTHON hospital_airgap_gp/scripts/generate_synthetic_thz_dataset.py

OPENBLAS_NUM_THREADS=4 \
  $PYTHON hospital_airgap_gp/scripts/run_synthetic_gp_experiment.py
```

## Outputs

```text
hospital_airgap_gp/results/
├── GP_RECONSTRUCTION_RESULTS.md
├── run_metadata.json
├── figures/
├── route_experiment/
├── route_tradeoff/
├── spatial_correlation/
├── synthetic_thz/
├── synthetic_route_gp/
├── gp_outputs/
│   ├── severity/
│   ├── selections/
│   └── reconstructions/
└── tables/
    ├── gp_reconstruction_per_scan.csv
    ├── gp_reconstruction_summary.csv
    └── gp_pipeline_errors.csv
```

Saved reconstructions contain the actual sparse training points, held-out
measured points, full measured reference, posterior mean/std, gap probability,
and fitted kernel metadata.

## Scientific Limits And Next Step

This experiment reconstructs the output of the current THz severity rule. It
does not resolve the known coupling between air gap and scars, dry skin,
lesions, local skin curvature, small central gaps, or other non-correctable
contact effects. With the current direction rules, the full THz reference marks
84 of 127 scans as requiring action, while the earlier manual review contains far
fewer actionable gaps. This mismatch is a target-definition problem, not an
interpolation problem.

Before robot integration:

1. Label `correctable_by_probe_tilt`, `non_correctable_contact_effect`, and
   `good_contact`, including the intended roll/pitch action.
2. Acquire the exact proposed space-covering path prospectively rather than
   approximating it from a complete raster.
3. Reserve complete patients/sessions for threshold and uncertainty
   calibration, then keep a separate prospective test set.
4. Calibrate hidden-gap uncertainty or use a conformal decision layer with a
   controller-defined false-safe tolerance.
5. Keep nearest, linear, and RBF as required baselines; use GP only if calibrated
   uncertainty or adaptive next-line selection provides measurable value.

The prospective collection protocol and schemas are in:

- [Next-week plan](NEXT_WEEK_DATA_COLLECTION_PLAN.md)
- [下周采集计划](NEXT_WEEK_DATA_COLLECTION_PLAN_ZH.md)
- [Data templates](data_collection_templates/README.md)

The GP can support `continue scanning` when uncertainty is high, but it cannot
discover a completely isolated hidden gap without nearby measured evidence.
